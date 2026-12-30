//! The Control Plane's HTTP/1.1 client for the services on its internal
//! networks (the orchestrator, the object store): one request per
//! connection on hyper's own client, as the Docker API filter does
//! (`crates/docker-gate/src/proxy.rs`), the answer read whole up to a limit.

use bytes::Bytes;
use http_body_util::{BodyExt, Full, Limited};
use hyper::{HeaderMap, Request};
use hyper_util::rt::TokioIo;
use std::time::Duration;

/// The HTTP status codes the callers tell apart (RFC 9110 section 15).
pub const OK: u16 = 200;
pub const PARTIAL_CONTENT: u16 = 206;
pub const FORBIDDEN: u16 = 403;
pub const NOT_FOUND: u16 = 404;
pub const RANGE_NOT_SATISFIABLE: u16 = 416;

/// How long one exchange may take, connection included. A project choice:
/// the services behind this client are on the same host, answer in well
/// under a second when healthy, and a page that waits longer than this for
/// one of them is better shown as "unavailable".
pub const TIMEOUT: Duration = Duration::from_secs(15);

/// How long one exchange may take, connection included. A project choice:
/// the services behind this client are on the same host, answer in well
/// under a second when healthy, and a page that waits longer than this for
/// one of them is better shown as "unavailable".
pub const TIMEOUT: Duration = Duration::from_secs(15);

/// Why an exchange failed: no connection (`Unreachable`, with the I/O
/// error), no whole answer within [`TIMEOUT`], an answer larger than the
/// caller allows, or one that is not HTTP/1.1 or was cut off (`Broken`,
/// with hyper's error).
#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Unreachable(String),
    TimedOut,
    TooLarge,
    Broken(String),
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Error::Unreachable(e) => write!(f, "not reachable: {e}"),
            Error::TimedOut => write!(f, "no answer within {} s", TIMEOUT.as_secs()),
            Error::TooLarge => write!(f, "the answer is larger than allowed"),
            Error::Broken(e) => write!(f, "the answer was broken: {e}"),
        }
    }
}

/// The status, the headers and the body of an answer.
#[derive(Debug, PartialEq, Eq)]
pub struct Response {
    pub status: u16,
    pub headers: HeaderMap,
    pub body: Bytes,
}

/// Sends `request` to `host:port` and reads the answer, at most `max` bytes
/// of body, within [`TIMEOUT`]. The request carries its own `Host` header.
pub async fn exchange(
    host: &str,
    port: u16,
    request: Request<Full<Bytes>>,
    max: usize,
) -> Result<Response, Error> {
    within(TIMEOUT, host, port, request, max).await
}

async fn within(
    limit: Duration,
    host: &str,
    port: u16,
    request: Request<Full<Bytes>>,
    max: usize,
) -> Result<Response, Error> {
    tokio::time::timeout(limit, exchange_once(host, port, request, max))
        .await
        .map_err(|_| Error::TimedOut)?
}

async fn exchange_once(
    host: &str,
    port: u16,
    request: Request<Full<Bytes>>,
    max: usize,
) -> Result<Response, Error> {
    let stream = tokio::net::TcpStream::connect((host, port))
        .await
        .map_err(|e| Error::Unreachable(e.to_string()))?;
    let broken = |e: hyper::Error| Error::Broken(e.to_string());
    let (mut sender, connection) = hyper::client::conn::http1::handshake(TokioIo::new(stream))
        .await
        .map_err(broken)?;
    tokio::spawn(connection);
    let (parts, body) = sender
        .send_request(request)
        .await
        .map_err(broken)?
        .into_parts();
    let body = Limited::new(body, max)
        .collect()
        .await
        .map_err(|e| match e.downcast::<hyper::Error>() {
            Ok(e) => broken(*e),
            Err(_) => Error::TooLarge,
        })?
        .to_bytes();
    Ok(Response {
        status: parts.status.as_u16(),
        headers: parts.headers,
        body,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::net::TcpListener;

    /// Answers one connection with `answer`, as written, then closes it.
    async fn server(answer: &'static [u8]) -> u16 {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = listener.local_addr().unwrap().port();
        tokio::spawn(async move {
            let (mut stream, _) = listener.accept().await.unwrap();
            let mut head = [0u8; 1024]; // the test's request fits
            let _ = stream.read(&mut head).await;
            stream.write_all(answer).await.unwrap();
        });
        port
    }

    async fn get(port: u16, max: usize) -> Result<Response, Error> {
        let request = Request::get("/x")
            .header("host", "test")
            .body(Full::new(Bytes::new()))
            .unwrap();
        exchange("127.0.0.1", port, request, max).await
    }

    #[tokio::test]
    async fn answers_are_read_or_refused() {
        let port = server(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok").await;
        let answer = get(port, 2).await.unwrap();
        assert_eq!(
            (answer.status, answer.body),
            (200, Bytes::from_static(b"ok"))
        );
        assert_eq!(answer.headers["content-length"], "2");
        let port = server(
            b"HTTP/1.1 206 Partial Content\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n2\r\nde\r\n0\r\n\r\n",
        )
        .await;
        assert_eq!(
            get(port, 5).await.unwrap().body,
            Bytes::from_static(b"abcde")
        );
        let port = server(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n").await;
        assert_eq!(get(port, 1).await.unwrap().status, 502);
        let port = server(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nabc").await;
        assert_eq!(get(port, 2).await, Err(Error::TooLarge));
        let port = server(b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nabc").await;
        assert!(matches!(get(port, 10).await, Err(Error::Broken(_))));
        let port = server(b"not http\r\n\r\n").await;
        assert!(matches!(get(port, 10).await, Err(Error::Broken(_))));
        let closed = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = closed.local_addr().unwrap().port();
        drop(closed);
        assert!(matches!(get(port, 10).await, Err(Error::Unreachable(_))));
    }

    #[tokio::test]
    async fn a_silent_server_times_out() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = listener.local_addr().unwrap().port();
        tokio::spawn(async move {
            let (_stream, _) = listener.accept().await.unwrap();
            std::future::pending::<()>().await;
        });
        let request = Request::get("/x")
            .header("host", "test")
            .body(Full::new(Bytes::new()))
            .unwrap();
        let limit = Duration::from_millis(50); // short, so the test is quick
        let answer = within(limit, "127.0.0.1", port, request, 10).await;
        assert_eq!(answer, Err(Error::TimedOut));
    }
}
