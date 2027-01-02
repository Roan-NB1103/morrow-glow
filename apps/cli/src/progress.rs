//! What `up` shows while it works: one bar for the whole, which says what is
//! happening now, a line for each finished step above it, and a log file with
//! the full output, written as it comes.
//!
//! On a terminal the bar is redrawn in place. Elsewhere (a log file, CI) it
//! is printed now and then instead, without control characters.

use std::collections::BTreeMap;
use std::fs::File;
use std::io::{self, BufRead, BufReader, IsTerminal, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, RecvTimeoutError};
use std::time::{Duration, Instant};

/// How often the bar is redrawn: often enough for the clock to count.
const REDRAW: Duration = Duration::from_millis(500);
/// How often a line is printed when the output is not a terminal.
const PLAIN_INTERVAL: Duration = Duration::from_secs(30);
/// Characters of the whole line, one less than the usual terminal width, so
/// that it never wraps and can be redrawn.
const LINE_CHARS: usize = 79;
/// Lines of a failed command that are shown; the log file has all of them.
const TAIL_LINES: usize = 30;
const SECONDS_PER_MINUTE: u64 = 60;
/// The most that a running step shows; only its end makes it whole.
const ALMOST: f64 = 0.99;

/// Characters of the bar itself.
const BAR_CHARS: usize = 24;

/// The steps of one `up`, each with its share of the whole bar.
pub struct Progress {
    live: bool,
    log: File,
    log_path: PathBuf,
    shares: &'static [f64],
    step: usize,
    label: String,
    /// The whole bar, from 0 to 1; never goes back.
    filled: f64,
    started: Instant,
    step_started: Instant,
    drawn: Instant,
}

impl Progress {
    /// Starts with an empty log file at `log_path`.
    pub fn new(shares: &'static [f64], log_path: &Path) -> Result<Self, String> {
        let log = log_path
            .parent()
            .map_or(Ok(()), std::fs::create_dir_all)
            .and_then(|()| File::create(log_path))
            .map_err(|e| format!("{}: {e}", log_path.display()))?;
        let now = Instant::now();
        Ok(Self {
            live: io::stdout().is_terminal(),
            log,
            log_path: log_path.to_owned(),
            shares,
            step: 0,
            label: String::new(),
            filled: 0.0,
            started: now,
            step_started: now,
            drawn: now,
        })
    }

    pub fn step(&mut self, label: &str) {
        self.step += 1;
        self.step_started = Instant::now();
        label.clone_into(&mut self.label);
        let _ = writeln!(self.log, "== {label}");
        if self.live {
            self.show("", 0.0);
        } else {
            println!("..  {label}");
        }
    }

    /// The end of the step: a line that stays, above the bar.
    pub fn done(&mut self) {
        let time = duration(self.step_started.elapsed());
        self.clear();
        println!("ok  {} ({time})", self.label);
        if self.step == self.shares.len() {
            println!("ok  Finished in {}", duration(self.started.elapsed()));
        }
    }

    /// Removes the bar, so that other text can follow.
    fn clear(&self) {
        if self.live {
            print!("\r\x1b[2K");
            let _ = io::stdout().flush();
        }
    }

    fn draw(&mut self, watch: &dyn Watch) {
        let interval = if self.live { REDRAW } else { PLAIN_INTERVAL };
        if self.drawn.elapsed() >= interval {
            self.show(&watch.now(), watch.fraction());
        }
    }

    /// Draws the bar with `fraction` of the running step done.
    fn show(&mut self, now: &str, fraction: f64) {
        self.drawn = Instant::now();
        let whole: f64 = self.shares.iter().sum();
        let before: f64 = self.shares.iter().take(self.step - 1).sum();
        let share = self.shares.get(self.step - 1).copied().unwrap_or(0.0);
        self.filled = self.filled.max((before + share * fraction) / whole);
        let line = bar(self.filled, self.started.elapsed(), &self.label, now);
        if self.live {
            // No automatic wrap: a narrow terminal cuts the line off instead of
            // filling with its rest.
            print!("\r\x1b[2K\x1b[?7l{line}\x1b[?7h");
        } else {
            println!("{line}");
        }
        let _ = io::stdout().flush();
    }

    /// Runs `command`: its output goes to the log file and, line by line, to
    /// `watch`, which says what the bar shows. On failure, returns the last
    /// lines.
    pub fn run(&mut self, command: Command, watch: &mut dyn Watch) -> Result<(), String> {
        let mut log = self.log.try_clone().map_err(|e| e.to_string())?;
        let end = follow(command, &mut log, watch, &mut |watch| {
            self.draw(watch);
            true
        })?;
        self.clear();
        end.map_err(|tail| {
            format!(
                "{} failed. The last lines:\n{}\nFull log: {}",
                self.label,
                tail.join("\n"),
                self.log_path.display()
            )
        })
    }
}

