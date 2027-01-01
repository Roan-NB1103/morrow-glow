//! Command-line entry point.
//!
//! The binary and crate names are provisional (decision D001 in
//! `AGENTS.md`). Implemented: `--help`, `--version`, `up`, `status`, `down`,
//! `token` (the Playground as one product, founder decision 2026-12-25), a
//! minimal `doctor`, `extract dbt` and `extract dlt` (ADR-0014).
//! The other commands described in `GRAND_DESIGN.md` §3 (`init`,
//! `demo seed`, ...) are planned and rejected as unknown.

mod docker;
mod doctor;
mod extract;
mod features;
mod install;
mod progress;
mod stack;

use morrow_glow_defaults::WEB_CONTAINER_PORT;
use std::fmt;
use std::io::{self, Write};
use std::process::ExitCode;

const NAME: &str = env!("CARGO_BIN_NAME");
const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Exit code for command-line usage errors, as used by common argument
/// parsers and shell built-ins.
const EXIT_USAGE: u8 = 2;

/// Compose project checked by `doctor` when neither `--project` nor
/// `COMPOSE_PROJECT_NAME` names one (`name:` in `deployments/compose/compose.yaml`).
const DEFAULT_PROJECT: &str = "morrow-glow";

/// What the command line asked for.
#[derive(Debug, PartialEq, Eq)]
enum Action {
    Help,
    Version,
    /// `doctor [--project NAME]`.
    Doctor {
        project: Option<String>,
    },
    /// `extract dbt --target-dir DIR --catalogs FILE --environment NAME [--read-at TIME]`.
    ExtractDbt(extract::DbtArgs),
    /// `extract dlt --run-dir DIR --environment NAME [--read-at TIME]`.
    ExtractDlt(extract::DltArgs),
    /// `up [--select | --with LIST] [--yes] [--rebuild]`.
    Up(stack::UpArgs),
    /// `install-ontology`, which `up` starts in the background.
    InstallOntology,
    /// `status`, `down`, `token`.
    Status,
    Down,
    Token,
}

/// A command line that cannot be acted on.
#[derive(Debug, PartialEq, Eq)]
enum UsageError {
    /// The first argument is not a known command or option.
    Unknown(String),
    /// An argument follows an option that takes none.
    Unexpected(String),
    /// An option needs a value that is missing or empty.
    MissingValue(&'static str),
    /// A required option is missing.
    Required(&'static str),
    /// An option's value is not in the form it needs.
    InvalidValue(&'static str, String),
}

impl fmt::Display for UsageError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // `{:?}` quotes the argument and escapes control characters, so a
        // crafted argument cannot inject terminal escape sequences.
        match self {
            Self::Unknown(arg) => write!(f, "unknown command or option {arg:?}"),
            Self::Unexpected(arg) => write!(f, "unexpected argument {arg:?}"),
            Self::MissingValue(option) => write!(f, "{option} needs a value"),
            Self::Required(option) => write!(f, "{option} is required"),
            Self::InvalidValue(option, value) => write!(f, "invalid value for {option}: {value:?}"),
        }
    }
}

/// Parses the arguments after the program name.
fn parse<I>(args: I) -> Result<Action, UsageError>
where
    I: IntoIterator<Item = String>,
{
    let mut args = args.into_iter();
    let action = match args.next().as_deref() {
        None | Some("-h" | "--help" | "help") => Action::Help,
        Some("-V" | "--version") => Action::Version,
        Some("up") => return parse_up(args),
        Some("status") => Action::Status,
        Some("down") => Action::Down,
        Some("token") => Action::Token,
        Some("doctor") => {
            let project = match args.next().as_deref() {
                None => None,
                Some("--project") => match args.next() {
                    Some(name) if !name.is_empty() => Some(name),
                    _ => return Err(UsageError::MissingValue("--project")),
                },
                Some(other) => return Err(UsageError::Unexpected(other.to_owned())),
            };
            Action::Doctor { project }
        }
        Some("extract") => match args.next().as_deref() {
            Some("dbt") => return extract::parse_dbt(args).map(Action::ExtractDbt),
            Some("dlt") => return extract::parse_dlt(args).map(Action::ExtractDlt),
            Some(other) => return Err(UsageError::Unknown(format!("extract {other}"))),
            None => return Err(UsageError::Unknown("extract".to_owned())),
        },
        Some(install::COMMAND) => Action::InstallOntology,
        Some(other) => return Err(UsageError::Unknown(other.to_owned())),
    };
    match args.next() {
        None => Ok(action),
        Some(extra) => Err(UsageError::Unexpected(extra)),
    }
}

/// The options of `up`; the last choice of features wins.
fn parse_up(mut args: impl Iterator<Item = String>) -> Result<Action, UsageError> {
    let mut up = stack::UpArgs::default();
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--select" => up.install = features::Choice::Ask,
            "--with" => {
                let list = args.next().ok_or(UsageError::MissingValue("--with"))?;
                up.install = features::parse(&list)
                    .map_err(|name| UsageError::InvalidValue("--with", name))?;
            }
            "-y" | "--yes" => up.yes = true,
            "--rebuild" => up.rebuild = true,
            _ => return Err(UsageError::Unexpected(arg)),
        }
    }
    Ok(Action::Up(up))
}

