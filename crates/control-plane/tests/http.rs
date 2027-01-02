//! The Control Plane over real HTTP on loopback.

use morrow_glow_control_plane::{
    Command, Config, OPENAPI, ROUTES, SECURITY_HEADERS, VERSION, parse, probe, serve,
};
use serde_json::Value;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::sync::OnceLock;

const TOKEN: &str = "test-token-0123456789-abcdefghijklmnopqrstuvwxyz";

/// A token file of this test process, mode 0600.
fn token_file() -> &'static str {
    static FILE: OnceLock<String> = OnceLock::new();
    FILE.get_or_init(|| {
        let dir = std::env::temp_dir().join(format!("mg-cp-http-{}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("dir");
        let file = dir.join("token");
        std::fs::write(&file, format!("{TOKEN}\n")).expect("token");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&file, std::fs::Permissions::from_mode(0o600)).expect("chmod");
        }
        file.to_string_lossy().into_owned()
    })
}

/// `parse` with the test token file appended.
fn cli<S: Into<String>>(args: impl IntoIterator<Item = S>) -> Result<Command, String> {
    let mut args: Vec<String> = args.into_iter().map(Into::into).collect();
    args.extend(["--token-file".to_owned(), token_file().to_owned()]);
    parse(args)
}

/// Starts a server on 127.0.0.1 with an ephemeral port; it runs until the test
/// process ends.
fn start(extra_args: &[&str]) -> SocketAddr {
    let mut args = vec!["--listen".to_owned(), "127.0.0.1:0".to_owned()];
    args.extend(extra_args.iter().map(|a| (*a).to_owned()));
    let Ok(Command::Serve(config)) = cli(args) else {
        panic!("config")
    };
    let listener = std::net::TcpListener::bind(config.listen).expect("bind");
    let addr = listener.local_addr().expect("addr");
    listener.set_nonblocking(true).expect("nonblocking");
    std::thread::spawn(move || {
        let runtime = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .expect("rt");
        runtime.block_on(async {
            let listener = tokio::net::TcpListener::from_std(listener).expect("listener");
            serve(listener, *config, std::future::pending())
                .await
                .expect("serve");
        });
    });
    addr
}

struct Reply {
    status: u16,
    headers: Vec<(String, String)>,
    body: String,
}

impl Reply {
    fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .iter()
            .find(|(n, _)| n.eq_ignore_ascii_case(name))
            .map(|(_, v)| v.as_str())
    }
    fn json(&self) -> Value {
        serde_json::from_str(&self.body).expect("JSON body")
    }
}

/// A request with the test token.
fn request(addr: SocketAddr, method: &str, path: &str, host: &str) -> Reply {
    request_as(addr, method, path, host, Some(&format!("Bearer {TOKEN}")))
}

fn request_as(addr: SocketAddr, method: &str, path: &str, host: &str, auth: Option<&str>) -> Reply {
    let mut stream = TcpStream::connect(addr).expect("connect");
    let auth = auth.map_or_else(String::new, |a| format!("Authorization: {a}\r\n"));
    write!(
        stream,
        "{method} {path} HTTP/1.1\r\nHost: {host}\r\n{auth}Connection: close\r\n\r\n"
    )
    .expect("write");
    let mut raw = String::new();
    stream.read_to_string(&mut raw).expect("read");
    let (head, body) = raw.split_once("\r\n\r\n").expect("head");
    let mut lines = head.lines();
    let status = lines
        .next()
        .and_then(|l| l.split(' ').nth(1))
        .and_then(|s| s.parse().ok())
        .expect("status");
    let headers = lines
        .filter_map(|l| l.split_once(": "))
        .map(|(n, v)| (n.to_owned(), v.to_owned()))
        .collect();
    Reply {
        status,
        headers,
        body: body.to_owned(),
    }
}

