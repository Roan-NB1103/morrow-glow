//! `doctor`: checks a running Playground against the local runtime rules of
//! `GRAND_DESIGN.md` §3.
//!
//! Minimal version (roadmap W2). For every container of one Compose project:
//! ports published only on loopback, no host network or privileged mode, and
//! health. For RustFS and PostgreSQL in addition: credentials read from files
//! and not passed as plain environment variables, the well-known RustFS
//! default credential rejected, a password required over TCP, and the
//! switches of `docs/security/telemetry-inventory.md`. Machine checks
//! (memory, disk, free ports, architecture) are planned.
//!
//! Values read from containers are never printed when they may be secret:
//! only variable names, port bindings and the settings checked here.

use std::fmt;
use std::net::IpAddr;

use crate::docker::{Output, Runner};

/// Versions the Playground was tested with (`deployments/compose/README.md`).
const TESTED_ENGINE: &str = "29.9.3";
const TESTED_COMPOSE: &str = "5.7.1";

/// The well-known credential RustFS falls back to when none is configured
/// (ADR-0002). Public knowledge, used only to check that it is rejected.
const RUSTFS_DEFAULT_CREDENTIAL: &str = "rustfsadmin:rustfsadmin";

/// One line per container: name, image, state, health, network mode,
/// privileged flag, addresses on its networks and the configured port bindings.
const INSPECT_FORMAT: &str = "{{.Name}}\t{{.Config.Image}}\t{{.State.Status}}\t\
    {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}\t\
    {{.HostConfig.NetworkMode}}\t{{.HostConfig.Privileged}}\t\
    {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}\t\
    {{range $p, $b := .HostConfig.PortBindings}}{{range $b}}{{$p}}={{.HostIp}}:{{.HostPort}} {{end}}{{end}}";
const ENV_FORMAT: &str = "{{range .Config.Env}}{{println .}}{{end}}";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Status {
    Ok,
    Warn,
    Fail,
    Skip,
}

impl Status {
    fn label(self) -> &'static str {
        match self {
            Self::Ok => "ok",
            Self::Warn => "warn",
            Self::Fail => "FAIL",
            Self::Skip => "skip",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Finding {
    pub status: Status,
    pub check: String,
    pub detail: String,
}

impl fmt::Display for Finding {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "{:<4} {}: {}",
            self.status.label(),
            self.check,
            self.detail
        )
    }
}

#[derive(Debug, Default)]
pub struct Report {
    pub findings: Vec<Finding>,
}

impl Report {
    fn add(&mut self, status: Status, check: impl Into<String>, detail: impl Into<String>) {
        self.findings.push(Finding {
            status,
            check: check.into(),
            detail: detail.into(),
        });
    }

    fn count(&self, status: Status) -> usize {
        self.findings.iter().filter(|f| f.status == status).count()
    }

    /// At least one check failed.
    pub fn failed(&self) -> bool {
        self.count(Status::Fail) > 0
    }