fn help() -> String {
    format!(
        "{NAME} {VERSION} (preview skeleton)\n\
         \n\
         Usage: {NAME} [--help | --version]\n\
         \x20      {NAME} up [--select | --with FEATURES] [--yes] [--rebuild]\n\
         \x20      {NAME} status | down | token\n\
         \x20      {NAME} doctor [--project NAME]\n\
         \x20      {NAME} extract dbt --target-dir DIR --catalogs FILE --environment NAME\n\
         \x20                         [--read-at YYYY-MM-DDTHH:MM:SSZ]\n\
         \x20      {NAME} extract dlt --run-dir DIR --environment NAME\n\
         \x20                         [--read-at YYYY-MM-DDTHH:MM:SSZ]\n\
         \n\
         Commands:\n\
         \x20 up       Start morrow-glow from this checkout: credentials (once), the\n\
         \x20          images, the synthetic demo data, every service; waits until each is\n\
         \x20          healthy and prints the one URL, the web UI on 127.0.0.1. Safe to\n\
         \x20          repeat: images are built on the first run, then only what changed.\n\
         \x20          The first run asks what to install and shows the size and the time\n\
         \x20          before it starts. The choice is kept; --select asks again, --with\n\
         \x20          sets it: all, none, or a list of metrics, ontology. --yes starts\n\
         \x20          without the question. --rebuild builds the images from the start.\n\
         \x20          The full log is in data/local/up.log.\n\
         \x20          Port: MG_WEB_PORT (default {WEB_CONTAINER_PORT}).\n\
         \x20 status   One line per part (web UI, pipeline, catalog, storage, setup jobs).\n\
         \x20          Exit status 1 if a part is not running or not healthy.\n\
         \x20 down     Stop it; the data and the credentials are kept.\n\
         \x20 token    Print the access token for the web UI's sign-in.\n\
         \x20 doctor   Check a running Playground: ports only on loopback, no default or\n\
         \x20          plain-text credentials, telemetry switches off, services healthy.\n\
         \x20          Project: --project, else COMPOSE_PROJECT_NAME, else {DEFAULT_PROJECT}.\n\
         \x20          Exit status 1 if any check fails.\n\
         \x20 extract  Print metadata as JSON Lines (ADR-0014). dbt: a dbt invocation's target\n\
         \x20          directory (manifest.json, run_results.json) and the project's\n\
         \x20          catalogs.yml give its models, sources, run and relations. dlt: one\n\
         \x20          load's run directory (load.json and dlt's schema, written by the\n\
         \x20          demo's ingestion) gives the pipeline, its Bronze tables and the\n\
         \x20          run. Reads files only: no network, no credentials. --read-at sets the\n\
         \x20          read time in the provenance (default: now). On a refused artifact:\n\
         \x20          one JSON error line on stderr, exit status 1, nothing on stdout.\n\
         \n\
         Planned (GRAND_DESIGN.md section 3): init, demo seed, demo verify.\n\
         The binary name is provisional (decision D001).\n"
    )
}