#[test]
fn health_answers_with_the_security_headers() {
    let addr = start(&[]);
    let reply = request(addr, "GET", "/api/v1/health", &addr.to_string());
    assert_eq!(reply.status, 200);
    assert_eq!(reply.json()["status"], "ok");
    assert_eq!(reply.json()["version"], VERSION);
    assert_eq!(reply.header("content-type"), Some("application/json"));
    for (name, value) in SECURITY_HEADERS {
        assert_eq!(reply.header(name.as_str()), Some(value), "{name}");
    }
    assert_eq!(reply.header("access-control-allow-origin"), None, "no CORS");
}

#[test]
fn errors_are_problem_details() {
    let addr = start(&[]);
    for (method, path, status, code) in [
        ("GET", "/api/v1/nothing", 404, "not_found"),
        ("GET", "/", 404, "not_found"),
        ("POST", "/api/v1/health", 405, "method_not_allowed"),
        ("DELETE", "/api/v1/health", 405, "method_not_allowed"),
    ] {
        let reply = request(addr, method, path, "localhost");
        assert_eq!(reply.status, status, "{method} {path}");
        assert_eq!(
            reply.header("content-type"),
            Some("application/problem+json")
        );
        let body = reply.json();
        assert_eq!(body["code"], code);
        assert_eq!(body["status"], status);
        assert_eq!(reply.header("cache-control"), Some("no-store"));
    }
}

#[test]
fn a_host_that_is_not_allowed_is_refused() {
    let addr = start(&["--allowed-host", "Example-8090.App.Github.Dev"]);
    let port = addr.port();
    for host in [
        format!("evil.example:{port}"),
        "localhost.evil.example".to_owned(),
        "127.0.0.2".to_owned(),
        String::new(),
    ] {
        let reply = request(addr, "GET", "/api/v1/health", &host);
        assert_eq!(reply.status, 403, "Host {host:?}");
        assert_eq!(reply.json()["code"], "host_not_allowed");
    }
    for host in [
        format!("localhost:{port}"),
        format!("[::1]:{port}"),
        "127.0.0.1".to_owned(),
        "example-8090.app.github.dev".to_owned(),
    ] {
        assert_eq!(
            request(addr, "GET", "/api/v1/health", &host).status,
            200,
            "Host {host:?}"
        );
    }
}

#[test]
fn only_loopback_addresses_are_accepted() {
    for ok in ["127.0.0.1:8090", "127.1.2.3:1", "[::1]:8090"] {
        assert!(cli(["--listen".to_owned(), ok.to_owned()]).is_ok(), "{ok}");
    }
    for bad in [
        "0.0.0.0:8090",
        "[::]:8090",
        "192.168.1.10:8090",
        "10.0.0.1:80",
        "localhost:8090",
        "8090",
    ] {
        let error = cli(["--listen".to_owned(), bad.to_owned()]).expect_err(bad);
        assert!(
            error.contains("loopback") || error.contains("not an address"),
            "{bad}: {error}"
        );
    }
    let Ok(Command::Serve(config)) = cli(Vec::<String>::new()) else {
        panic!("default")
    };
    let Config {
        listen,
        container,
        allowed_hosts,
        sources,
        token,
        dagster,
        editor,
    } = *config;
    assert!(dagster.is_none() && editor.is_none());
    assert!(token.is_some_and(|t| t.matches(TOKEN)));
    assert!(!container);
    assert_eq!(listen.to_string(), "127.0.0.1:8090");
    assert_eq!(allowed_hosts, ["localhost", "127.0.0.1", "[::1]"]);
    assert!(sources.dbt.is_none() && sources.dlt_runs.is_none());
    assert!(cli(["--dbt-runs", "/x"]).is_err(), "needs --dbt-catalogs");
    for flag in ["--dagster-url", "--model-editor-url"] {
        assert!(cli([flag, "http://service:8091"]).is_ok(), "{flag}");
        assert!(cli([flag, "https://service:8091"]).is_err(), "{flag}");
        assert!(cli([flag]).is_err(), "{flag}");
    }
    for bad in ["https://x.dev", "x.dev:443", "", "-x", "a b"] {
        assert!(
            cli(["--allowed-host".to_owned(), bad.to_owned()]).is_err(),
            "{bad:?}"
        );
    }
}

