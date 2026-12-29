//! `morrow-glow-docker-gate`: the filter in front of the Docker API
//! (ADR-0021 decision 16). Settings come from the environment:
//!
//! - `MG_DOCKER_GATE_SOCKET`: the Unix socket to listen on (created, mode 0660);
//! - `MG_DOCKER_GATE_UPSTREAM`: the Docker socket;
//! - `MG_DOCKER_GATE_POLICIES`: a JSON file with a list of policies, one per
//!   environment (see `morrow_glow_docker_gate::Policy`).
//!
//! Exit 0 never (it serves until stopped), 1 on a runtime failure, 2 on bad
//! settings.

use morrow_glow_docker_gate::Policy;
use morrow_glow_docker_gate::proxy::Gate;
use std::os::unix::fs::PermissionsExt;
use std::path::PathBuf;
use std::process::ExitCode;
use std::sync::Arc;

/// Owner and group may connect (the launchers share the gate's group).
const SOCKET_MODE: u32 = 0o660;
/// Exit status for bad settings, as the other commands of the project.
const EXIT_USAGE: u8 = 2;

fn main() -> ExitCode {
    let settings = (|| -> Result<(PathBuf, PathBuf, Vec<Policy>), String> {
        let var = |name: &str| {
            std::env::var_os(name)
                .map(PathBuf::from)
                .ok_or(format!("{name} is not set"))
        };
        let (socket, upstream, file) = (
            var("MG_DOCKER_GATE_SOCKET")?,
            var("MG_DOCKER_GATE_UPSTREAM")?,
            var("MG_DOCKER_GATE_POLICIES")?,
        );
        let text =
            std::fs::read_to_string(&file).map_err(|e| format!("{}: {e}", file.display()))?;
        let policies: Vec<Policy> =
            serde_json::from_str(&text).map_err(|e| format!("{}: {e}", file.display()))?;
        if policies.is_empty() {
            return Err(format!("{}: no policy", file.display()));
        }
        Ok((socket, upstream, policies))
    })();
    let (socket, upstream, policies) = match settings {
        Ok(settings) => settings,
        Err(error) => {
            eprintln!("docker-gate: {error}");
            return ExitCode::from(EXIT_USAGE);
        }
    };
    let runtime = match tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
    {
        Ok(runtime) => runtime,
        Err(error) => {
            eprintln!("docker-gate: {error}");
            return ExitCode::FAILURE;
        }
    };
    let result = runtime.block_on(async {
        // A socket left by an earlier run would make bind fail.
        if std::fs::symlink_metadata(&socket).is_ok_and(|m| !m.is_dir()) {
            std::fs::remove_file(&socket)?;
        }
        let listener = tokio::net::UnixListener::bind(&socket)?;
        std::fs::set_permissions(&socket, std::fs::Permissions::from_mode(SOCKET_MODE))?;
        let environments: Vec<&str> = policies.iter().map(|p| p.environment.as_str()).collect();
        eprintln!("{}", serde_json::json!({"event": "listening", "socket": socket, "environments": environments}));
        Arc::new(Gate::new(policies.clone(), upstream)).serve(listener).await
    });
    if let Err(error) = result {
        eprintln!("docker-gate: {error}");
    }
    ExitCode::FAILURE
}
