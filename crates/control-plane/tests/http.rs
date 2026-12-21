//! The Control Plane over real HTTP on loopback.

use morrow_glow_control_plane::{Command, Config, VERSION, parse, serve};
use serde_json::Value;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};

/// A server on 127.0.0.1 with an ephemeral port, until the test process ends.
fn start() -> SocketAddr {
    let Ok(Command::Serve(config)) = parse(["--listen", "127.0.0.1:0"].map(str::to_owned)) else {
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
            serve(listener, config, std::future::pending())
                .await
                .expect("serve");
        });
    });
    addr
}

/// Status line, lower-cased head and JSON body of `GET path`.
fn get(addr: SocketAddr, path: &str) -> (String, String, Value) {
    let mut stream = TcpStream::connect(addr).expect("connect");
    write!(
        stream,
        "GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
    )
    .expect("write");
    let mut raw = String::new();
    stream.read_to_string(&mut raw).expect("read");
    let (head, body) = raw.split_once("\r\n\r\n").expect("head");
    let (status, head) = head.split_once("\r\n").expect("status line");
    (
        status.to_owned(),
        head.to_ascii_lowercase(),
        serde_json::from_str(body).expect("JSON"),
    )
}

#[test]
fn health_and_problem_details() {
    let addr = start();
    let (status, head, body) = get(addr, "/api/v1/health");
    assert_eq!(status, "HTTP/1.1 200 OK");
    assert!(
        head.contains("content-type: application/json\r\n"),
        "{head}"
    );
    assert!(
        !head.contains("access-control-allow-origin"),
        "no CORS: {head}"
    );
    assert_eq!(
        (body["status"].as_str(), body["version"].as_str()),
        (Some("ok"), Some(VERSION))
    );
    for path in ["/", "/api/v1/nothing", "/api/v2/health"] {
        let (status, head, body) = get(addr, path);
        assert_eq!(status, "HTTP/1.1 404 Not Found", "{path}");
        assert!(
            head.contains("content-type: application/problem+json\r\n"),
            "{path}: {head}"
        );
        assert_eq!(
            (body["code"].as_str(), body["status"].as_u64()),
            (Some("not_found"), Some(404))
        );
    }
}

#[test]
fn only_loopback_addresses_are_accepted() {
    let listen = |addr: &str| parse(["--listen", addr].map(str::to_owned));
    for ok in ["127.0.0.1:8090", "127.1.2.3:1", "[::1]:8090"] {
        assert!(listen(ok).is_ok(), "{ok}");
    }
    for bad in [
        "0.0.0.0:8090",
        "[::]:8090",
        "192.168.1.10:8090",
        "localhost:8090",
        "8090",
    ] {
        let error = listen(bad).expect_err(bad);
        assert!(
            error.contains("loopback") || error.contains("not an address"),
            "{bad}: {error}"
        );
    }
    let default = parse(Vec::new());
    assert!(
        matches!(default, Ok(Command::Serve(Config { listen })) if listen.to_string() == "127.0.0.1:8090")
    );
    assert!(parse(["--port".to_owned()]).is_err() && parse(["--listen".to_owned()]).is_err());
}