    pub fn summary(&self) -> String {
        format!(
            "{} ok, {} warnings, {} failed, {} skipped",
            self.count(Status::Ok),
            self.count(Status::Warn),
            self.count(Status::Fail),
            self.count(Status::Skip)
        )
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Binding {
    container_port: String,
    host_ip: String,
    host_port: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Container {
    id: String,
    name: String,
    image: String,
    state: String,
    health: String,
    network_mode: String,
    privileged: bool,
    /// Addresses on the container's networks (what other containers connect to).
    addresses: Vec<String>,
    bindings: Vec<Binding>,
    env: Vec<(String, String)>,
}

impl Container {
    fn env(&self, key: &str) -> Option<&str> {
        self.env
            .iter()
            .find(|(k, _)| k == key)
            .map(|(_, v)| v.as_str())
    }

    fn has_value(&self, key: &str) -> bool {
        self.env(key).is_some_and(|v| !v.is_empty())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Kind {
    RustFs,
    Postgres,
    Other,
}

/// Replaces control characters, so text from the daemon cannot drive the
/// terminal, and keeps lines short.
fn clean(text: &str) -> String {
    text.chars()
        .take(200)
        .map(|c| if c.is_control() { '?' } else { c })
        .collect()
}

fn first_line(text: &str) -> String {
    clean(text.lines().next().unwrap_or("").trim())
}

/// `9000/tcp=127.0.0.1:19000 5432/tcp=:5432 ` (IPv6 hosts contain colons;
/// the host port is after the last one).
fn parse_bindings(field: &str) -> Vec<Binding> {
    field
        .split_whitespace()
        .filter_map(|entry| {
            let (container_port, host) = entry.split_once('=')?;
            let (host_ip, host_port) = host.rsplit_once(':')?;
            Some(Binding {
                container_port: container_port.to_owned(),
                host_ip: host_ip.to_owned(),
                host_port: host_port.to_owned(),
            })
        })
        .collect()
}

fn parse_inspect(id: &str, line: &str) -> Result<Container, String> {
    let fields: Vec<&str> = line.trim_end_matches(['\r', '\n']).split('\t').collect();
    let [
        name,
        image,
        state,
        health,
        network_mode,
        privileged,
        addresses,
        bindings,
    ] = fields[..]
    else {
        return Err(format!(
            "unexpected docker inspect output for {}",
            clean(id)
        ));
    };
    Ok(Container {
        id: id.to_owned(),
        name: name.trim_start_matches('/').to_owned(),
        image: image.to_owned(),
        state: state.to_owned(),
        health: health.to_owned(),
        network_mode: network_mode.to_owned(),
        privileged: privileged == "true",
        addresses: addresses.split_whitespace().map(str::to_owned).collect(),
        bindings: parse_bindings(bindings),
        env: Vec::new(),
    })
}

fn parse_env(text: &str) -> Vec<(String, String)> {
    text.lines()
        .filter_map(|l| l.split_once('='))
        .map(|(k, v)| (k.to_owned(), v.to_owned()))
        .collect()
}

fn is_loopback(host_ip: &str) -> bool {
    host_ip
        .trim_matches(['[', ']'])
        .parse::<IpAddr>()
        .is_ok_and(|ip| ip.is_loopback())
}

/// Repository part of an image reference, without registry `docker.io`,
/// namespace `library`, tag or digest: `rustfs/rustfs`, `postgres`.
fn image_repo(image: &str) -> &str {
    let without_digest = image.split('@').next().unwrap_or(image);
    let without_tag = match without_digest.rfind(':') {
        Some(i) if !without_digest[i..].contains('/') => &without_digest[..i],
        _ => without_digest,
    };
    let without_registry = without_tag
        .strip_prefix("docker.io/")
        .unwrap_or(without_tag);
    without_registry
        .strip_prefix("library/")
        .unwrap_or(without_registry)
}

fn kind(image: &str) -> Kind {
    match image_repo(image) {
        "rustfs/rustfs" => Kind::RustFs,
        "postgres" => Kind::Postgres,
        _ => Kind::Other,
    }
}

/// Runs every check against the Compose project `project`.
pub fn run(docker: &dyn Runner, project: &str) -> Report {
    let mut report = Report::default();

    match docker.run(&["version", "--format", "{{.Server.Version}}"]) {
        Ok(Output {
            success: true,
            stdout,
            ..
        }) => report.add(
            Status::Ok,
            "docker",
            format!(
                "Docker Engine {} (Playground tested with {TESTED_ENGINE})",
                first_line(&stdout)
            ),
        ),
        Ok(out) => {
            report.add(
                Status::Fail,
                "docker",
                format!(
                    "cannot reach the Docker daemon: {}",
                    first_line(&out.stderr)
                ),
            );
            return report;
        }
        Err(e) => {
            report.add(Status::Fail, "docker", clean(&e));
            return report;
        }
    }

    match docker.run(&["compose", "version", "--short"]) {
        Ok(Output {
            success: true,
            stdout,
            ..
        }) => report.add(
            Status::Ok,
            "compose",
            format!(
                "Docker Compose {} (Playground tested with {TESTED_COMPOSE})",
                first_line(&stdout)
            ),
        ),
        _ => report.add(
            Status::Fail,
            "compose",
            "the Docker Compose plugin is not available",
        ),
    }

    let label = format!("label=com.docker.compose.project={project}");
    let ids = match docker.run(&["ps", "-a", "--filter", &label, "--format", "{{.ID}}"]) {
        Ok(Output {
            success: true,
            stdout,
            ..
        }) => stdout,
        Ok(out) => {
            report.add(
                Status::Fail,
                "containers",
                format!("cannot list containers: {}", first_line(&out.stderr)),
            );
            return report;
        }
        Err(e) => {
            report.add(Status::Fail, "containers", clean(&e));
            return report;
        }
    };
    let ids: Vec<&str> = ids.split_whitespace().collect();
    if ids.is_empty() {
        report.add(
            Status::Skip,
            "containers",
            format!(
                "project {:?} has no containers; runtime checks skipped \
                 (start it with deployments/compose/scripts/compose.sh up -d --wait)",
                clean(project)
            ),
        );
        return report;
    }

    for id in ids {
        match inspect(docker, id) {
            Ok(container) => check_container(docker, &container, &mut report),
            Err(e) => report.add(Status::Fail, "inspect", e),
        }
    }
    report
}

fn inspect(docker: &dyn Runner, id: &str) -> Result<Container, String> {
    let out = docker.run(&["inspect", "-f", INSPECT_FORMAT, id])?;
    if !out.success {
        return Err(format!(
            "cannot inspect {}: {}",
            clean(id),
            first_line(&out.stderr)
        ));
    }
    let mut container = parse_inspect(id, &out.stdout)?;
    let env = docker.run(&["inspect", "-f", ENV_FORMAT, id])?;
    if !env.success {
        return Err(format!(
            "cannot inspect {}: {}",
            clean(id),
            first_line(&env.stderr)
        ));
    }
    container.env = parse_env(&env.stdout);
    Ok(container)
}

fn check_container(docker: &dyn Runner, c: &Container, report: &mut Report) {
    let at = |check: &str| format!("{check} [{}]", clean(&c.name));

    let exposed: Vec<String> = c
        .bindings
        .iter()
        .filter(|b| !is_loopback(&b.host_ip))
        .map(|b| {
            let host = match b.host_ip.as_str() {
                "" | "0.0.0.0" | "::" => "all interfaces".to_owned(),
                ip => clean(ip),
            };
            format!(
                "{} on {host} port {}",
                clean(&b.container_port),
                clean(&b.host_port)
            )
        })
        .collect();
    if exposed.is_empty() {
        let detail = if c.bindings.is_empty() {
            "no published ports"
        } else {
            "published only on loopback"
        };
        report.add(Status::Ok, at("ports"), detail);
    } else {
        report.add(
            Status::Fail,
            at("ports"),
            format!(
                "published beyond loopback: {}; bind to 127.0.0.1",
                exposed.join(", ")
            ),
        );
    }

    if c.network_mode == "host" {
        report.add(
            Status::Fail,
            at("isolation"),
            "uses the host network, so every port it listens on is reachable from outside",
        );
    } else if c.privileged {
        report.add(Status::Fail, at("isolation"), "runs privileged");
    } else {
        report.add(
            Status::Ok,
            at("isolation"),
            "own network namespace, not privileged",
        );
    }

    match (c.state.as_str(), c.health.as_str()) {
        ("running", "healthy") => report.add(Status::Ok, at("health"), "running and healthy"),
        ("running", "none") => {
            report.add(Status::Warn, at("health"), "running without a health check")
        }
        (state, health) => report.add(
            Status::Fail,
            at("health"),
            format!("state {}, health {}", clean(state), clean(health)),
        ),
    }

    match kind(&c.image) {
        Kind::RustFs => check_rustfs(docker, c, report, &at),
        Kind::Postgres => check_postgres(docker, c, report, &at),
        Kind::Other => {}
    }
}

fn check_rustfs(
    docker: &dyn Runner,
    c: &Container,
    report: &mut Report,
    at: &dyn Fn(&str) -> String,
) {
    let plain: Vec<&str> = ["RUSTFS_ACCESS_KEY", "RUSTFS_SECRET_KEY"]
        .into_iter()
        .filter(|k| c.has_value(k))
        .collect();
    if !plain.is_empty() {
        report.add(
            Status::Fail,
            at("credentials"),
            format!(
                "{} passed as plain environment variables, visible in docker inspect; use *_FILE",
                plain.join(" and ")
            ),
        );
    } else if !c.has_value("RUSTFS_ACCESS_KEY_FILE") || !c.has_value("RUSTFS_SECRET_KEY_FILE") {
        report.add(
            Status::Fail,
            at("credentials"),
            "no credential files configured: RustFS falls back to its well-known default credential",
        );
    } else {
        report.add(Status::Ok, at("credentials"), "read from *_FILE");
    }

    if c.state == "running" {
        let probe = docker.run(&[
            "exec",
            &c.id,
            "curl",
            "-s",
            "-m",
            "5",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            "--aws-sigv4",
            "aws:amz:us-east-1:s3",
            "--user",
            RUSTFS_DEFAULT_CREDENTIAL,
            "http://127.0.0.1:9000/",
        ]);
        match probe.map(|o| o.stdout.trim().to_owned()).as_deref() {
            Ok("403") => report.add(
                Status::Ok,
                at("default-credential"),
                "well-known default credential rejected",
            ),
            Ok("200") => report.add(
                Status::Fail,
                at("default-credential"),
                "accepts the well-known default credential",
            ),
            Ok(code) => report.add(
                Status::Warn,
                at("default-credential"),
                format!("could not verify (HTTP status {:?})", clean(code)),
            ),
            Err(e) => report.add(
                Status::Warn,
                at("default-credential"),
                format!("could not verify: {}", clean(e)),
            ),
        }
    }

    if c.env("RUSTFS_CHECK_UPDATE") == Some("false") {
        report.add(Status::Ok, at("telemetry"), "update check off");
    } else {
        report.add(
            Status::Fail,
            at("telemetry"),
            "update check on: RustFS queries version.rustfs.com at start-up; set RUSTFS_CHECK_UPDATE=false",
        );
    }

    if c.env("RUSTFS_CONSOLE_ENABLE") == Some("false") {
        report.add(Status::Ok, at("console"), "admin console off");
    } else {
        report.add(
            Status::Fail,
            at("console"),
            "admin console on (the image default); set RUSTFS_CONSOLE_ENABLE=false (ADR-0002)",
        );
    }
}

fn check_postgres(
    docker: &dyn Runner,
    c: &Container,
    report: &mut Report,
    at: &dyn Fn(&str) -> String,
) {
    if c.env("POSTGRES_HOST_AUTH_METHOD") == Some("trust") {
        report.add(
            Status::Fail,
            at("credentials"),
            "POSTGRES_HOST_AUTH_METHOD=trust: connections need no password",
        );
    } else if c.has_value("POSTGRES_PASSWORD") {
        report.add(
            Status::Fail,
            at("credentials"),
            "POSTGRES_PASSWORD passed as a plain environment variable, visible in docker inspect; use POSTGRES_PASSWORD_FILE",
        );
    } else if c.has_value("POSTGRES_PASSWORD_FILE") {
        report.add(
            Status::Ok,
            at("credentials"),
            "password read from POSTGRES_PASSWORD_FILE",
        );
    } else {
        report.add(Status::Fail, at("credentials"), "no password configured");
    }

    // Probe the way another container connects: over TCP to the container's
    // network address. Loopback inside the container is not used: the
    // image's initdb trusts 127.0.0.1 unless --auth-host is set, and only
    // processes inside the container can connect from there.
    if c.state != "running" {
        return;
    }
    let Some(address) = c.addresses.first() else {
        report.add(
            Status::Ok,
            at("password-required"),
            "no network address: not reachable over TCP from other containers",
        );
        return;
    };
    let user = c
        .env("POSTGRES_USER")
        .filter(|u| !u.is_empty())
        .unwrap_or("postgres");
    let probe = docker.run(&[
        "exec", &c.id, "psql", "-w", "-h", address, "-U", user, "-d", "postgres", "-tAc",
        "select 1",
    ]);
    match probe {
        Ok(out) if out.success => report.add(
            Status::Fail,
            at("password-required"),
            format!(
                "accepts a TCP login without password on its network address {}",
                clean(address)
            ),
        ),
        Ok(out) if out.stderr.contains("password") => report.add(
            Status::Ok,
            at("password-required"),
            "TCP login without password rejected",
        ),
        Ok(out) => report.add(
            Status::Warn,
            at("password-required"),
            format!("could not verify: {}", first_line(&out.stderr)),
        ),
        Err(e) => report.add(
            Status::Warn,
            at("password-required"),
            format!("could not verify: {}", clean(&e)),
        ),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A fake daemon: answers each call with the closure's result.
    struct Fake<F: Fn(&[&str]) -> Result<Output, String>>(F);

    impl<F: Fn(&[&str]) -> Result<Output, String>> Runner for Fake<F> {
        fn run(&self, args: &[&str]) -> Result<Output, String> {
            (self.0)(args)
        }
    }

    fn ok(stdout: &str) -> Result<Output, String> {
        Ok(Output {
            success: true,
            stdout: stdout.to_owned(),
            stderr: String::new(),
        })
    }

    fn err(stderr: &str) -> Result<Output, String> {
        Ok(Output {
            success: false,
            stdout: String::new(),
            stderr: stderr.to_owned(),
        })
    }

    const RUSTFS_IMAGE: &str = "rustfs/rustfs:1.0.7@sha256:69bd3c4d8d79b74723bfd68c9fbd9085155d4d4b44a5a136d87502f3075cc68c";
    const PG_IMAGE: &str = "postgres:18.7-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58";
    const GOOD_RUSTFS_ENV: &str = "RUSTFS_ACCESS_KEY_FILE=/run/secrets/rustfs_access_key\n\
        RUSTFS_SECRET_KEY_FILE=/run/secrets/rustfs_secret_key\n\
        RUSTFS_CONSOLE_ENABLE=false\nRUSTFS_CHECK_UPDATE=false\nPATH=/usr/bin\n";
    const GOOD_PG_ENV: &str =
        "POSTGRES_USER=postgres\nPOSTGRES_PASSWORD_FILE=/run/secrets/postgres_password\n";

    /// A daemon with one RustFS (`fs1`) and one PostgreSQL (`pg1`) container.
    fn playground(
        fs_line: String,
        fs_env: &'static str,
        pg_env: &'static str,
        fs_probe: &'static str,
        pg_login: Result<Output, String>,
    ) -> impl Runner {
        Fake(move |args: &[&str]| match args {
            ["version", ..] => ok("29.9.3\n"),
            ["compose", "version", ..] => ok("5.7.1\n"),
            ["ps", ..] => ok("fs1\npg1\n"),
            ["inspect", "-f", f, "fs1"] if *f == INSPECT_FORMAT => ok(&fs_line),
            ["inspect", "-f", f, "pg1"] if *f == INSPECT_FORMAT => ok(&format!(
                "/mg-postgres-1\t{PG_IMAGE}\trunning\thealthy\tmg_internal\tfalse\t172.21.0.2 \t\n"
            )),
            ["inspect", "-f", _, "fs1"] => ok(fs_env),
            ["inspect", "-f", _, "pg1"] => ok(pg_env),
            ["exec", "fs1", "curl", ..] => ok(fs_probe),
            ["exec", "pg1", "psql", "-w", "-h", "172.21.0.2", ..] => pg_login.clone(),
            other => Err(format!("unexpected call {other:?}")),
        })
    }

    /// `docker inspect` line for the RustFS container with the given state,
    /// health and port bindings.
    fn fs_line(state: &str, health: &str, bindings: &str) -> String {
        format!(
            "/mg-rustfs-1\t{RUSTFS_IMAGE}\t{state}\t{health}\tmg_published\tfalse\t172.20.0.3 \t{bindings}\n"
        )
    }

    fn good_fs_line() -> String {
        fs_line("running", "healthy", "9000/tcp=127.0.0.1:9000 ")
    }

    fn pg_rejects() -> Result<Output, String> {
        err(
            "psql: error: connection to server at \"127.0.0.1\", port 5432 failed: fe_sendauth: no password supplied\n",
        )
    }

    fn statuses(report: &Report, check: &str) -> Vec<Status> {
        report
            .findings
            .iter()
            .filter(|f| f.check.starts_with(check))
            .map(|f| f.status)
            .collect()
    }

    #[test]
    fn healthy_playground_passes() {
        let docker = playground(
            good_fs_line(),
            GOOD_RUSTFS_ENV,
            GOOD_PG_ENV,
            "403",
            pg_rejects(),
        );
        let report = run(&docker, "mg");
        assert!(!report.failed(), "{:#?}", report.findings);
        assert_eq!(report.count(Status::Warn), 0, "{:#?}", report.findings);
        for check in [
            "ports [mg-rustfs-1]",
            "ports [mg-postgres-1]",
            "default-credential",
            "telemetry",
            "console",
            "password-required",
        ] {
            assert_eq!(statuses(&report, check)[0], Status::Ok, "{check}");
        }
    }

    #[test]
    fn port_on_all_interfaces_fails() {
        let line = fs_line(
            "running",
            "healthy",
            "9000/tcp=:9000 9001/tcp=0.0.0.0:9001 ",
        );
        let docker = playground(line, GOOD_RUSTFS_ENV, GOOD_PG_ENV, "403", pg_rejects());
        let report = run(&docker, "mg");
        assert!(report.failed());
        let ports = report
            .findings
            .iter()
            .find(|f| f.check == "ports [mg-rustfs-1]")
            .unwrap();
        assert_eq!(ports.status, Status::Fail);
        assert!(
            ports.detail.contains("9000/tcp on all interfaces"),
            "{}",
            ports.detail
        );
        assert!(
            ports.detail.contains("9001/tcp on all interfaces"),
            "{}",
            ports.detail
        );
    }

    #[test]
    fn port_on_a_specific_non_loopback_address_fails() {
        let line = fs_line("running", "healthy", "9000/tcp=192.168.1.20:9000 ");
        let docker = playground(line, GOOD_RUSTFS_ENV, GOOD_PG_ENV, "403", pg_rejects());
        let report = run(&docker, "mg");
        assert_eq!(statuses(&report, "ports [mg-rustfs-1]"), [Status::Fail]);
    }

    #[test]
    fn default_credential_and_missing_files_fail() {
        let env = "RUSTFS_CONSOLE_ENABLE=false\nRUSTFS_CHECK_UPDATE=false\n";
        let docker = playground(good_fs_line(), env, GOOD_PG_ENV, "200", pg_rejects());
        let report = run(&docker, "mg");
        assert_eq!(
            statuses(&report, "credentials [mg-rustfs-1]"),
            [Status::Fail]
        );
        assert_eq!(statuses(&report, "default-credential"), [Status::Fail]);
    }

    #[test]
    fn plain_environment_credentials_fail_without_printing_them() {
        let env = "RUSTFS_ACCESS_KEY=visible-key\nRUSTFS_SECRET_KEY=visible-secret-value\n\
            RUSTFS_CONSOLE_ENABLE=false\nRUSTFS_CHECK_UPDATE=false\n";
        let pg_env = "POSTGRES_PASSWORD=visible-password\n";
        let docker = playground(good_fs_line(), env, pg_env, "403", pg_rejects());
        let report = run(&docker, "mg");
        assert_eq!(
            statuses(&report, "credentials [mg-rustfs-1]"),
            [Status::Fail]
        );
        assert_eq!(
            statuses(&report, "credentials [mg-postgres-1]"),
            [Status::Fail]
        );
        let text: String = report.findings.iter().map(|f| format!("{f}\n")).collect();
        for secret in ["visible-key", "visible-secret-value", "visible-password"] {
            assert!(!text.contains(secret), "{text}");
        }
    }

    #[test]
    fn telemetry_and_console_defaults_fail() {
        let env = "RUSTFS_ACCESS_KEY_FILE=/a\nRUSTFS_SECRET_KEY_FILE=/b\n";
        let docker = playground(good_fs_line(), env, GOOD_PG_ENV, "403", pg_rejects());
        let report = run(&docker, "mg");
        assert_eq!(statuses(&report, "telemetry"), [Status::Fail]);
        assert_eq!(statuses(&report, "console"), [Status::Fail]);
    }

    #[test]
    fn postgres_trust_and_passwordless_login_fail() {
        let pg_env = "POSTGRES_HOST_AUTH_METHOD=trust\n";
        let docker = playground(good_fs_line(), GOOD_RUSTFS_ENV, pg_env, "403", ok("1\n"));
        let report = run(&docker, "mg");
        assert_eq!(
            statuses(&report, "credentials [mg-postgres-1]"),
            [Status::Fail]
        );
        assert_eq!(statuses(&report, "password-required"), [Status::Fail]);
    }

    #[test]
    fn unverifiable_probes_warn() {
        let docker = playground(
            good_fs_line(),
            GOOD_RUSTFS_ENV,
            GOOD_PG_ENV,
            "000",
            err("psql: error: connection refused\n"),
        );
        let report = run(&docker, "mg");
        assert_eq!(statuses(&report, "default-credential"), [Status::Warn]);
        assert_eq!(statuses(&report, "password-required"), [Status::Warn]);
        assert!(!report.failed());
    }

    #[test]
    fn unhealthy_or_stopped_containers_fail() {
        let line = fs_line("exited", "unhealthy", "");
        let docker = playground(line, GOOD_RUSTFS_ENV, GOOD_PG_ENV, "403", pg_rejects());
        let report = run(&docker, "mg");
        assert_eq!(statuses(&report, "health [mg-rustfs-1]"), [Status::Fail]);
        // No probe is attempted on a stopped container.
        assert!(statuses(&report, "default-credential").is_empty());
    }

    #[test]
    fn host_network_and_privileged_fail() {
        for (mode, privileged) in [("host", "false"), ("mg_internal", "true")] {
            let line = format!("/x-1\talpine:3\trunning\tnone\t{mode}\t{privileged}\t\t\n");
            let docker = Fake(move |args: &[&str]| match args {
                ["version", ..] | ["compose", ..] => ok("1\n"),
                ["ps", ..] => ok("x1\n"),
                ["inspect", "-f", f, "x1"] if *f == INSPECT_FORMAT => ok(&line),
                ["inspect", ..] => ok(""),
                other => Err(format!("unexpected call {other:?}")),
            });
            let report = run(&docker, "mg");
            assert_eq!(
                statuses(&report, "isolation"),
                [Status::Fail],
                "{mode} {privileged}"
            );
            assert_eq!(statuses(&report, "health"), [Status::Warn]);
        }
    }

    #[test]
    fn postgres_without_network_address_is_not_probed() {
        let docker = Fake(|args: &[&str]| match args {
            ["version", ..] | ["compose", ..] => ok("1\n"),
            ["ps", ..] => ok("pg1\n"),
            ["inspect", "-f", f, "pg1"] if *f == INSPECT_FORMAT => ok(&format!(
                "/pg\t{PG_IMAGE}\trunning\thealthy\tnone\tfalse\t\t\n"
            )),
            ["inspect", ..] => ok(GOOD_PG_ENV),
            other => Err(format!("unexpected call {other:?}")),
        });
        let report = run(&docker, "mg");
        assert_eq!(statuses(&report, "password-required"), [Status::Ok]);
        assert!(!report.failed(), "{:#?}", report.findings);
    }

    #[test]
    fn no_containers_is_skipped_not_failed() {
        let docker = Fake(|args: &[&str]| match args {
            ["version", ..] | ["compose", ..] => ok("1\n"),
            ["ps", ..] => ok(""),
            other => Err(format!("unexpected call {other:?}")),
        });
        let report = run(&docker, "mg");
        assert!(!report.failed());
        assert_eq!(statuses(&report, "containers"), [Status::Skip]);
    }

    #[test]
    fn unreachable_daemon_fails_and_stops() {
        let docker = Fake(|args: &[&str]| match args {
            ["version", ..] => err("Cannot connect to the Docker daemon\n"),
            other => Err(format!("unexpected call {other:?}")),
        });
        let report = run(&docker, "mg");
        assert!(report.failed());
        assert_eq!(report.findings.len(), 1);
    }

    #[test]
    fn daemon_text_cannot_inject_control_characters() {
        let line =
            format!("/evil\u{1b}]0;x\u{7}\t{RUSTFS_IMAGE}\trunning\thealthy\tn\tfalse\t\t\n");
        let docker = playground(line, GOOD_RUSTFS_ENV, GOOD_PG_ENV, "403", pg_rejects());
        let text: String = run(&docker, "mg")
            .findings
            .iter()
            .map(|f| format!("{f}\n"))
            .collect();
        assert!(
            !text.contains('\u{1b}') && !text.contains('\u{7}'),
            "{text:?}"
        );
    }

    #[test]
    fn bindings_parse_ipv4_ipv6_and_empty_hosts() {
        let b = parse_bindings(
            "9000/tcp=127.0.0.1:19000 9000/tcp=::1:19000 5432/tcp=:5432 80/tcp=:::8080 ",
        );
        let hosts: Vec<(&str, &str)> = b
            .iter()
            .map(|b| (b.host_ip.as_str(), b.host_port.as_str()))
            .collect();
        assert_eq!(
            hosts,
            [
                ("127.0.0.1", "19000"),
                ("::1", "19000"),
                ("", "5432"),
                ("::", "8080")
            ]
        );
        assert!(
            is_loopback("127.0.0.1")
                && is_loopback("127.0.0.2")
                && is_loopback("::1")
                && is_loopback("[::1]")
        );
        for ip in ["", "0.0.0.0", "::", "192.168.1.20", "localhost"] {
            assert!(!is_loopback(ip), "{ip}");
        }
    }

    #[test]
    fn image_references_are_recognised() {
        for (image, want) in [
            (RUSTFS_IMAGE, Kind::RustFs),
            ("docker.io/rustfs/rustfs:latest", Kind::RustFs),
            (PG_IMAGE, Kind::Postgres),
            ("docker.io/library/postgres:18", Kind::Postgres),
            ("localhost:5000/postgres", Kind::Other),
            ("example/postgres-exporter:1", Kind::Other),
        ] {
            assert_eq!(kind(image), want, "{image}");
        }
        assert_eq!(
            image_repo("localhost:5000/team/app:1@sha256:00"),
            "localhost:5000/team/app"
        );
    }
}
