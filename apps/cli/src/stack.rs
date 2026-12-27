//! `up`, `status`, `down` and `token`: the Playground as one product.
//!
//! Founder decision of 2026-12-25: users see one product, started with one
//! command, with one URL (the web UI). `up` does what a developer did with
//! the scripts under `deployments/compose/scripts/`, in order, and each step
//! is safe to repeat: it keeps the generated credentials and the data, and
//! starts only what is not running yet. It loads none of the developers'
//! override files (`compose.dev.yaml` and the like), so the web UI is the
//! only published port.
//!
//! The images are built from this checkout (`scripts/images.sh`): publishing
//! them is a later, separate decision (D011), so the command runs inside a
//! checkout of the repository.

use morrow_glow_defaults::WEB_CONTAINER_PORT;
use std::fmt::Write as _;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use crate::docker::Runner;

/// The Compose files of the product, relative to the checkout, in the order
/// Compose merges them.
const COMPOSE_FILES: [&str; 4] = [
    "deployments/compose/compose.yaml",
    "demo/ingestion/compose.ingest.yaml",
    "demo/dagster/compose.dagster.yaml",
    "deployments/compose/compose.control-plane.yaml",
];
/// The profiles `up` starts: the pipeline and the Control Plane with the web
/// UI. Not the developers' tools (`dagster-ui`, `dbt`, `ingest`).
const PROFILES: [&str; 2] = ["dagster", "control-plane"];
/// Every profile of those files, so that `down` and `status` also see what
/// a developer started.
const ALL_PROFILES: [&str; 4] = ["dagster", "control-plane", "dagster-ui", "ingest"];
/// The demo data's configuration inside the pipeline image.
const GENERATOR_CONFIG: &str = "/opt/morrow-glow/generator/generator.toml";
const PIPELINE_IMAGE: &str = "morrow-glow-pipeline:local";
/// Seconds `up` waits for every service to be healthy. The first start
/// creates the catalog and loads the code location.
const WAIT_SECONDS: &str = "600";

/// Where the checkout and its local state are.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Checkout {
    pub root: PathBuf,
    /// `deployments/compose/secrets`, or `MG_COMPOSE_SECRETS_DIR`.
    pub secrets: PathBuf,
    /// The generated batches, `data/local/landing`, or `MG_LANDING_DIR`.
    pub landing: PathBuf,
    /// The web UI's port on 127.0.0.1 (`MG_WEB_PORT`, default 8000).
    pub web_port: String,
}

impl Checkout {
    /// Finds the checkout that holds `start` (the current directory), with
    /// the same environment overrides as the scripts.
    pub fn find(start: &Path, env: impl Fn(&str) -> Option<String>) -> Result<Self, String> {
        let root = start
            .ancestors()
            .find(|dir| {
                dir.join(COMPOSE_FILES[0]).is_file() && dir.join(COMPOSE_FILES[3]).is_file()
            })
            .ok_or_else(|| {
                format!(
                    "{} is not inside a morrow-glow checkout; run the command in the repository",
                    start.display()
                )
            })?
            .to_path_buf();
        let set = |name: &str| env(name).filter(|v| !v.is_empty());
        let secrets = set("MG_COMPOSE_SECRETS_DIR")
            .map_or_else(|| root.join("deployments/compose/secrets"), PathBuf::from);
        let landing =
            set("MG_LANDING_DIR").map_or_else(|| root.join("data/local/landing"), PathBuf::from);
        // The host port defaults to the web UI's port inside its container.
        let web_port = set("MG_WEB_PORT").unwrap_or_else(|| WEB_CONTAINER_PORT.to_string());
        if !web_port.bytes().all(|b| b.is_ascii_digit()) || web_port.is_empty() {
            return Err(format!(
                "MG_WEB_PORT must be a port number, not {web_port:?}"
            ));
        }
        Ok(Self {
            root,
            secrets,
            landing,
            web_port,
        })
    }

