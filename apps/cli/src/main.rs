//! Command-line entry point.
//!
//! The binary and crate names are provisional (decision D001 in
//! `AGENTS.md`). Implemented: `--help`, `--version` and a minimal `doctor`.
//! The other commands described in `GRAND_DESIGN.md` §3 (`init`, `up`, ...)
//! are planned and rejected as unknown.

mod docker;
mod doctor;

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
}

impl fmt::Display for UsageError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // `{:?}` quotes the argument and escapes control characters, so a
        // crafted argument cannot inject terminal escape sequences.
        match self {
            Self::Unknown(arg) => write!(f, "unknown command or option {arg:?}"),
            Self::Unexpected(arg) => write!(f, "unexpected argument {arg:?}"),
            Self::MissingValue(option) => write!(f, "{option} needs a value"),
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
        Some(other) => return Err(UsageError::Unknown(other.to_owned())),
    };
    match args.next() {
        None => Ok(action),
        Some(extra) => Err(UsageError::Unexpected(extra)),
    }
}

fn help() -> String {
    format!(
        "{NAME} {VERSION} (preview skeleton)\n\
         \n\
         Usage: {NAME} [--help | --version]\n\
         \x20      {NAME} doctor [--project NAME]\n\
         \n\
         Commands:\n\
         \x20 doctor   Check a running Playground: ports only on loopback, no default or\n\
         \x20          plain-text credentials, telemetry switches off, services healthy.\n\
         \x20          Project: --project, else COMPOSE_PROJECT_NAME, else {DEFAULT_PROJECT}.\n\
         \x20          Exit status 1 if any check fails.\n\
         \n\
         Planned (GRAND_DESIGN.md section 3): init, up, demo seed, demo verify, status, down.\n\
         The binary name is provisional (decision D001).\n"
    )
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
            parse(args(&["up"])),
            Err(UsageError::Unknown("up".to_owned()))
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