/// Runs `command`: its output goes to `log` and, line by line, to `watch`.
/// `tick` is called at least every `REDRAW`; when it returns false, the
/// command is ended. The inner error holds the last lines of a command that
/// failed.
pub fn follow(
    mut command: Command,
    log: &mut File,
    watch: &mut dyn Watch,
    tick: &mut dyn FnMut(&dyn Watch) -> bool,
) -> Result<Result<(), Vec<String>>, String> {
    let program = command.get_program().to_string_lossy().into_owned();
    let mut child = command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("cannot run {program}: {e}"))?;
    let (sender, lines) = mpsc::channel();
    let pipes: Vec<Option<Box<dyn Read + Send>>> = vec![
        child.stdout.take().map(|p| Box::new(p) as _),
        child.stderr.take().map(|p| Box::new(p) as _),
    ];
    for pipe in pipes.into_iter().flatten() {
        let sender = sender.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(pipe).split(b'\n').map_while(Result::ok) {
                let _ = sender.send(String::from_utf8_lossy(&line).into_owned());
            }
        });
    }
    drop(sender);
    let mut tail = std::collections::VecDeque::new();
    loop {
        match lines.recv_timeout(REDRAW) {
            Ok(raw) => {
                // A redrawn line (cargo's bar) arrives as one line with
                // carriage returns; the last part is the newest.
                for line in raw.split('\r').map(plain).filter(|l| !l.trim().is_empty()) {
                    let _ = writeln!(log, "{line}");
                    watch.line(&line);
                    if tail.len() == TAIL_LINES {
                        tail.pop_front();
                    }
                    tail.push_back(line);
                }
            }
            Err(RecvTimeoutError::Timeout) => {}
            Err(RecvTimeoutError::Disconnected) => break,
        }
        if !tick(watch) {
            end_group(child.id());
            break;
        }
    }
    let status = child.wait().map_err(|e| format!("{program}: {e}"))?;
    Ok(if status.success() {
        Ok(())
    } else {
        Err(tail.into())
    })
}

/// Ends the command and what it started: `install.rs` gives its command a
/// process group of its own, and only it asks for this.
fn end_group(child: u32) {
    let _ = Command::new("kill")
        .args(["-TERM", "--", &format!("-{child}")])
        .status();
}

/// Follows the output of a command.
pub trait Watch {
    fn line(&mut self, line: &str);
    /// What is happening now, in a few words.
    fn now(&self) -> String;
    /// How much is done, from 0 to 1.
    fn fraction(&self) -> f64;
}

/// A short command whose own output says nothing to a user.
pub struct Quiet;

impl Watch for Quiet {
    fn line(&mut self, _line: &str) {}
    fn now(&self) -> String {
        String::new()
    }
    fn fraction(&self) -> f64 {
        0.0
    }
}

/// `[######------------------]  25%  3 min 05 s  Images: Control Plane 50%`.
fn bar(filled: f64, time: Duration, label: &str, now: &str) -> String {
    let full = (filled * BAR_CHARS as f64) as usize;
    let percent = (filled * 100.0) as u32; // 100: per cent
    let now = if now.is_empty() {
        label.to_owned()
    } else {
        format!("{label}: {now}")
    };
    format!(
        "[{}{}] {percent:>3}%  {}  {now}",
        "#".repeat(full),
        "-".repeat(BAR_CHARS.saturating_sub(full)),
        duration(time)
    )
    .chars()
    .take(LINE_CHARS)
    .collect()
}

/// `text` without terminal control characters.
fn plain(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut chars = text.chars();
    while let Some(c) = chars.next() {
        if c == '\x1b' {
            // ESC [ … letter
            if chars.next() == Some('[') {
                chars.by_ref().find(char::is_ascii_alphabetic);
            }
        } else if c == '\t' || !c.is_control() {
            out.push(c);
        }
    }
    out
}

pub fn duration(of: Duration) -> String {
    let seconds = of.as_secs();
    match (seconds / SECONDS_PER_MINUTE, seconds % SECONDS_PER_MINUTE) {
        (0, s) => format!("{s} s"),
        (m, s) => format!("{m} min {s:02} s"),
    }
}

/// A build stage of the two Dockerfiles: its name there and in words, and its
/// share of a first build.
struct Stage {
    id: &'static str,
    words: &'static str,
    share: f64,
}