    fn env_file(&self) -> PathBuf {
        self.secrets.join("compose.env")
    }

    pub fn url(&self) -> String {
        format!("http://127.0.0.1:{}", self.web_port)
    }

    /// `docker compose` arguments for the product's files and `profiles`,
    /// followed by `rest`.
    pub fn compose_args(&self, profiles: &[&str], rest: &[&str]) -> Vec<String> {
        let mut args = vec![
            "compose".to_owned(),
            "--progress".to_owned(),
            "quiet".to_owned(),
            "--project-directory".to_owned(),
            self.root.join("deployments/compose").display().to_string(),
            // Shared constants (ports, container user ids, ADR-0022) first:
            // a later env file wins, so the secrets cannot be overridden by them.
            "--env-file".to_owned(),
            self.root.join("config/defaults.env").display().to_string(),
            "--env-file".to_owned(),
            self.env_file().display().to_string(),
        ];
        for file in COMPOSE_FILES {
            args.push("-f".to_owned());
            args.push(self.root.join(file).display().to_string());
        }
        for profile in profiles {
            args.push("--profile".to_owned());
            args.push((*profile).to_owned());
        }
        args.extend(rest.iter().map(|s| (*s).to_owned()));
        args
    }

    fn compose_env(&self) -> Vec<(String, String)> {
        vec![
            (
                "MG_LANDING_DIR".to_owned(),
                self.landing.display().to_string(),
            ),
            ("MG_WEB_PORT".to_owned(), self.web_port.clone()),
        ]
    }
}

/// One step of `up`: prints what it does, runs it, and on failure returns
/// its output.
fn step(label: &str, mut command: Command) -> Result<(), String> {
    println!("- {label}");
    let out = command
        .stdin(Stdio::null())
        .output()
        .map_err(|e| format!("{label}: cannot start: {e}"))?;
    if out.status.success() {
        Ok(())
    } else {
        Err(format!(
            "{label} failed:\n{}{}",
            String::from_utf8_lossy(&out.stdout),
            String::from_utf8_lossy(&out.stderr)
        ))
    }
}

/// The current user's numeric ids, so that the generated batches belong to
/// the user and not to root.
fn user_ids() -> Result<String, String> {
    let id = |flag: &str| -> Result<String, String> {
        let out = Command::new("id")
            .arg(flag)
            .output()
            .map_err(|e| format!("cannot run id: {e}"))?;
        let value = String::from_utf8_lossy(&out.stdout).trim().to_owned();
        if out.status.success() && !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit()) {
            Ok(value)
        } else {
            Err("cannot read the user's id".to_owned())
        }
    };
    Ok(format!("{}:{}", id("-u")?, id("-g")?))
}

/// `up`: credentials, images, demo data, then every service, waiting until
/// each is healthy. Prints the one URL and how to sign in.
pub fn up(checkout: &Checkout) -> Result<String, String> {
    let scripts = checkout.root.join("deployments/compose/scripts");
    let mut secrets = Command::new("sh");
    secrets
        .arg(scripts.join("init-secrets.sh"))
        .env("MG_COMPOSE_SECRETS_DIR", &checkout.secrets);
    step("credentials (generated once, then kept)", secrets)?;

    let mut images = Command::new("sh");
    images.arg(scripts.join("images.sh"));
    step(
        "images morrow-glow, morrow-glow-dagster and morrow-glow-pipeline (built from this checkout; the first build takes a while)",
        images,
    )?;

    std::fs::create_dir_all(&checkout.landing)
        .map_err(|e| format!("{}: {e}", checkout.landing.display()))?;
    let landing = checkout
        .landing
        .canonicalize()
        .map_err(|e| format!("{}: {e}", checkout.landing.display()))?;
    let mut generate = Command::new("docker");
    generate.args([
        "run",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/tmp",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--user",
        &user_ids()?,
        "-e",
        "HOME=/tmp",
        "-v",
        &format!("{}:/out", landing.display()),
        PIPELINE_IMAGE,
        "python3",
        "-I",
        "/opt/morrow-glow/generator/generate.py",
        "generate",
        "--config",
        GENERATOR_CONFIG,
        "--out",
        "/out",
    ]);
    step(
        "demo data (synthetic; files already there are verified, not rewritten)",
        generate,
    )?;

    let mut start = Command::new("docker");
    start
        .args(checkout.compose_args(
            &PROFILES,
            &[
                "up",
                "-d",
                "--no-build",
                "--wait",
                "--wait-timeout",
                WAIT_SECONDS,
            ],
        ))
        .envs(checkout.compose_env());
    step("services (waits until each is healthy)", start)?;

    Ok(format!(
        "\nmorrow-glow is running: {url}\n\
         Sign in with the access token, which `morrow-glow token` prints.\n\
         `morrow-glow status` shows each part; `morrow-glow down` stops it and keeps the data.\n",
        url = checkout.url()
    ))
}

