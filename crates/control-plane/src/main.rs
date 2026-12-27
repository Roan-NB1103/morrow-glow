//! `morrow-glow-control-plane` (provisional name, D001).

use morrow_glow_control_plane::{Command, VERSION, help, in_container, parse, probe, serve};
use std::io::Write;
use std::process::ExitCode;

/// A command line this program does not accept (the POSIX utilities' and
/// Rust `clap`'s status for a usage error).
const EXIT_USAGE: u8 = 2;

fn main() -> ExitCode {
    let args = std::env::args_os()
        .skip(1)
        .map(|a| a.to_string_lossy().into_owned());
    let config = match parse(args) {
        Ok(Command::Serve(config)) if config.container && !in_container() => {
            eprintln!("error: --container is only for a process inside a container");
            return ExitCode::from(EXIT_USAGE);
        }
        Ok(Command::Serve(config)) => *config,
        Ok(Command::Health(addr, path)) => {
            return probe(addr, &path).map_or_else(
                |e| {
                    eprintln!("unhealthy: {e}");
                    ExitCode::FAILURE
                },
                |()| ExitCode::SUCCESS,
            );
        }
        Ok(Command::Help) => return print(&help()),
        Ok(Command::Version) => return print(&format!("morrow-glow-control-plane {VERSION}\n")),
        Err(message) => {
            eprintln!("error: {message}");
            return ExitCode::from(EXIT_USAGE);
        }
    };
    let result = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .and_then(|rt| {
            rt.block_on(async {
                let listener = tokio::net::TcpListener::bind(config.listen).await?;
                eprintln!(
                    "control-plane listening on http://{}",
                    listener.local_addr()?
                );
                serve(listener, config, shutdown_signal()).await
            })
        });
    if let Err(e) = result {
        eprintln!("error: {e}");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}

/// Writes to stdout without panicking when it is closed.
fn print(text: &str) -> ExitCode {
    match std::io::stdout().write_all(text.as_bytes()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(_) => ExitCode::FAILURE,
    }
}

/// Ctrl-C, or SIGTERM from `docker stop`.
async fn shutdown_signal() {
    #[cfg(unix)]
    let terminate = async {
        use tokio::signal::unix::{SignalKind, signal};
        match signal(SignalKind::terminate()) {
            Ok(mut term) => drop(term.recv().await),
            Err(_) => std::future::pending().await,
        }
    };
    #[cfg(not(unix))]
    let terminate = std::future::pending::<()>();
    tokio::select! {
        _ = tokio::signal::ctrl_c() => {},
        () = terminate => {},
    }
}