#[test]
fn openapi_describes_every_route_and_overview_answers() {
    let addr = start(&[]);
    let served = request(addr, "GET", "/api/v1/openapi.json", "localhost");
    assert_eq!(served.status, 200);
    let doc: Value = serde_json::from_str(OPENAPI).expect("openapi.json");
    assert_eq!(served.json(), doc);
    assert_eq!(doc["info"]["version"], VERSION);
    let paths = doc["paths"].as_object().expect("paths").keys(); // sorted, like ROUTES
    assert_eq!(paths.map(String::as_str).collect::<Vec<_>>(), ROUTES);
    let overview = request(addr, "GET", "/api/v1/overview", "localhost");
    assert_eq!(overview.status, 200);
    assert!(overview.json()["dbt"].is_null(), "no source configured");
}

#[test]
fn container_mode_binds_the_unspecified_address_only() {
    let args = |list: &[&str]| cli(list.iter().copied());
    for ok in ["0.0.0.0:8090", "[::]:8090", "127.0.0.1:8090"] {
        assert!(args(&["--container", "--listen", ok]).is_ok(), "{ok}");
        assert!(args(&["--listen", ok, "--container"]).is_ok(), "{ok}");
    }
    for bad in ["10.0.0.1:8090", "192.168.1.10:80", "localhost:8090"] {
        assert!(args(&["--container", "--listen", bad]).is_err(), "{bad}");
    }
    assert!(
        args(&["--listen", "0.0.0.0:8090"]).is_err(),
        "needs --container"
    );

    // serve() checks the bound socket again.
    let Ok(Command::Serve(mut config)) = args(&["--container", "--listen", "0.0.0.0:0"]) else {
        panic!("config")
    };
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .expect("rt");
    runtime.block_on(async {
        let listener = tokio::net::TcpListener::bind("0.0.0.0:0")
            .await
            .expect("bind");
        config.container = false;
        let refused = serve(listener, *config, std::future::ready(())).await;
        assert!(
            refused
                .expect_err("refused")
                .to_string()
                .contains("not a loopback")
        );
    });
}

#[test]
fn health_command_probes_a_running_server() {
    let addr = start(&[]);
    let Ok(Command::Health(target, path)) = parse(["health".to_owned(), addr.to_string()]) else {
        panic!("health")
    };
    assert_eq!(path, "/api/v1/health");
    assert_eq!(probe(target, &path), Ok(()));
    // Another path answers 404 here: the probe needs a 200.
    assert!(probe(target, "/up").is_err());
    let closed = std::net::TcpListener::bind("127.0.0.1:0").expect("bind");
    let gone = closed.local_addr().expect("addr");
    drop(closed);
    assert!(probe(gone, "/api/v1/health").is_err());
    assert!(parse(["health".to_owned(), "0.0.0.0:8090".to_owned()]).is_err());
    assert!(matches!(parse(["health".to_owned()]), Ok(Command::Health(a, _)) if a.port() == 8090));
    let with_path = |p: &str| parse(["health", "127.0.0.1:8000", "--path", p].map(str::to_owned));
    assert!(matches!(with_path("/up"), Ok(Command::Health(_, p)) if p == "/up"));
    for bad in ["up", "/", "//up", "/up?x", "/up HTTP/1.1\r\nX: y", "/a b"] {
        assert!(with_path(bad).is_err(), "{bad:?}");
    }
}