/// Runs `up`, `status`, `down` or `token` in the checkout around the
/// current directory.
fn stack(action: &Action) -> (io::Result<()>, u8) {
    let checkout = std::env::current_dir()
        .map_err(|e| e.to_string())
        .and_then(|dir| stack::Checkout::find(&dir, |name| std::env::var(name).ok()));
    let result = checkout.and_then(|checkout| match action {
        Action::Up(up) => stack::up(&docker::DockerCli, &checkout, up).map(|text| (text, 0)),
        Action::Status => {
            stack::status(&docker::DockerCli, &checkout).map(|(fine, text)| (text, u8::from(!fine)))
        }
        Action::InstallOntology => install::run(&checkout).map(|()| (String::new(), 0)),
        Action::Down => stack::down(&docker::DockerCli, &checkout).map(|text| (text, 0)),
        _ => stack::token(&checkout).map(|text| (text, 0)),
    });
    match result {
        Ok((text, code)) => (io::stdout().write_all(text.as_bytes()), code),
        Err(message) => (writeln!(io::stderr(), "error: {message}"), 1),
    }
}

/// Prints the records of an extraction, or only its error.
fn extracted(
    result: Result<Vec<u8>, morrow_glow_connector_sdk::ExtractError>,
) -> (io::Result<()>, u8) {
    match result {
        Ok(lines) => (io::stdout().lock().write_all(&lines), 0),
        Err(error) => (writeln!(io::stderr(), "{}", error.to_json_line()), 1),
    }
}