/// The shares are the seconds of each on 2027-01-01, with 4 processors and
/// nothing cached.
const STAGES: [Stage; 5] = [
    Stage {
        id: "packages",
        words: "Python packages",
        share: 90.0,
    },
    Stage {
        id: "open-ontologies",
        words: "Open Ontologies",
        share: 620.0,
    },
    Stage {
        id: "control-plane",
        words: "Control Plane",
        share: 36.0,
    },
    Stage {
        id: "web",
        words: "Web UI server",
        share: 230.0,
    },
    Stage {
        id: "web-assets",
        words: "Web UI screens",
        share: 15.0,
    },
];

/// Follows `docker build --progress=plain`. Its lines are `#N [stage i/n]
/// COMMAND`, then `#N SECONDS output`, and at the end `#N DONE 1.2s` or
/// `#N CACHED`.
pub struct Build {
    /// The stages of this build, each from 0 to 1.
    stages: BTreeMap<&'static str, f64>,
    /// Running build steps by number: their stage, and whether it is the last.
    running: BTreeMap<u32, (&'static str, bool)>,
}

impl Build {
    /// `built`: the stages of this build.
    pub fn new(built: &[&str]) -> Self {
        Self {
            stages: STAGES
                .iter()
                .filter(|s| built.contains(&s.id))
                .map(|s| (s.id, 0.0))
                .collect(),
            running: BTreeMap::new(),
        }
    }
}

impl Watch for Build {
    fn line(&mut self, line: &str) {
        // Each image begins with a line of scripts/images.sh.
        if line.starts_with("== ") {
            self.running.clear();
            return;
        }
        let Some((number, rest)) = line
            .strip_prefix('#')
            .and_then(|l| l.split_once(' '))
            .and_then(|(n, rest)| Some((n.parse::<u32>().ok()?, rest)))
        else {
            return;
        };
        if let Some((step, _)) = rest.strip_prefix('[').and_then(|r| r.split_once("] ")) {
            let (id, of) = step.split_once(' ').unwrap_or((step, ""));
            if let Some((id, _)) = self.stages.get_key_value(id) {
                let last = of.trim().split_once('/').is_some_and(|(i, n)| i == n);
                self.running.insert(number, (id, last));
            }
        } else if rest == "CACHED" || rest.starts_with("DONE ") {
            if let Some((id, true)) = self.running.remove(&number) {
                self.stages.insert(id, 1.0);
            }
        } else if let Some((id, _)) = self.running.get(&number)
            && let Some(part) = compiled(rest.split_once(' ').map_or("", |(_, text)| text.trim()))
        {
            self.stages.insert(id, part);
        }
    }

    fn now(&self) -> String {
        let mut running: Vec<&str> = self.running.values().map(|(id, _)| *id).collect();
        running.sort_unstable();
        running.dedup();
        let parts: Vec<String> = STAGES
            .iter()
            .filter(|s| running.contains(&s.id))
            .map(|s| match self.stages.get(s.id) {
                Some(part) if *part > 0.0 => {
                    format!("{} {}%", s.words, (part * 100.0) as u32) // 100: per cent
                }
                _ => s.words.to_owned(),
            })
            .collect();
        parts.join(", ")
    }

    fn fraction(&self) -> f64 {
        let (mut done, mut all) = (0.0, 0.0);
        for stage in &STAGES {
            if let Some(part) = self.stages.get(stage.id) {
                done += stage.share * part;
                all += stage.share;
            }
        }
        done / all
    }
}

/// How much cargo has compiled, from its own bar:
/// `Building [====>   ] 412/579: arrow, parquet`.
fn compiled(output: &str) -> Option<f64> {
    let (_, counted) = output.strip_prefix("Building [")?.split_once("] ")?;
    let (done, total) = counted.split(':').next()?.split_once('/')?;
    let (done, total): (f64, f64) = (done.trim().parse().ok()?, total.trim().parse().ok()?);
    // The end of the step makes it 1; until then the last part is running.
    (total > 0.0).then(|| (done / total).min(ALMOST))
}

/// Follows `docker pull` of several images, whose lines are `LAYER: state`.
pub struct Pull {
    image: String,
    /// The number of this image and of all.
    at: usize,
    of: usize,
    /// Whether each layer is complete.
    layers: BTreeMap<String, bool>,
}

impl Pull {
    pub fn new(image: &str, at: usize, of: usize) -> Self {
        Self {
            image: image.to_owned(),
            at,
            of,
            layers: BTreeMap::new(),
        }
    }