#[test]
fn every_route_but_health_needs_the_token() {
    let addr = start(&[]);
    let wrong = format!("Bearer {}x", &TOKEN[..TOKEN.len() - 1]);
    for path in ROUTES.iter().filter(|p| **p != "/api/v1/health") {
        for auth in [
            None,
            Some("Bearer"),
            Some(wrong.as_str()),
            Some(TOKEN),
            Some("Basic dGVzdDp0ZXN0"),
        ] {
            let reply = request_as(addr, "GET", path, "localhost", auth);
            assert_eq!(reply.status, 401, "{path} with {auth:?}");
            assert_eq!(reply.json()["code"], "unauthorized");
            assert_eq!(
                reply.header("www-authenticate"),
                Some("Bearer realm=\"morrow-glow\"")
            );
            assert!(!reply.body.contains(TOKEN));
        }
        let ok = request_as(
            addr,
            "GET",
            path,
            "localhost",
            Some(&format!("bearer {TOKEN}")),
        );
        assert_ne!(ok.status, 401, "{path}: the scheme is case-insensitive");
        // No orchestrator and no model editor are configured here: their
        // routes answer 503 (or 400, 404 and 405 for a path with no real names and
        // a path without GET).
        match *path {
            "/api/v1/metrics"
            | "/api/v1/metrics/charts"
            | "/api/v1/metrics/tables"
            | "/api/v1/metrics/values"
            | "/api/v1/pipelines"
            | "/api/v1/models"
            | "/api/v1/tables" => {
                assert_eq!(ok.status, 503, "{path}")
            }
            "/api/v1/query"
            | "/api/v1/metrics/charts/{id}"
            | "/api/v1/metrics/definitions/{name}"
            | "/api/v1/metrics/query"
            | "/api/v1/models/draft"
            | "/api/v1/models/{schema}/{name}"
            | "/api/v1/pipelines/{name}" => {
                assert_eq!(ok.status, 405, "{path}")
            }
            "/api/v1/dbt-docs" | "/api/v1/metrics/tables/{schema}/{name}" => {
                assert_eq!(ok.status, 400, "{path}")
            }
            path if path.starts_with("/api/v1/runs") => {}
            path => assert_eq!(ok.status, 200, "{path}"),
        }
    }
    let health = request_as(addr, "GET", "/api/v1/health", "localhost", None);
    assert_eq!(
        health.status, 200,
        "Compose and `health` probe without a token"
    );
    // The Host check comes first: a foreign host learns nothing about the token.
    let foreign = request_as(addr, "GET", "/api/v1/overview", "evil.example", None);
    assert_eq!(foreign.status, 403);
}

#[test]
fn the_token_file_is_required_and_checked() {
    let error = parse(Vec::new()).expect_err("no token file");
    assert!(error.contains("--token-file"), "{error}");
    let dir = std::env::temp_dir().join(format!("mg-cp-token-{}", std::process::id()));
    std::fs::create_dir_all(&dir).expect("dir");
    let write = |name: &str, text: &str, mode: u32| {
        let file = dir.join(name);
        std::fs::write(&file, text).expect("write");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&file, std::fs::Permissions::from_mode(mode)).expect("chmod");
        }
        #[cfg(not(unix))]
        let _ = mode;
        file.to_string_lossy().into_owned()
    };
    let with = |file: String| parse(["--token-file".to_owned(), file]);
    assert!(with(write("short", "abc\n", 0o600)).is_err(), "too short");
    assert!(
        with(write("space", &format!("{TOKEN} x\n"), 0o600)).is_err(),
        "bad character"
    );
    assert!(
        with(write("ok", &format!("{TOKEN}\n"), 0o640)).is_ok(),
        "group may read (container secret)"
    );
    #[cfg(unix)]
    {
        let error = with(write("open", &format!("{TOKEN}\n"), 0o644)).expect_err("world-readable");
        assert!(error.contains("other users"), "{error}");
        assert!(!error.contains(TOKEN));
    }
    let Ok(Command::Serve(config)) = with(write("crlf", &format!("{TOKEN}\r\n"), 0o400)) else {
        panic!("CRLF line")
    };
    assert_eq!(format!("{:?}", config.token), "Some(Token(<redacted>))");
    assert!(!format!("{config:?}").contains(TOKEN));
}
