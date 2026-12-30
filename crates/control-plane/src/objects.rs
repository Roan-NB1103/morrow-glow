//! Reads from the object store (RustFS, S3 API): the run logs and the dbt
//! and dlt artifacts that each environment keeps in its own bucket
//! (ADR-0021 decision 16, E2b part 2; docs/requirements/environments.md
//! RUN-06, RUN-07).
//!
//! GET with a byte range only, path-style addressing (`/bucket/key`),
//! signed by `sigv4`.

use crate::http1;
pub use crate::sigv4::Credentials;
use crate::sigv4::{self, EMPTY_SHA256};
use bytes::Bytes;
use http_body_util::Full;
use morrow_glow_connector_sdk::Timestamp;

/// The service name in an S3 request's signature scope.
const SERVICE: &str = "s3";
/// The room left beyond the bytes asked for, so that an error answer (an S3
/// XML document of a few hundred bytes) is read whole even when few bytes
/// are asked for.
const ERROR_ALLOWANCE: usize = 64 << 10;
/// The longest object key S3 accepts, in bytes (S3 user guide, "Naming
/// Amazon S3 objects").
const MAX_KEY_BYTES: usize = 1024;

/// What a read found: the bytes, or no object at that key.
#[derive(Debug, PartialEq, Eq)]
pub enum Object {
    Found(Vec<u8>),
    Missing,
}

/// Why a read failed: no answer, the store refused the key (HTTP 403, with
/// the S3 error code: `AccessDenied`, `SignatureDoesNotMatch`,
/// `InvalidAccessKeyId`, ...; interfaces.md IF-S3-4), or any other answer.
#[derive(Debug, PartialEq, Eq)]
pub enum Failure {
    Unavailable(String),
    Refused(String),
    Error(String),
}

/// The object store's S3 endpoint, `http://HOST:PORT`, its region and the
/// key that reads it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ObjectStore {
    host: String,
    port: u16,
    region: String,
    credentials: Credentials,
}

impl ObjectStore {
    pub fn new(url: &str, region: &str, credentials: Credentials) -> Result<Self, String> {
        let shape = || format!("{url:?}: the object store URL is http://HOST:PORT");
        let rest = url.strip_prefix("http://").ok_or_else(shape)?;
        let (host, port) = rest
            .trim_end_matches('/')
            .rsplit_once(':')
            .ok_or_else(shape)?;
        let port: u16 = port.parse().map_err(|_| shape())?;
        let host_ok = !host.is_empty()
            && host
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'.' || b == b'-');
        let region_ok = !region.is_empty()
            && region
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-');
        if !host_ok || port == 0 {
            return Err(shape());
        }
        if !region_ok {
            return Err(format!(
                "{region:?}: a region is lower-case letters, digits and '-'"
            ));
        }
        Ok(Self {
            host: host.to_owned(),
            port,
            region: region.to_owned(),
            credentials,
        })
    }

    /// At most `max` bytes of `bucket/key`, from byte `offset` on. A read
    /// at or past the end of the object, or of an empty object, finds no
    /// bytes (interfaces.md IF-S3-3).
    pub async fn get(
        &self,
        bucket: &str,
        key: &str,
        offset: u64,
        max: usize,
    ) -> Result<Object, Failure> {
        if !valid_bucket(bucket) || !valid_key(key) || max == 0 {
            return Err(Failure::Error(format!(
                "not an object to read: {bucket}/{key}"
            )));
        }
        let host = format!("{}:{}", self.host, self.port);
        let path = format!("/{bucket}/{}", sigv4::uri_encode(key, false));
        let last = offset.saturating_add(u64::try_from(max).unwrap_or(u64::MAX) - 1);
        let range = format!("bytes={offset}-{last}");
        let amz_date = sigv4::amz_date(Timestamp::now());
        let headers = [
            ("host", host.as_str()),
            ("range", range.as_str()),
            ("x-amz-content-sha256", EMPTY_SHA256),
            ("x-amz-date", amz_date.as_str()),
        ];
        let authorization = sigv4::authorization(
            &self.credentials,
            &self.region,
            SERVICE,
            &sigv4::Request {
                method: "GET",
                path: &path,
                query: "",
                headers: &headers,
                payload_sha256: EMPTY_SHA256,
                amz_date: &amz_date,
            },
        );
        let request = hyper::Request::get(path.as_str())
            .header("host", host.as_str())
            .header("range", range.as_str())
            .header("x-amz-content-sha256", EMPTY_SHA256)
            .header("x-amz-date", amz_date.as_str())
            .header("authorization", authorization)
            .body(Full::new(Bytes::new()))
            .map_err(|e| Failure::Error(format!("not a request to the object store: {e}")))?;
        let answer = http1::exchange(
            &self.host,
            self.port,
            request,
            max.saturating_add(ERROR_ALLOWANCE),
        )
        .await
        .map_err(|e| match e {
            http1::Error::TooLarge => Failure::Error(format!("the object store: {e}")),
            e => Failure::Unavailable(format!("the object store: {e}")),
        })?;
        accept(&answer, offset, max)
    }
}

