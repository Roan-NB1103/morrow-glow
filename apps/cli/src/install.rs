//! The ontology's engine, installed in the background.
//!
//! Compiling Open Ontologies takes longer than everything else together, so
//! `up` starts a process of its own for it (`morrow-glow install-ontology`),
//! which goes on after `up` and after its terminal. It writes how far it is
//! beside the place of the engine, where the Control Plane reads it for the
//! web UI (`GET /api/v1/features`), and puts the finished engine there. A
//! build that was interrupted goes on from Docker's build cache.

use std::fs::{File, TryLockError};
use std::io::{self, Write as _};
use std::os::unix::fs::PermissionsExt;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant, SystemTime};

use crate::progress::{Build, Watch, follow};
use crate::stack::Checkout;

/// The hidden command that runs the installation.
pub const COMMAND: &str = "install-ontology";
const ENGINE: &str = "open-ontologies";
/// The files beside the engine: the progress, as the Control Plane reads it
/// (`crates/control-plane/src/features.rs`), the lock of the one running
/// installation, and the request to end it.
const PROGRESS: &str = "install.json";
const LOCK: &str = "install.lock";
const STOP: &str = "install.stop";
pub const LOG_FILE: &str = "data/local/ontology.log";
/// How often the progress is written; the Control Plane takes a file that is
/// a minute old for a process that is gone.
const WRITE_EVERY: Duration = Duration::from_secs(3);
/// `down` waits this long for the installation to end.
const STOP_WITHIN: Duration = Duration::from_secs(20);
const STOP_ASK_AGAIN: Duration = Duration::from_millis(200);
/// The container's user is neither the owner nor in its group.
const DIRECTORY_MODE: u32 = 0o755;
const FILE_MODE: u32 = 0o644;

/// What a user sees of the installation.
#[derive(Debug, PartialEq, Eq)]
pub enum State {
    Installed,
    Installing(u32),
    /// Not complete, and nobody works on it.
    Ended,
}

/// Makes the directory that the Control Plane's container mounts: Docker
/// would make a missing one for root.
pub fn prepare(dir: &Path) -> Result<(), String> {
    std::fs::create_dir_all(dir)
        .and_then(|()| {
            std::fs::set_permissions(dir, std::fs::Permissions::from_mode(DIRECTORY_MODE))
        })
        .map_err(|e| format!("{}: {e}", dir.display()))
}

/// The lock of the running installation.
struct Lock(File);

impl Drop for Lock {
    /// Closing the file is not enough: a process that another thread is just
    /// starting has a copy of it, which would keep the lock until its `exec`.
    fn drop(&mut self) {
        let _ = self.0.unlock();
    }
}

/// `None` while another holds the lock.
fn lock(dir: &Path) -> Result<Option<Lock>, String> {
    let path = dir.join(LOCK);
    let file = File::options()
        .create(true)
        .append(true)
        .open(&path)
        .map_err(|e| format!("{}: {e}", path.display()))?;
    match file.try_lock() {
        Ok(()) => Ok(Some(Lock(file))),
        Err(TryLockError::WouldBlock) => Ok(None),
        Err(TryLockError::Error(e)) => Err(format!("{}: {e}", path.display())),
    }
}

fn written(dir: &Path) -> serde_json::Value {
    std::fs::read(dir.join(PROGRESS))
        .ok()
        .and_then(|text| serde_json::from_slice(&text).ok())
        .unwrap_or_default()
}

/// Whether the last installation failed; an engine from before still works.
pub fn failed(dir: &Path) -> bool {
    written(dir)["state"] == "failed"
}

pub fn state(dir: &Path) -> State {
    if dir.join(ENGINE).is_file() {
        return State::Installed;
    }
    let written = written(dir);
    let percent = written["percent"]
        .as_u64()
        .and_then(|p| u32::try_from(p).ok())
        .unwrap_or(0);
    match written["state"].as_str() {
        Some("installing") if matches!(lock(dir), Ok(None)) => State::Installing(percent),
        _ => State::Ended,
    }
}

/// Starts the installation as a process of its own, unless one runs. It ends
/// at once when the engine is there and current.
pub fn start(checkout: &Checkout) -> Result<(), String> {
    prepare(&checkout.ontology)?;
    if lock(&checkout.ontology)?.is_none() {
        return Ok(());
    }
    let program = std::env::current_exe().map_err(|e| format!("this program's path: {e}"))?;
    // A process group of its own: Ctrl+C and the end of the terminal reach
    // `up` only.
    Command::new(program)
        .arg(COMMAND)
        .current_dir(&checkout.root)
        .env("MG_ONTOLOGY_DIR", &checkout.ontology)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .process_group(0)
        .spawn()
        .map(drop)
        .map_err(|e| format!("the ontology's installation could not be started: {e}"))
}