fn main() -> ExitCode {
    // Non-UTF-8 arguments are converted lossily instead of panicking.
    let args = std::env::args_os()
        .skip(1)
        .map(|arg| arg.to_string_lossy().into_owned());

    let (result, code) = match parse(args) {
        Ok(Action::Help) => (io::stdout().write_all(help().as_bytes()), 0),
        Ok(Action::Version) => (writeln!(io::stdout(), "{NAME} {VERSION}"), 0),
        Ok(Action::Doctor { project }) => {
            let project = project
                .or_else(|| {
                    std::env::var("COMPOSE_PROJECT_NAME")
                        .ok()
                        .filter(|p| !p.is_empty())
                })
                .unwrap_or_else(|| DEFAULT_PROJECT.to_owned());
            let report = doctor::run(&docker::DockerCli, &project);
            let mut text: String = report.findings.iter().map(|f| format!("{f}\n")).collect();
            text.push_str(&format!("{}\n", report.summary()));
            (
                io::stdout().write_all(text.as_bytes()),
                u8::from(report.failed()),
            )
        }
        Ok(
            action @ (Action::Up(_)
            | Action::InstallOntology
            | Action::Status
            | Action::Down
            | Action::Token),
        ) => stack(&action),
        Ok(Action::ExtractDbt(dbt)) => extracted(extract::run_dbt(&dbt)),
        Ok(Action::ExtractDlt(dlt)) => extracted(extract::run_dlt(&dlt)),
        Err(error) => (
            writeln!(
                io::stderr(),
                "error: {error}\nRun `{NAME} --help` for usage."
            ),
            EXIT_USAGE,
        ),
    };
    match result {
        Ok(()) => ExitCode::from(code),
        // Output could not be written (for example a closed pipe).
        Err(_) => ExitCode::FAILURE,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(|s| (*s).to_owned()).collect()
    }

    #[test]
    fn no_arguments_show_help() {
        assert_eq!(parse(args(&[])), Ok(Action::Help));
    }

    #[test]
    fn help_spellings() {
        for spelling in ["-h", "--help", "help"] {
            assert_eq!(parse(args(&[spelling])), Ok(Action::Help), "{spelling}");
        }
    }

    #[test]
    fn version_spellings() {
        for spelling in ["-V", "--version"] {
            assert_eq!(parse(args(&[spelling])), Ok(Action::Version), "{spelling}");
        }
    }

    #[test]
    fn planned_commands_are_rejected() {
        assert_eq!(
            parse(args(&["init"])),
            Err(UsageError::Unknown("init".to_owned()))
        );
    }

    #[test]
    fn stack_commands_take_no_arguments() {
        let up = |install, yes, rebuild| {
            Ok(Action::Up(stack::UpArgs {
                install,
                yes,
                rebuild,
            }))
        };
        assert_eq!(
            parse(args(&["up"])),
            up(features::Choice::Kept, false, false)
        );
        assert_eq!(
            parse(args(&["up", "--select", "--rebuild"])),
            up(features::Choice::Ask, false, true)
        );
        assert_eq!(
            parse(args(&["up", "--with", "ontology", "--yes"])),
            up(
                features::Choice::With(vec!["ontology".to_owned()]),
                true,
                false
            )
        );
        assert_eq!(
            parse(args(&["up", "--with", "x"])),
            Err(UsageError::InvalidValue("--with", "x".to_owned()))
        );
        assert_eq!(
            parse(args(&["up", "--with"])),
            Err(UsageError::MissingValue("--with"))
        );
        assert_eq!(
            parse(args(&["up", "--force"])),
            Err(UsageError::Unexpected("--force".to_owned()))
        );
        assert_eq!(parse(args(&["status"])), Ok(Action::Status));
        assert_eq!(parse(args(&["down"])), Ok(Action::Down));
        assert_eq!(parse(args(&["token"])), Ok(Action::Token));
        assert_eq!(
            parse(args(&["down", "--volumes"])),
            Err(UsageError::Unexpected("--volumes".to_owned()))
        );
    }

    #[test]
    fn doctor_arguments() {
        assert_eq!(
            parse(args(&["doctor"])),
            Ok(Action::Doctor { project: None })
        );
        assert_eq!(
            parse(args(&["doctor", "--project", "mg-test"])),
            Ok(Action::Doctor {
                project: Some("mg-test".to_owned())
            })
        );
        assert_eq!(
            parse(args(&["doctor", "--project"])),
            Err(UsageError::MissingValue("--project"))
        );
        assert_eq!(
            parse(args(&["doctor", "--project", ""])),
            Err(UsageError::MissingValue("--project"))
        );
        assert_eq!(
            parse(args(&["doctor", "--fix"])),
            Err(UsageError::Unexpected("--fix".to_owned()))
        );
        assert_eq!(
            parse(args(&["doctor", "--project", "a", "b"])),
            Err(UsageError::Unexpected("b".to_owned()))
        );
    }

    #[test]
    fn extract_dbt_arguments() {
        let ok = extract::DbtArgs {
            target_dir: "t".into(),
            catalogs: "c.yml".into(),
            environment: "playground".into(),
            read_at: None,
        };
        let base = [
            "extract",
            "dbt",
            "--target-dir",
            "t",
            "--catalogs",
            "c.yml",
            "--environment",
            "playground",
        ];
        assert_eq!(parse(args(&base)), Ok(Action::ExtractDbt(ok.clone())));
        let mut with_time = base.to_vec();
        with_time.extend(["--read-at", "2026-12-13T13:00:00Z"]);
        assert_eq!(
            parse(args(&with_time)),
            Ok(Action::ExtractDbt(extract::DbtArgs {
                read_at: morrow_glow_connector_sdk::Timestamp::parse("2026-12-13T13:00:00Z"),
                ..ok
            }))
        );
        let cases: &[(&[&str], UsageError)] = &[
            (&["extract"], UsageError::Unknown("extract".into())),
            (
                &["extract", "airbyte"],
                UsageError::Unknown("extract airbyte".into()),
            ),
            (&["extract", "dbt"], UsageError::Required("--target-dir")),
            (
                &["extract", "dbt", "--target-dir", "t", "--catalogs", "c"],
                UsageError::Required("--environment"),
            ),
            (
                &["extract", "dbt", "--target-dir"],
                UsageError::MissingValue("--target-dir"),
            ),
            (
                &["extract", "dbt", "--target-dir", ""],
                UsageError::MissingValue("--target-dir"),
            ),
            (
                &["extract", "dbt", "--target-dir", "a", "--target-dir", "b"],
                UsageError::Unexpected("--target-dir".into()),
            ),
            (
                &["extract", "dbt", "--force"],
                UsageError::Unexpected("--force".into()),
            ),
            (
                &["extract", "dbt", "--read-at", "2026-12-13"],
                UsageError::InvalidValue("--read-at", "2026-12-13".into()),
            ),
        ];
        for (list, error) in cases {
            assert_eq!(parse(args(list)).as_ref(), Err(error), "{list:?}");
        }
    }

    #[test]
    fn extract_dlt_arguments() {
        let ok = extract::DltArgs {
            run_dir: "runs/p/1.2".into(),
            environment: "playground".into(),
            read_at: None,
        };
        let base = [
            "extract",
            "dlt",
            "--environment",
            "playground",
            "--run-dir",
            "runs/p/1.2",
        ];
        assert_eq!(parse(args(&base)), Ok(Action::ExtractDlt(ok.clone())));
        let mut with_time = base.to_vec();
        with_time.extend(["--read-at", "2026-12-13T21:00:00Z"]);
        assert_eq!(
            parse(args(&with_time)),
            Ok(Action::ExtractDlt(extract::DltArgs {
                read_at: morrow_glow_connector_sdk::Timestamp::parse("2026-12-13T21:00:00Z"),
                ..ok
            }))
        );
        let cases: &[(&[&str], UsageError)] = &[
            (&["extract", "dlt"], UsageError::Required("--run-dir")),
            (
                &["extract", "dlt", "--run-dir", "r"],
                UsageError::Required("--environment"),
            ),
            (
                &["extract", "dlt", "--run-dir", "r", "--catalogs", "c"],
                UsageError::Unexpected("--catalogs".into()),
            ),
            (
                &["extract", "dlt", "--environment", ""],
                UsageError::MissingValue("--environment"),
            ),
            (
                &["extract", "dlt", "--run-dir", "a", "--run-dir", "b"],
                UsageError::Unexpected("--run-dir".into()),
            ),
            (
                &["extract", "dlt", "--run-dir", "r", "--read-at", "now"],
                UsageError::InvalidValue("--read-at", "now".into()),
            ),
        ];
        for (list, error) in cases {
            assert_eq!(parse(args(list)).as_ref(), Err(error), "{list:?}");
        }
    }

    #[test]
    fn extra_argument_is_rejected() {
        assert_eq!(
            parse(args(&["--version", "now"])),
            Err(UsageError::Unexpected("now".to_owned()))
        );
    }

    #[test]
    fn error_message_escapes_control_characters() {
        let message = UsageError::Unknown("\u{1b}[31mred".to_owned()).to_string();
        assert!(!message.contains('\u{1b}'), "{message}");
        assert!(message.contains("\\u{1b}"), "{message}");
    }

    #[test]
    fn help_lists_doctor_and_labels_the_rest_as_planned() {
        let text = help();
        assert!(text.contains("doctor [--project NAME]"));
        assert!(text.contains("Planned"));
        assert!(text.contains("provisional"));
    }
}
