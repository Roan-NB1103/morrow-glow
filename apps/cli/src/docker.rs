//! Calls to the `docker` command-line client.
//!
//! The doctor shells out to the client instead of linking a Docker API
//! crate: no new dependencies, and it sees the same daemon, context and
//! configuration as the user's own `docker` commands.

use std::process::{Command, Stdio};

/// Result of one `docker` invocation.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Output {
    /// The process exited with status 0.
    pub success: bool,
    pub stdout: String,
    pub stderr: String,
}

/// Runs `docker` with the given arguments. A trait so that tests can
/// replace the daemon with canned answers.
pub trait Runner {
    /// `Err` means `docker` could not be started at all.
    fn run(&self, args: &[&str]) -> Result<Output, String>;

    /// As [`Runner::run`], with these variables added to the environment
    /// (Compose reads them for its files' `${...}`). Test runners may ignore
    /// them.
    fn run_env(&self, args: &[&str], _env: &[(String, String)]) -> Result<Output, String> {
        self.run(args)
    }
}

/// The real `docker` client found on `PATH`.
pub struct DockerCli;

impl Runner for DockerCli {
    fn run(&self, args: &[&str]) -> Result<Output, String> {
        self.run_env(args, &[])
    }

    fn run_env(&self, args: &[&str], env: &[(String, String)]) -> Result<Output, String> {
        let out = Command::new("docker")
            .args(args)
            .envs(env.iter().map(|(k, v)| (k, v)))
            .stdin(Stdio::null())
            .output()
            .map_err(|e| format!("cannot run docker: {e}"))?;
        Ok(Output {
            success: out.status.success(),
            stdout: String::from_utf8_lossy(&out.stdout).into_owned(),
            stderr: String::from_utf8_lossy(&out.stderr).into_owned(),
        })
    }
}