/// Asks a running installation to end, and waits for it. Returns whether one
/// ran.
pub fn stop(dir: &Path) -> Result<bool, String> {
    if !dir.is_dir() || lock(dir)?.is_some() {
        return Ok(false);
    }
    let stop = dir.join(STOP);
    let asked = Instant::now();
    while lock(dir)?.is_none() {
        // Each time: one that begins removes the request of an earlier run.
        std::fs::write(&stop, "").map_err(|e| format!("{}: {e}", stop.display()))?;
        if asked.elapsed() > STOP_WITHIN {
            return Err("the ontology's installation did not stop".to_owned());
        }
        std::thread::sleep(STOP_ASK_AGAIN);
    }
    Ok(true)
}

/// The installation itself (`COMMAND`).
pub fn run(checkout: &Checkout) -> Result<(), String> {
    let mut build = Command::new("sh");
    build
        .arg(checkout.root.join("deployments/compose/scripts/images.sh"))
        .arg("ontology")
        .env("MG_BUILD_PROGRESS", "plain")
        .env("MG_ONTOLOGY_DIR", &checkout.ontology);
    install(
        &checkout.ontology,
        &checkout.root.join(LOG_FILE),
        build,
        &mut Engine::new(),
    )
}

fn install(
    dir: &Path,
    log: &Path,
    mut build: Command,
    watch: &mut dyn Watch,
) -> Result<(), String> {
    prepare(dir)?;
    let Some(_lock) = lock(dir)? else {
        return Ok(());
    };
    let stop = dir.join(STOP);
    remove(&stop)?;
    let mut file = File::create(log).map_err(|e| format!("{}: {e}", log.display()))?;
    // So that `stop` ends the command with everything that it started.
    build.process_group(0);
    let mut written: Option<SystemTime> = None;
    let mut percent = 0;
    let end = follow(build, &mut file, watch, &mut |watch| {
        percent = (watch.fraction() * 100.0) as u32; // 100: per cent
        if written
            .and_then(|t| t.elapsed().ok())
            .is_none_or(|t| t >= WRITE_EVERY)
        {
            let _ = write(dir, "installing", percent);
            written = Some(SystemTime::now());
        }
        !stop.exists()
    });
    let stopped = stop.exists();
    remove(&stop)?;
    match end {
        Ok(Ok(())) => remove(&dir.join(PROGRESS)),
        _ if stopped => write(dir, "stopped", percent),
        Ok(Err(tail)) => {
            write(dir, "failed", percent)?;
            Err(tail.join("\n"))
        }
        Err(error) => {
            let _ = writeln!(file, "{error}");
            write(dir, "failed", percent)?;
            Err(error)
        }
    }
}

/// The engine's build. cargo counts crates, and nearly all are done long
/// before the end: one C++ library (RocksDB) and the engine itself take the
/// rest, more than half of the time, with no count. That part is estimated
/// from the time that the counted part took.
struct Engine {
    build: Build,
    /// When cargo began, and how long it took for nearly all crates.
    began: Option<Instant>,
    counted: Option<Duration>,
}

/// "Nearly all": the crates that remain are the slow ones.
const COUNTED: f64 = 0.95;
/// Measured on 2027-01-01 with 4 processors: 260 s of 620 s.
const COUNTED_SHARE: f64 = 0.4;
const REST_PER_COUNTED: f64 = 1.4;
/// A build that goes on from the cache counts in seconds what it has.
const SHORTEST_REST_SECONDS: f64 = 120.0;
/// The estimate is at 1 - e^-2, 86 %, of the rest when the time is over, and
/// never at its end.
const APPROACH: f64 = 2.0;

impl Engine {
    fn new() -> Self {
        Self {
            build: Build::new(&[ENGINE]),
            began: None,
            counted: None,
        }
    }
}

/// How far the build is, `after` the crates were counted in `counted`.
fn estimate(counted: Duration, after: Duration) -> f64 {
    let rest = (counted.as_secs_f64() * REST_PER_COUNTED).max(SHORTEST_REST_SECONDS);
    let part = 1.0 - (-APPROACH * after.as_secs_f64() / rest).exp();
    COUNTED_SHARE + (1.0 - COUNTED_SHARE) * part
}