/// `down`: stops and removes the containers; the volumes (catalog, objects,
/// run history) and the credentials stay, so `up` continues where it was.
pub fn down(runner: &dyn Runner, checkout: &Checkout) -> Result<String, String> {
    let args = checkout.compose_args(&ALL_PROFILES, &["down", "--remove-orphans"]);
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let out = runner.run_env(&args, &checkout.compose_env())?;
    if out.success {
        Ok(
            "Stopped. The data and the credentials are kept; `morrow-glow up` starts it again.\n"
                .to_owned(),
        )
    } else {
        Err(format!("docker compose down failed:\n{}", out.stderr))
    }
}

/// `token`: the access token for the web UI's sign-in, from the generated
/// credentials. Printed only on request.
pub fn token(checkout: &Checkout) -> Result<String, String> {
    let file = checkout.env_file();
    let text = std::fs::read_to_string(&file)
        .map_err(|_| format!("{} not found; run `morrow-glow up` first", file.display()))?;
    text.lines()
        .find_map(|line| line.strip_prefix("MG_CONTROL_PLANE_TOKEN="))
        .filter(|t| !t.is_empty())
        .map(|t| format!("{t}\n"))
        .ok_or_else(|| {
            format!(
                "{} holds no access token; run `morrow-glow up`",
                file.display()
            )
        })
}

/// What a user sees of the stack: parts, not containers.
const PARTS: &[(&str, &[&str])] = &[
    ("Web UI", &["web"]),
    ("Control Plane API (internal)", &["control-plane"]),
    (
        "Pipeline (Dagster)",
        &["dagster-code", "dagster-daemon", "dagster-webserver-ops"],
    ),
    ("Catalog (Polaris, PostgreSQL)", &["polaris", "postgres"]),
    ("Object storage (RustFS)", &["rustfs"]),
];

/// One container of `docker compose ps -a --format json`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Container {
    pub service: String,
    pub state: String,
    pub health: String,
    pub exit_code: i64,
    pub job: bool,
}

/// Reads `docker compose ps --format json`: one object per line (Compose
/// 2.21 and later) or one array.
pub fn parse_ps(text: &str) -> Result<Vec<Container>, String> {
    let values: Vec<serde_json::Value> = match text.trim_start().chars().next() {
        None => Vec::new(),
        Some('[') => serde_json::from_str(text).map_err(|e| format!("docker compose ps: {e}"))?,
        Some(_) => text
            .lines()
            .filter(|l| !l.trim().is_empty())
            .map(|l| serde_json::from_str(l).map_err(|e| format!("docker compose ps: {e}")))
            .collect::<Result<_, _>>()?,
    };
    Ok(values
        .iter()
        .map(|v| {
            let text = |key: &str| {
                v.get(key)
                    .and_then(|x| x.as_str())
                    .unwrap_or_default()
                    .to_owned()
            };
            Container {
                service: text("Service"),
                state: text("State"),
                health: text("Health"),
                exit_code: v
                    .get("ExitCode")
                    .and_then(serde_json::Value::as_i64)
                    .unwrap_or(0),
                job: text("Labels")
                    .split(',')
                    .any(|l| l.trim() == "morrow-glow.role=job"),
            }
        })
        .collect())
}

