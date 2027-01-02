//! End-to-end tests of `doctor` against real containers.
//!
//! They need a Docker daemon and pull the pinned RustFS, PostgreSQL and
//! Apache Polaris images, so they are ignored by default:
//! `cargo test --workspace -- --ignored`.
//! Each test uses its own Compose project label and random host ports, and
//! removes its containers and files when it ends.

use std::path::PathBuf;
use std::process::{Command, Output, Stdio};
use std::thread::sleep;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const RUSTFS_IMAGE: &str =
    "rustfs/rustfs:1.0.7@sha256:69bd3c4d8d79b74723bfd68c9fbd9085155d4d4b44a5a136d87502f3075cc68c";
const PG_IMAGE: &str =
    "postgres:18.7-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58";
const POLARIS_IMAGE: &str =
    "apache/polaris:1.9.1@sha256:f2a9a03f4e6ef40045c629bbd0d83d404f638e5900759438f5f4b6711a93d61c";

fn docker(args: &[&str]) -> Output {
    Command::new("docker")
        .args(args)
        .stdin(Stdio::null())
        .output()
        .expect("docker can be started")
}

fn text(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes).into_owned()
}

/// A throwaway Compose project label with its own secret files.
struct Project {
    name: String,
    dir: PathBuf,
    /// Throwaway credential material generated per test, so that no fixed
    /// credential is stored in the repository.
    token: String,
}

impl Project {
    fn new(test: &str) -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("clock after 1970")
            .subsec_nanos();
        let name = format!("mg-doctor-{}-{test}-{nanos:x}", std::process::id());
        let dir = std::env::temp_dir().join(&name);
        std::fs::create_dir_all(&dir).expect("temp dir");
        let token = format!("{:x}{nanos:08x}", std::process::id());
        Self { name, dir, token }
    }

    /// The throwaway values written to the secret files.
    fn secret_values(&self) -> [String; 3] {
        [
            format!("ak{}", self.token),
            format!("sk{}{}", self.token, self.token),
            format!("pw{}{}", self.token, self.token),
        ]
    }

    /// Writes a throwaway secret readable by the container user.
    fn secret(&self, file: &str, value: &str) -> String {
        let path = self.dir.join(file);
        std::fs::write(&path, value).expect("write secret");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o444))
                .expect("chmod secret");
        }
        path.to_string_lossy().into_owned()
    }

    /// Starts a container in this project and returns its id.
    fn run(&self, service: &str, args: &[&str]) -> String {
        let project = format!("com.docker.compose.project={}", self.name);
        let service = format!("com.docker.compose.service={service}");
        let mut all = vec!["run", "-d", "--label", &project, "--label", &service];
        all.extend_from_slice(args);
        let out = docker(&all);
        assert!(out.status.success(), "docker run: {}", text(&out.stderr));
        text(&out.stdout).trim().to_owned()
    }

    fn rustfs(&self, publish: &str, env: &[&str]) -> String {
        let mut args = vec![
            "-p",
            publish,
            "--health-cmd",
            "curl -fsS -o /dev/null http://127.0.0.1:9000/health/ready",
            "--health-interval",
            "2s",
            "--health-start-period",
            "60s",
            "--health-start-interval",
            "1s",
        ];
        for e in env {
            args.extend_from_slice(&["-e", e]);
        }
        let [ak_value, sk_value, _] = self.secret_values();
        let ak = self.secret("rustfs_access_key", &ak_value);
        let sk = self.secret("rustfs_secret_key", &sk_value);
        let ak_mount = format!("{ak}:/run/secrets/rustfs_access_key:ro");
        let sk_mount = format!("{sk}:/run/secrets/rustfs_secret_key:ro");
        args.extend_from_slice(&["-v", &ak_mount, "-v", &sk_mount, RUSTFS_IMAGE]);
        self.run("rustfs", &args)
    }

    fn postgres(&self, env: &[&str]) -> String {
        let [_, _, pw_value] = self.secret_values();
        let pw = self.secret("postgres_password", &pw_value);
        let mount = format!("{pw}:/run/secrets/postgres_password:ro");
        let mut args = vec![
            // Over TCP: while it initializes, the image runs a temporary
            // server that answers on the Unix socket only.
            "--health-cmd",
            "pg_isready -h 127.0.0.1 -U postgres -d postgres",
            "--health-interval",
            "2s",
            "--health-start-period",
            "60s",
            "--health-start-interval",
            "1s",
            "-v",
            &mount,
        ];
        for e in env {
            args.extend_from_slice(&["-e", e]);
        }
        args.push(PG_IMAGE);
        self.run("postgres", &args)
    }

    /// Waits until a container has stopped and returns its exit code.
    fn wait_exited(&self, id: &str) -> String {
        let out = docker(&["wait", id]);
        assert!(out.status.success(), "docker wait: {}", text(&out.stderr));
        text(&out.stdout).trim().to_owned()
    }

    fn wait_healthy(&self, id: &str) {
        let start = Instant::now();
        loop {
            let out = docker(&["inspect", "-f", "{{.State.Health.Status}}", id]);
            let status = text(&out.stdout).trim().to_owned();
            if status == "healthy" {
                return;
            }
            assert!(
                start.elapsed() < Duration::from_secs(90),
                "{id} not healthy after 90 s: {status}"
            );
            sleep(Duration::from_secs(1));
        }
    }

    /// Runs the doctor against this project: (exit code, stdout).
    fn doctor(&self) -> (i32, String) {
        let out = Command::new(env!("CARGO_BIN_EXE_morrow-glow"))
            .args(["doctor", "--project", &self.name])
            .output()
            .expect("the binary built by cargo can be started");
        (out.status.code().unwrap_or(-1), text(&out.stdout))
    }
}

