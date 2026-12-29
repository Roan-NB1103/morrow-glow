//! A minimal HTTP/1.1 client for the Control Plane's calls to the services
//! on its internal networks (the orchestrator, the object store): one
//! request per connection, `Connection: close`, the answer read to the end.

use tokio::io::{AsyncReadExt, AsyncWriteExt};

/// Where an HTTP/1.1 header ends, and where a chunk-size line ends (RFC 9112).
const HEADER_END: &[u8] = b"\r\n\r\n";
const CRLF: &[u8] = b"\r\n";

/// The HTTP status codes the callers tell apart (RFC 9110 section 15).
pub const OK: u16 = 200;
pub const PARTIAL_CONTENT: u16 = 206;
pub const FORBIDDEN: u16 = 403;
pub const NOT_FOUND: u16 = 404;
pub const RANGE_NOT_SATISFIABLE: u16 = 416;

/// Why an exchange failed: no answer (`Unreachable`, with the I/O error),
/// an answer larger than the caller allows, or one that is not HTTP/1.1.
#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Unreachable(String),
    TooLarge,
    CutOff,
    Broken,
}

/// The status, the header lines in lower case and the body of an answer.
#[derive(Debug, PartialEq, Eq)]
pub struct Response {
    pub status: u16,
    head: String,
    pub body: Vec<u8>,
}

impl Response {
    /// The value of a header, given in lower case.
    pub fn header(&self, name: &str) -> Option<&str> {
        self.head.lines().find_map(|l| {
            l.strip_prefix(name)
                .and_then(|v| v.strip_prefix(':'))
                .map(str::trim)
        })
    }
}

/// Sends `request` (head and body) to `host:port` and reads the answer, at
/// most `max` bytes of it.
pub async fn exchange(
    host: &str,
    port: u16,
    request: &[u8],
    max: usize,
) -> Result<Response, Error> {
    let unreachable = |e: std::io::Error| Error::Unreachable(e.to_string());
    let mut stream = tokio::net::TcpStream::connect((host, port))
        .await
        .map_err(unreachable)?;
    stream.write_all(request).await.map_err(unreachable)?;
    let mut raw = Vec::new();
    let mut chunk = [0u8; 16 << 10]; // read buffer, 16 KiB
    loop {
        let n = stream.read(&mut chunk).await.map_err(unreachable)?;
        if n == 0 {
            break;
        }
        raw.extend_from_slice(&chunk[..n]);
        if raw.len() > max {
            return Err(Error::TooLarge);
        }
    }
    parse(&raw)
}

/// An HTTP/1.1 answer: Content-Length, chunked, or until the connection
/// closed.
pub fn parse(raw: &[u8]) -> Result<Response, Error> {
    let split = raw
        .windows(HEADER_END.len())
        .position(|w| w == HEADER_END)
        .ok_or(Error::CutOff)?;
    let head = String::from_utf8_lossy(&raw[..split]).to_ascii_lowercase();
    let body = &raw[split + HEADER_END.len()..];
    let status = head
        .split(' ')
        .nth(1)
        .and_then(|s| s.parse::<u16>().ok())
        .ok_or(Error::Broken)?;
    let mut response = Response {
        status,
        head,
        body: Vec::new(),
    };
    response.body = if response
        .header("transfer-encoding")
        .is_some_and(|v| v.contains("chunked"))
    {
        dechunk(body).ok_or(Error::Broken)?
    } else {
        match response
            .header("content-length")
            .and_then(|v| v.parse::<usize>().ok())
        {
            Some(n) if n <= body.len() => body[..n].to_vec(),
            Some(_) => return Err(Error::CutOff),
            None => body.to_vec(),
        }
    };
    Ok(response)
}

fn dechunk(mut body: &[u8]) -> Option<Vec<u8>> {
    let mut out = Vec::new();
    loop {
        let line_end = body.windows(CRLF.len()).position(|w| w == CRLF)?;
        let size_text = std::str::from_utf8(&body[..line_end]).ok()?;
        // A chunk size is hexadecimal (RFC 9112 section 7.1).
        let size = usize::from_str_radix(size_text.split(';').next()?.trim(), 16).ok()?; // hex
        body = &body[line_end + CRLF.len()..];
        if size == 0 {
            return Some(out);
        }
        out.extend_from_slice(body.get(..size)?);
        body = body.get(size + CRLF.len()..)?;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn responses_are_parsed() {
        let plain = parse(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}").unwrap();
        assert_eq!(
            (plain.status, plain.body.as_slice()),
            (200, b"{}".as_slice())
        );
        let chunked = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{\"\r\n3;x=1\r\na\":\r\n2\r\n1}\r\n0\r\n\r\n";
        assert_eq!(parse(chunked).unwrap().body, b"{\"a\":1}");
        let partial =
            parse(b"HTTP/1.1 206 Partial Content\r\nContent-Range: bytes 0-1/9\r\n\r\nab").unwrap();
        assert_eq!(
            (partial.status, partial.header("content-range")),
            (206, Some("bytes 0-1/9"))
        );
        assert_eq!(parse(b"HTTP/1.1 502 Bad\r\n\r\n").unwrap().status, 502);
        assert_eq!(
            parse(b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n{}"),
            Err(Error::CutOff)
        );
        assert_eq!(parse(b"HTTP/1.1 200 OK\r\n"), Err(Error::CutOff));
        assert_eq!(parse(b"garbage\r\n\r\n"), Err(Error::Broken));
    }
}