/// The state of one part, in words, and whether it is fine.
fn part_state(services: &[&str], containers: &[Container]) -> (bool, String) {
    let mut worst = (true, "running".to_owned());
    for service in services {
        let found = containers.iter().find(|c| c.service == *service);
        let state = match found {
            None => (false, "not started".to_owned()),
            Some(c) if c.state != "running" => (false, format!("{service} {}", c.state)),
            Some(c) if c.health == "unhealthy" => (false, format!("{service} unhealthy")),
            Some(c) if c.health == "starting" => (false, format!("{service} starting")),
            Some(_) => continue,
        };
        // "not started" for every service of the part reads as one word.
        if worst.0 || state.1 != "not started" {
            worst = state;
        }
    }
    worst
}

/// `status`: one line per part, then the one-shot jobs; `Ok(true)` when
/// every part runs and is healthy.
pub fn status(runner: &dyn Runner, checkout: &Checkout) -> Result<(bool, String), String> {
    let args = checkout.compose_args(&ALL_PROFILES, &["ps", "-a", "--format", "json"]);
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let out = runner.run_env(&args, &checkout.compose_env())?;
    if !out.success {
        return Err(format!("docker compose ps failed:\n{}", out.stderr));
    }
    Ok(summarise(&parse_ps(&out.stdout)?, &checkout.url()))
}