impl Drop for Project {
    fn drop(&mut self) {
        let label = format!("label=com.docker.compose.project={}", self.name);
        let ids = text(&docker(&["ps", "-aq", "--filter", &label]).stdout);
        for id in ids.split_whitespace() {
            docker(&["rm", "-f", "-v", id]);
        }
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}

const SECURE_RUSTFS: &[&str] = &[
    "RUSTFS_ACCESS_KEY_FILE=/run/secrets/rustfs_access_key",
    "RUSTFS_SECRET_KEY_FILE=/run/secrets/rustfs_secret_key",
    "RUSTFS_CONSOLE_ENABLE=false",
    "RUSTFS_CHECK_UPDATE=false",
];
const SECURE_PG: &[&str] = &["POSTGRES_PASSWORD_FILE=/run/secrets/postgres_password"];

#[test]
#[ignore = "needs Docker; run with cargo test -- --ignored"]
fn secure_playground_passes() {
    let p = Project::new("secure");
    let fs = p.rustfs("127.0.0.1::9000", SECURE_RUSTFS);
    let pg = p.postgres(SECURE_PG);
    p.wait_healthy(&fs);
    p.wait_healthy(&pg);
    let (code, out) = p.doctor();
    assert_eq!(code, 0, "{out}");
    assert!(!out.contains("FAIL"), "{out}");
    for line in [
        "ok   ports [",
        "ok   default-credential [",
        "ok   telemetry [",
        "ok   console [",
        "ok   password-required [",
    ] {
        assert!(out.contains(line), "missing {line:?} in\n{out}");
    }
    for secret in p.secret_values() {
        assert!(!out.contains(&secret), "{out}");
    }
}

#[test]
#[ignore = "needs Docker; run with cargo test -- --ignored"]
fn port_published_on_all_interfaces_fails() {
    let p = Project::new("exposed");
    let fs = p.rustfs("0.0.0.0::9000", SECURE_RUSTFS);
    p.wait_healthy(&fs);
    let (code, out) = p.doctor();
    assert_eq!(code, 1, "{out}");
    assert!(
        out.contains("FAIL ports [") && out.contains("9000/tcp on all interfaces"),
        "{out}"
    );
}

#[test]
#[ignore = "needs Docker; run with cargo test -- --ignored"]
fn rustfs_image_defaults_fail() {
    let p = Project::new("defaults");
    // No credentials, console and update check left at the image defaults.
    let fs = p.rustfs("127.0.0.1::9000", &[]);
    p.wait_healthy(&fs);
    let (code, out) = p.doctor();
    assert_eq!(code, 1, "{out}");
    for line in [
        "FAIL credentials [",
        "FAIL default-credential [",
        "FAIL telemetry [",
        "FAIL console [",
    ] {
        assert!(out.contains(line), "missing {line:?} in\n{out}");
    }
}

#[test]
#[ignore = "needs Docker; run with cargo test -- --ignored"]
fn postgres_trust_authentication_fails() {
    let p = Project::new("trust");
    let pg = p.postgres(&["POSTGRES_HOST_AUTH_METHOD=trust"]);
    p.wait_healthy(&pg);
    let (code, out) = p.doctor();
    assert_eq!(code, 1, "{out}");
    assert!(out.contains("FAIL credentials ["), "{out}");
    assert!(
        out.contains("FAIL password-required [") && out.contains("without password"),
        "{out}"
    );
}

#[test]
#[ignore = "needs Docker; run with cargo test -- --ignored"]
fn project_without_containers_is_skipped() {
    let p = Project::new("empty");
    let (code, out) = p.doctor();
    assert_eq!(code, 0, "{out}");
    assert!(out.contains("skip containers:"), "{out}");
}

#[test]
#[ignore = "needs Docker; run with cargo test -- --ignored"]
fn polaris_image_defaults_fail() {
    let p = Project::new("polaris");
    // No network: at its defaults Polaris looks up metadata.google.internal.
    let pl = p.run(
        "polaris",
        &[
            "--network",
            "none",
            "--health-cmd",
            "curl -fsS -o /dev/null http://127.0.0.1:8182/q/health",
            "--health-interval",
            "2s",
            "--health-start-period",
            "120s",
            "--health-start-interval",
            "1s",
            POLARIS_IMAGE,
        ],
    );
    p.wait_healthy(&pl);
    let (code, out) = p.doctor();
    assert_eq!(code, 1, "{out}");
    for line in [
        "ok   health [",
        "ok   credentials [",
        "FAIL persistence [",
        "FAIL telemetry [",
        "warn storage-types [",
    ] {
        assert!(out.contains(line), "missing {line:?} in\n{out}");
    }
}

#[test]
#[ignore = "needs Docker; run with cargo test -- --ignored"]
fn one_shot_jobs_pass_only_with_exit_code_zero() {
    for (command, want_code, want_line) in
        [("true", 0, "ok   health ["), ("false", 1, "FAIL health [")]
    {
        let p = Project::new(command);
        let job = p.run(
            "job",
            &[
                "--network",
                "none",
                "--label",
                "morrow-glow.role=job",
                "--entrypoint",
                command,
                PG_IMAGE,
            ],
        );
        assert_eq!(p.wait_exited(&job), want_code.to_string());
        let (code, out) = p.doctor();
        assert_eq!(code, want_code, "{out}");
        assert!(out.contains(want_line), "missing {want_line:?} in\n{out}");
        // The PostgreSQL server checks do not apply to a job of that image.
        assert!(!out.contains("password-required"), "{out}");
    }
}