impl Watch for Engine {
    fn line(&mut self, line: &str) {
        self.build.line(line);
        let part = self.build.fraction();
        if part > 0.0 && self.began.is_none() {
            self.began = Some(Instant::now());
        }
        if part >= COUNTED && self.counted.is_none() {
            self.counted = self.began.map(|t| t.elapsed());
        }
    }

    fn now(&self) -> String {
        self.build.now()
    }

    fn fraction(&self) -> f64 {
        match (self.began, self.counted) {
            (Some(began), Some(counted)) => estimate(counted, began.elapsed() - counted),
            _ => self.build.fraction() * COUNTED_SHARE / COUNTED,
        }
    }
}

/// Replaces the progress in one step, so that no reader sees half of it.
fn write(dir: &Path, state: &str, percent: u32) -> Result<(), String> {
    let path = dir.join(PROGRESS);
    let new: PathBuf = dir.join("install.json.new");
    std::fs::write(
        &new,
        format!("{{\"state\":\"{state}\",\"percent\":{percent}}}\n"),
    )
    .and_then(|()| std::fs::set_permissions(&new, std::fs::Permissions::from_mode(FILE_MODE)))
    .and_then(|()| std::fs::rename(&new, &path))
    .map_err(|e| format!("{}: {e}", path.display()))
}

fn remove(path: &Path) -> Result<(), String> {
    match std::fs::remove_file(path) {
        Err(e) if e.kind() != io::ErrorKind::NotFound => Err(format!("{}: {e}", path.display())),
        _ => Ok(()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::progress::Quiet;

    #[test]
    fn the_estimate_grows_and_never_ends_early() {
        let counted = Duration::from_secs(260);
        let at = |seconds| estimate(counted, Duration::from_secs(seconds));
        assert!((at(0) - COUNTED_SHARE).abs() < 1e-9);
        assert!(at(180) > 0.6 && at(180) < at(364) && at(364) < 0.95);
        assert!(at(1500) < 1.0);
    }

    fn sh(script: &str) -> Command {
        let mut command = Command::new("sh");
        command.args(["-c", script]);
        command
    }

    /// A process being started holds copies of this one's open files.
    #[test]
    fn a_copy_of_the_file_does_not_keep_the_lock() {
        let dir = std::env::temp_dir().join(format!("mg-cli-lock-{}", std::process::id()));
        prepare(&dir).expect("directory");
        let held = lock(&dir).expect("file").expect("free");
        let copy = held.0.try_clone().expect("copy");
        assert!(lock(&dir).expect("file").is_none(), "held");
        drop(held);
        assert!(lock(&dir).expect("file").is_some(), "free again");
        drop(copy);
        std::fs::remove_dir_all(&dir).expect("removed");
    }

    #[test]
    fn an_installation_reports_its_state_and_can_be_stopped() {
        let dir = std::env::temp_dir().join(format!("mg-cli-install-{}", std::process::id()));
        let log = dir.join("log");
        assert_eq!(state(&dir), State::Ended);
        assert_eq!(stop(&dir), Ok(false), "there is nothing to stop");

        let error = {
            prepare(&dir).expect("directory");
            install(&dir, &log, sh("echo no space; exit 1"), &mut Quiet).expect_err("fails")
        };
        assert!(error.contains("no space"), "{error}");
        assert_eq!(state(&dir), State::Ended);

        // 60 s: far longer than the test waits.
        let running = {
            let (dir, log) = (dir.clone(), log.clone());
            std::thread::spawn(move || install(&dir, &log, sh("sleep 60 & wait"), &mut Quiet))
        };
        let began = Instant::now();
        while state(&dir) != State::Installing(0) {
            assert!(began.elapsed() < STOP_WITHIN, "it did not begin");
            std::thread::sleep(STOP_ASK_AGAIN);
        }
        // A second one leaves the first alone.
        install(&dir, &log, sh("exit 1"), &mut Quiet).expect("does nothing");
        assert_eq!(stop(&dir), Ok(true));
        running
            .join()
            .expect("thread")
            .expect("stopped, not failed");
        assert_eq!(state(&dir), State::Ended);

        let engine = dir.join(ENGINE);
        install(
            &dir,
            &log,
            sh(&format!("touch '{}'", engine.display())),
            &mut Quiet,
        )
        .expect("installed");
        assert_eq!(state(&dir), State::Installed);
        assert!(!dir.join(PROGRESS).exists());
        std::fs::remove_dir_all(&dir).expect("removed");
    }
}