/// The text of `status` for these containers.
pub fn summarise(containers: &[Container], url: &str) -> (bool, String) {
    let mut text = String::new();
    let mut all = true;
    if containers.is_empty() {
        return (
            false,
            "morrow-glow is not running; `morrow-glow up` starts it.\n".to_owned(),
        );
    }
    for (name, services) in PARTS {
        let (fine, state) = part_state(services, containers);
        all &= fine;
        let mark = if fine { "ok  " } else { "--  " };
        let at = if fine && *name == "Web UI" {
            format!(" at {url}")
        } else {
            String::new()
        };
        let _ = writeln!(text, "{mark}{name}: {state}{at}");
    }
    let failed: Vec<&str> = containers
        .iter()
        .filter(|c| c.job && c.state == "exited" && c.exit_code != 0)
        .map(|c| c.service.as_str())
        .collect();
    if failed.is_empty() {
        let _ = writeln!(text, "ok  Setup jobs: done");
    } else {
        all = false;
        let _ = writeln!(text, "--  Setup jobs: failed: {}", failed.join(", "));
    }
    (all, text)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn container(service: &str, state: &str, health: &str) -> Container {
        Container {
            service: service.to_owned(),
            state: state.to_owned(),
            health: health.to_owned(),
            exit_code: 0,
            job: false,
        }
    }

    fn running() -> Vec<Container> {
        PARTS
            .iter()
            .flat_map(|(_, s)| s.iter())
            .map(|s| container(s, "running", "healthy"))
            .collect()
    }

    #[test]
    fn every_part_running_is_fine_and_shows_the_url() {
        let (fine, text) = summarise(&running(), "http://127.0.0.1:8000");
        assert!(fine, "{text}");
        assert!(
            text.starts_with("ok  Web UI: running at http://127.0.0.1:8000\n"),
            "{text}"
        );
        assert!(text.contains("ok  Setup jobs: done"), "{text}");
    }

    #[test]
    fn a_missing_or_unhealthy_service_marks_its_part() {
        let mut list = running();
        list.retain(|c| c.service != "web");
        list.iter_mut()
            .filter(|c| c.service == "polaris")
            .for_each(|c| c.health = "unhealthy".to_owned());
        let (fine, text) = summarise(&list, "u");
        assert!(!fine);
        assert!(text.contains("--  Web UI: not started\n"), "{text}");
        assert!(
            text.contains("--  Catalog (Polaris, PostgreSQL): polaris unhealthy\n"),
            "{text}"
        );
        assert!(!text.contains(" at u"), "{text}");
    }

    #[test]
    fn a_failed_job_is_named() {
        let mut list = running();
        list.push(Container {
            exit_code: 1,
            job: true,
            ..container("lakehouse-bootstrap", "exited", "")
        });
        list.push(Container {
            job: true,
            ..container("dlt-runs-init", "exited", "")
        });
        let (fine, text) = summarise(&list, "u");
        assert!(!fine);
        assert!(
            text.contains("--  Setup jobs: failed: lakehouse-bootstrap\n"),
            "{text}"
        );
    }

    #[test]
    fn nothing_running_says_how_to_start() {
        let (fine, text) = summarise(&[], "u");
        assert!(!fine);
        assert!(text.contains("morrow-glow up"), "{text}");
    }

    #[test]
    fn ps_lines_and_arrays_are_read() {
        let line = r#"{"Service":"web","State":"running","Health":"healthy","ExitCode":0,"Labels":"a=b"}
{"Service":"polaris-bootstrap","State":"exited","Health":"","ExitCode":3,"Labels":"x=y,morrow-glow.role=job"}
"#;
        let list = parse_ps(line).expect("lines");
        assert_eq!(list.len(), 2);
        assert_eq!(list[0], container("web", "running", "healthy"));
        assert!(list[1].job && list[1].exit_code == 3);
        let array = format!("[{}]", line.trim().replace('\n', ","));
        assert_eq!(parse_ps(&array).expect("array"), list);
        assert_eq!(parse_ps("").expect("empty"), Vec::new());
        assert!(parse_ps("{not json").is_err());
    }

    #[test]
    fn compose_args_use_only_the_product_files() {
        let checkout = Checkout {
            root: PathBuf::from("/r"),
            secrets: PathBuf::from("/s"),
            landing: PathBuf::from("/l"),
            web_port: "8000".to_owned(),
        };
        let args = checkout.compose_args(&PROFILES, &["up"]);
        let joined = args.join(" ");
        assert!(joined.starts_with("compose --progress quiet --project-directory /r/deployments/compose --env-file /r/config/defaults.env --env-file /s/compose.env"), "{joined}");
        assert!(!joined.contains(".dev.yaml"), "{joined}");
        assert!(
            joined.ends_with("--profile dagster --profile control-plane up"),
            "{joined}"
        );
        assert_eq!(args.iter().filter(|a| *a == "-f").count(), 4);
    }

    #[test]
    fn the_checkout_is_found_upwards_with_the_scripts_overrides() {
        let root = std::env::temp_dir().join(format!("mg-cli-checkout-{}", std::process::id()));
        for file in COMPOSE_FILES {
            let path = root.join(file);
            std::fs::create_dir_all(path.parent().expect("parent")).expect("mkdir");
            std::fs::write(path, "").expect("write");
        }
        let below = root.join("demo/dagster");
        let none = |_: &str| None;
        let found = Checkout::find(&below, none).expect("found");
        assert_eq!(found.root, root);
        assert_eq!(found.landing, root.join("data/local/landing"));
        assert_eq!(found.url(), "http://127.0.0.1:8000");
        let env = |name: &str| match name {
            "MG_WEB_PORT" => Some("18001".to_owned()),
            "MG_LANDING_DIR" => Some("/x".to_owned()),
            _ => None,
        };
        let found = Checkout::find(&below, env).expect("found");
        assert_eq!(
            (found.web_port.as_str(), found.landing),
            ("18001", PathBuf::from("/x"))
        );
        let bad = |name: &str| (name == "MG_WEB_PORT").then(|| "80; rm".to_owned());
        assert!(Checkout::find(&below, bad).is_err());
        assert!(Checkout::find(Path::new("/"), none).is_err());
        let _ = std::fs::remove_dir_all(&root);
    }
}