    fn part(&self) -> f64 {
        let complete = self.layers.values().filter(|c| **c).count();
        complete as f64 / self.layers.len().max(1) as f64
    }
}

impl Watch for Pull {
    fn line(&mut self, line: &str) {
        if let Some((layer, state)) = line.split_once(": ")
            && layer.bytes().all(|b| b.is_ascii_hexdigit())
        {
            let complete = matches!(state, "Pull complete" | "Already exists");
            self.layers.insert(layer.to_owned(), complete);
        }
    }

    fn now(&self) -> String {
        let percent = (self.part() * 100.0) as u32; // 100: per cent
        format!("{} {percent}% ({} of {})", self.image, self.at, self.of)
    }

    fn fraction(&self) -> f64 {
        ((self.at - 1) as f64 + self.part()) / self.of as f64
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_build_shows_its_stages_and_how_far_it_is() {
        let mut build = Build::new(&["open-ontologies", "control-plane"]);
        assert_eq!((build.now().as_str(), build.fraction()), ("", 0.0));
        for line in [
            "#5 [rust 1/1] FROM docker.io/library/rust:1.99.0@sha256:27",
            "#5 CACHED",
            "#12 [open-ontologies 6/7] WORKDIR /src",
            "#12 CACHED",
            "#13 [open-ontologies 7/7] RUN --mount=type=secret,id=ca_bundle cargo build",
            "#13 51.27    Compiling icu_locale_core v2.2.0",
            "#14 [control-plane 8/8] RUN cargo build",
            "#13 51.99     Building [=====>        ] 193/386: arrow, parquet",
        ] {
            build.line(line);
        }
        assert_eq!(build.now(), "Open Ontologies 50%, Control Plane");
        let half = build.fraction();
        assert!(half > 0.0 && half < 1.0, "{half}");
        build.line("#13 55.0     Building [=============>] 386/386: open-ontologies(bin)");
        assert!(
            build.now().starts_with("Open Ontologies 99%"),
            "not done yet"
        );
        for odd in [
            "",
            "#",
            "#x y",
            "#14",
            "#99 DONE 9.0s",
            "#14 1.0 Building [=> ] a/b",
        ] {
            build.line(odd);
        }
        build.line("#13 DONE 185.4s");
        build.line("#14 CACHED");
        assert_eq!((build.now().as_str(), build.fraction()), ("", 1.0));
    }

    #[test]
    fn a_pull_counts_complete_layers() {
        let mut pull = Pull::new("apache/polaris:1.9.1", 2, 2);
        for line in [
            "docker.io/apache/polaris@sha256:12: Pulling from apache/polaris",
            "0a1b: Pulling fs layer",
            "0a1c: Already exists",
            "0a1b: Download complete",
            "Status: Downloaded newer image",
        ] {
            pull.line(line);
        }
        assert_eq!(pull.now(), "apache/polaris:1.9.1 50% (2 of 2)");
        assert_eq!(pull.fraction(), 0.75);
        pull.line("0a1b: Pull complete");
        assert_eq!(pull.fraction(), 1.0);
    }

    #[test]
    fn the_bar_fits_one_line() {
        let time = Duration::from_secs(185);
        assert_eq!(
            bar(0.25, time, "Images", "Control Plane 50%"),
            "[######------------------]  25%  3 min 05 s  Images: Control Plane 50%"
        );
        assert!(bar(1.0, time, "Images", &"x".repeat(200)).len() == LINE_CHARS);
        assert!(bar(0.0, time, "Docker", "").ends_with("  Docker"));
    }

    #[test]
    fn control_characters_are_removed() {
        assert_eq!(
            plain("\x1b[1m\x1b[32m  Building\x1b[0m [=> ] 1/2\x07"),
            "  Building [=> ] 1/2"
        );
        assert_eq!(plain("\x1b"), "");
    }

    #[test]
    fn a_failure_shows_the_last_lines_and_the_log() {
        let log = std::env::temp_dir().join(format!("mg-cli-progress-{}.log", std::process::id()));
        let mut progress = Progress::new(&[1.0], &log).expect("log file");
        progress.step("Images");
        let mut command = Command::new("sh");
        command.args(["-c", "seq 1 40; echo broken; exit 3"]);
        let error = progress.run(command, &mut Quiet).expect_err("fails");
        assert!(error.starts_with("Images failed"), "{error}");
        assert!(
            error.contains("broken") && error.contains("\n40\n"),
            "{error}"
        );
        assert!(!error.contains("\n9\n"), "{error}");
        assert!(error.contains(&log.display().to_string()), "{error}");
        let text = std::fs::read_to_string(&log).expect("log");
        assert!(
            text.starts_with("== Images\n1\n") && text.contains("broken"),
            "{text}"
        );
        let _ = std::fs::remove_file(&log);
    }
}
