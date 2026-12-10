//! Command-line entry point.
//!
//! Skeleton only. The binary and crate names are provisional (decision D001
//! in `AGENTS.md`), and the commands described in `GRAND_DESIGN.md` §3
//! (`init`, `doctor`, `up`, ...) are planned, not implemented. Today the
//! binary answers `--help` and `--version` and rejects everything else.

use std::fmt;
use std::io::{self, Write};
use std::process::ExitCode;

const NAME: &str = env!("CARGO_BIN_NAME");
const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Exit code for command-line usage errors, as used by common argument
/// parsers and shell built-ins.
const EXIT_USAGE: u8 = 2;

/// What the command line asked for.
#[derive(Debug, PartialEq, Eq)]
enum Action {
    Help,
    Version,
}

/// A command line that cannot be acted on.
#[derive(Debug, PartialEq, Eq)]
enum UsageError {
    /// The first argument is not a known command or option.
    Unknown(String),
    /// An argument follows an option that takes none.
    Unexpected(String),
}

impl fmt::Display for UsageError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // `{:?}` quotes the argument and escapes control characters, so a
        // crafted argument cannot inject terminal escape sequences.
        match self {
            Self::Unknown(arg) => write!(
                f,
                "unknown command or option {arg:?} (no commands are implemented yet)"
            ),
            Self::Unexpected(arg) => write!(f, "unexpected argument {arg:?}"),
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
         \n\
         No commands are implemented yet. Planned (GRAND_DESIGN.md section 3):\n\
         init, doctor, up, demo seed, demo verify, status, down.\n\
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
            parse(args(&["doctor"])),
            Err(UsageError::Unknown("doctor".to_owned()))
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
    fn help_labels_commands_as_planned() {
        let text = help();
        assert!(text.contains("No commands are implemented yet"));
        assert!(text.contains("provisional"));
    }
}
