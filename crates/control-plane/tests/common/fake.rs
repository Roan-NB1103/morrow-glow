//! The Control Plane against fake services: HTTP servers on loopback that
//! answer as the test says.

use morrow_glow_control_plane::{Config, DEFAULT_HOSTS, Token, editor, router, runs};
use serde_json::Value;
use std::net::SocketAddr;
use std::sync::Arc;
use std::time::Duration;
use tokio::io::{AsyncReadExt, AsyncWriteExt};

const TOKEN: &str = "test-token-0123456789-abcdefghijklmnopqrstuvwxyz";

/// A service whose `answer` gets `METHOD /path` and the JSON body (null
/// without one) and gives the status and body, sent after `delay`; its URL.
pub async fn serve(
    delay: Duration,
    answer: impl Fn(&str, &Value) -> (u16, Value) + Send + Sync + 'static,
) -> String {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://127.0.0.1:{}", listener.local_addr().unwrap().port());
    let answer = Arc::new(answer);
    tokio::spawn(async move {
        loop {
            let (mut stream, _) = listener.accept().await.unwrap();
            let answer = Arc::clone(&answer);
            tokio::spawn(async move {
                let mut raw = Vec::new();
                let mut buf = [0u8; 8192];
                let (request, body) = loop {
                    let n = stream.read(&mut buf).await.unwrap();
                    raw.extend_from_slice(&buf[..n]);
                    let text = String::from_utf8_lossy(&raw).to_string();
                    if let Some((head, body)) = text.split_once("\r\n\r\n") {
                        let len: usize = head
                            .lines()
                            .find_map(|l| {
                                l.to_ascii_lowercase()
                                    .strip_prefix("content-length:")
                                    .map(|v| v.trim().parse().unwrap())
                            })
                            .unwrap_or(0);
                        if body.len() >= len {
                            let request = head.split(" HTTP/1.1").next().unwrap().to_owned();
                            let body = if len == 0 {
                                Value::Null
                            } else {
                                serde_json::from_str(body).unwrap()
                            };
                            break (request, body);
                        }
                    }
                    if n == 0 {
                        return;
                    }
                };
                let (status, out) = answer(&request, &body);
                tokio::time::sleep(delay).await;
                // Chunked, as uvicorn sends large answers.
                let out = out.to_string();
                let (a, b) = out.split_at(out.len() / 2);
                let reply = format!(
                    "HTTP/1.1 {status} X\r\ncontent-type: application/json\r\ntransfer-encoding: chunked\r\n\r\n{:x}\r\n{a}\r\n{:x}\r\n{b}\r\n0\r\n\r\n",
                    a.len(),
                    b.len()
                );
                stream.write_all(reply.as_bytes()).await.unwrap();
            });
        }
    });
    url
}

/// The URL of a port with no listener.
pub fn closed_url() -> String {
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    format!("http://127.0.0.1:{}", listener.local_addr().unwrap().port())
}

pub fn config(dagster: Option<&str>, editor: Option<&str>) -> Config {
    Config {
        listen: "127.0.0.1:0".parse().unwrap(),
        container: false,
        allowed_hosts: DEFAULT_HOSTS.iter().map(|h| (*h).to_owned()).collect(),
        sources: super::no_sources(),
        token: Some(Token::parse(TOKEN).unwrap()),
        dagster: dagster.map(|u| runs::Dagster::parse(u).unwrap()),
        editor: editor.map(|u| editor::Editor::parse(u).unwrap()),
    }
}

/// A Control Plane on loopback.
pub async fn start(config: &Config) -> SocketAddr {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let app = router(config);
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    addr
}

/// One request to a Control Plane of its own; the status, the JSON body and
/// the Location header.
pub async fn call(
    config: &Config,
    method: &str,
    path: &str,
    body: Option<(&str, &str)>,
) -> (u16, Value, Option<String>) {
    call_at(start(config).await, method, path, body).await
}

pub async fn call_at(
    addr: SocketAddr,
    method: &str,
    path: &str,
    body: Option<(&str, &str)>,
) -> (u16, Value, Option<String>) {
    let mut stream = tokio::net::TcpStream::connect(addr).await.unwrap();
    let (content_type, text) = body.unwrap_or(("", ""));
    let content_type = if content_type.is_empty() {
        String::new()
    } else {
        format!("Content-Type: {content_type}\r\n")
    };
    let request = format!(
        "{method} {path} HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {TOKEN}\r\n{content_type}Content-Length: {}\r\nConnection: close\r\n\r\n{text}",
        text.len()
    );
    stream.write_all(request.as_bytes()).await.unwrap();
    let mut raw = String::new();
    stream.read_to_string(&mut raw).await.unwrap();
    let (head, body) = raw.split_once("\r\n\r\n").unwrap();
    let status = head.split(' ').nth(1).unwrap().parse().unwrap();
    let location = head.lines().find_map(|l| {
        l.to_ascii_lowercase()
            .strip_prefix("location: ")
            .map(str::to_owned)
    });
    (
        status,
        serde_json::from_str(body).unwrap_or(Value::Null),
        location,
    )
}