/// What an answer to a ranged GET of `max` bytes from `offset` means
/// (interfaces.md IF-S3-3, IF-S3-4).
fn accept(answer: &http1::Response, offset: u64, max: usize) -> Result<Object, Failure> {
    let code = || error_code(&answer.body).unwrap_or_default();
    match answer.status {
        http1::PARTIAL_CONTENT => {
            let range = answer
                .headers
                .get("content-range")
                .and_then(|v| v.to_str().ok())
                .unwrap_or_default();
            if range_start(range) != Some(offset) || answer.body.len() > max {
                return Err(Failure::Error(format!(
                    "the object store sent the range {range:?}, not {max} bytes from {offset}"
                )));
            }
            Ok(Object::Found(answer.body.to_vec()))
        }
        // A store that ignored the range sent the whole object.
        http1::OK if offset == 0 && answer.body.len() <= max => {
            Ok(Object::Found(answer.body.to_vec()))
        }
        http1::OK => Err(Failure::Error(format!(
            "the object store ignored the range ({} bytes from {offset} asked for)",
            max
        ))),
        http1::RANGE_NOT_SATISFIABLE if code() == "InvalidRange" => Ok(Object::Found(Vec::new())),
        http1::NOT_FOUND if code() == "NoSuchKey" => Ok(Object::Missing),
        http1::FORBIDDEN => Err(Failure::Refused(code())),
        status => Err(Failure::Error(format!(
            "the object store answered HTTP {status} {}",
            code()
        ))),
    }
}

/// The first byte of a `Content-Range: bytes FIRST-LAST/SIZE` value.
fn range_start(value: &str) -> Option<u64> {
    value
        .strip_prefix("bytes ")?
        .split_once('-')?
        .0
        .parse()
        .ok()
}

/// A bucket name as S3 allows it: 3 to 63 lower-case letters, digits, '.'
/// and '-', starting and ending with a letter or digit.
fn valid_bucket(name: &str) -> bool {
    let b = name.as_bytes();
    (3..=63).contains(&b.len()) // S3 bucket naming rules
        && b.iter().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || *c == b'.' || *c == b'-')
        && b[0].is_ascii_alphanumeric()
        && b[b.len() - 1].is_ascii_alphanumeric()
}

/// A key without control characters, empty segments or `.`/`..` segments.
fn valid_key(key: &str) -> bool {
    (1..=MAX_KEY_BYTES).contains(&key.len())
        && !key.chars().any(char::is_control)
        && key
            .split('/')
            .all(|s| !s.is_empty() && s != "." && s != "..")
}

/// The `<Code>` of an S3 error answer.
fn error_code(body: &[u8]) -> Option<String> {
    let text = std::str::from_utf8(body).ok()?;
    let start = text.find("<Code>")? + "<Code>".len();
    let end = start + text[start..].find("</Code>")?;
    Some(text[start..end].to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_errors_and_endpoints() {
        assert!(
            valid_bucket("runs-prod")
                && !valid_bucket("Runs")
                && !valid_bucket("ab")
                && !valid_bucket("-runs")
        );
        assert!(valid_key("dagster/storage/x/compute_logs/a.out"));
        assert!(!valid_key("") && !valid_key("a//b") && !valid_key("a/../b") && !valid_key("a\nb"));
        assert_eq!(
            error_code(b"<Error><Code>NoSuchKey</Code></Error>").as_deref(),
            Some("NoSuchKey")
        );
        let key = || Credentials::new("AKIDEXAMPLE", "secret").unwrap();
        assert!(ObjectStore::new("http://rustfs:9000", "us-east-1", key()).is_ok());
        assert!(ObjectStore::new("https://rustfs:9000", "us-east-1", key()).is_err());
        assert!(ObjectStore::new("http://rustfs:9000", "US", key()).is_err());
    }

    fn answer(status: u16, range: Option<&str>, body: &'static [u8]) -> http1::Response {
        let mut headers = hyper::HeaderMap::new();
        if let Some(range) = range {
            headers.insert("content-range", range.parse().unwrap());
        }
        http1::Response {
            status,
            headers,
            body: Bytes::from_static(body),
        }
    }

    #[test]
    fn answers_are_taken_only_as_the_spec_says() {
        let found = |b: &[u8]| Ok(Object::Found(b.to_vec()));
        assert_eq!(
            accept(&answer(206, Some("bytes 4-7/10"), b"4567"), 4, 4),
            found(b"4567")
        );
        // A range that starts elsewhere, or more bytes than asked for.
        assert!(matches!(
            accept(&answer(206, Some("bytes 0-3/10"), b"0123"), 4, 4),
            Err(Failure::Error(_))
        ));
        assert!(matches!(
            accept(&answer(206, None, b"4567"), 4, 4),
            Err(Failure::Error(_))
        ));
        assert!(matches!(
            accept(&answer(206, Some("bytes 4-9/10"), b"456789"), 4, 4),
            Err(Failure::Error(_))
        ));
        // The range ignored: the whole object, taken only at offset 0 and when short enough.
        assert_eq!(accept(&answer(200, None, b"0123"), 0, 4), found(b"0123"));
        assert!(matches!(
            accept(&answer(200, None, b"0123456789"), 0, 4),
            Err(Failure::Error(_))
        ));
        assert!(matches!(
            accept(&answer(200, None, b"0123"), 4, 4),
            Err(Failure::Error(_))
        ));
        let xml = |code: &str| {
            format!("<Error><Code>{code}</Code></Error>")
                .leak()
                .as_bytes()
        };
        assert_eq!(
            accept(&answer(416, None, xml("InvalidRange")), 10, 4),
            found(b"")
        );
        assert!(matches!(
            accept(&answer(416, None, xml("Other")), 10, 4),
            Err(Failure::Error(_))
        ));
        assert_eq!(
            accept(&answer(404, None, xml("NoSuchKey")), 0, 4),
            Ok(Object::Missing)
        );
        assert!(matches!(
            accept(&answer(404, None, xml("NoSuchBucket")), 0, 4),
            Err(Failure::Error(_))
        ));
        assert_eq!(
            accept(&answer(403, None, xml("SignatureDoesNotMatch")), 0, 4),
            Err(Failure::Refused("SignatureDoesNotMatch".to_owned()))
        );
    }
}
