//! Reads from the object store (RustFS, S3 API): the run logs and the dbt
//! and dlt artifacts that each environment keeps in its own bucket
//! (ADR-0021 decision 16, E2b part 2; docs/requirements/environments.md
//! RUN-06, RUN-07).
//!
//! GET only, path-style addressing (`/bucket/key`), signed with AWS
//! Signature Version 4 in the `Authorization` header (the scheme the AWS
//! SDKs and RustFS use). The signature is computed here with HMAC-SHA256
//! (RustCrypto `hmac` and `sha2`) and checked against AWS's own test suite
//! and botocore's signer in the tests below.

use crate::http1;
use hmac::{Hmac, KeyInit, Mac};
use morrow_glow_connector_sdk::Timestamp;
use sha2::{Digest, Sha256};
use std::fmt;
use std::time::Duration;

/// The algorithm, the service name and the scope terminator of an S3
/// request signature (AWS Signature Version 4).
const ALGORITHM: &str = "AWS4-HMAC-SHA256";
const SERVICE: &str = "s3";
const TERMINATOR: &str = "aws4_request";
/// SHA-256 of an empty body: a GET sends none, and S3 asks for its hash in
/// `x-amz-content-sha256`.
const EMPTY_SHA256: &str = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";
/// How long a read may take, and the room left for the head of an answer
/// beyond its body.
const TIMEOUT: Duration = Duration::from_secs(15);
const HEAD_ALLOWANCE: usize = 64 << 10;
/// The longest object key S3 accepts, in bytes (S3 user guide, "Naming
/// Amazon S3 objects").
const MAX_KEY_BYTES: usize = 1024;

/// An access key and its secret. The secret never appears in `Debug`.
#[derive(Clone, PartialEq, Eq)]
pub struct Credentials {
    access_key: String,
    secret_key: String,
}

impl Credentials {
    /// Both values are printable ASCII without spaces, as RustFS writes them.
    pub fn new(access_key: &str, secret_key: &str) -> Result<Self, String> {
        let ok = |v: &str| !v.is_empty() && v.bytes().all(|b| b.is_ascii_graphic());
        if !ok(access_key) || !ok(secret_key) {
            return Err(
                "an object store key is empty or has spaces or control characters".to_owned(),
            );
        }
        Ok(Self {
            access_key: access_key.to_owned(),
            secret_key: secret_key.to_owned(),
        })
    }
}

impl fmt::Debug for Credentials {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Credentials")
            .field("access_key", &self.access_key)
            .finish_non_exhaustive()
    }
}

/// What a read found: the bytes, or no object at that key.
#[derive(Debug, PartialEq, Eq)]
pub enum Object {
    Found(Vec<u8>),
    Missing,
}

/// Why a read failed: no answer, the store refused the key (HTTP 403), or
/// any other answer.
#[derive(Debug, PartialEq, Eq)]
pub enum Failure {
    Unavailable(String),
    Refused,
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
    /// past the end of the object finds no bytes.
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
        let path = format!("/{bucket}/{}", uri_encode(key, false));
        let last = offset.saturating_add(u64::try_from(max).unwrap_or(u64::MAX) - 1);
        let range = format!("bytes={offset}-{last}");
        let amz_date = amz_date(Timestamp::now());
        let headers = [
            ("host", host.as_str()),
            ("range", range.as_str()),
            ("x-amz-content-sha256", EMPTY_SHA256),
            ("x-amz-date", amz_date.as_str()),
        ];
        let authorization = authorization(
            &self.credentials,
            &self.region,
            SERVICE,
            "GET",
            &path,
            "",
            &headers,
            EMPTY_SHA256,
            &amz_date,
        );
        let request = format!(
            "GET {path} HTTP/1.1\r\nHost: {host}\r\nRange: {range}\r\nx-amz-content-sha256: {EMPTY_SHA256}\r\nx-amz-date: {amz_date}\r\nAuthorization: {authorization}\r\nConnection: close\r\n\r\n"
        );
        let answer = tokio::time::timeout(
            TIMEOUT,
            http1::exchange(
                &self.host,
                self.port,
                request.as_bytes(),
                max + HEAD_ALLOWANCE,
            ),
        )
        .await
        .map_err(|_| Failure::Unavailable("the object store did not answer in time".to_owned()))?
        .map_err(|e| match e {
            http1::Error::Unreachable(e) => {
                Failure::Unavailable(format!("the object store is not reachable: {e}"))
            }
            http1::Error::TooLarge => {
                Failure::Error("the object store sent more than was asked for".to_owned())
            }
            http1::Error::CutOff | http1::Error::Broken => {
                Failure::Unavailable("the object store's answer was cut off or broken".to_owned())
            }
        })?;
        let code = || error_code(&answer.body).unwrap_or_default();
        match answer.status {
            http1::OK | http1::PARTIAL_CONTENT => Ok(Object::Found(answer.body)),
            // The range starts at or after the end of the object.
            http1::RANGE_NOT_SATISFIABLE => Ok(Object::Found(Vec::new())),
            http1::NOT_FOUND if code() == "NoSuchKey" => Ok(Object::Missing),
            http1::FORBIDDEN => Err(Failure::Refused),
            status => Err(Failure::Error(format!(
                "the object store answered HTTP {status} {}",
                code()
            ))),
        }
    }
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

/// `YYYYMMDDTHHMMSSZ`, the form of `x-amz-date`.
fn amz_date(now: Timestamp) -> String {
    now.to_string().replace(['-', ':'], "")
}

/// S3's URI encoding: every byte but `A-Z a-z 0-9 - _ . ~` as `%XX`; `/`
/// kept in a path (`encode_slash` false), encoded in a query value.
fn uri_encode(text: &str, encode_slash: bool) -> String {
    let mut out = String::with_capacity(text.len());
    for b in text.bytes() {
        let keep = b.is_ascii_alphanumeric()
            || matches!(b, b'-' | b'_' | b'.' | b'~')
            || (b == b'/' && !encode_slash);
        if keep {
            out.push(char::from(b));
        } else {
            out.push_str(&format!("%{b:02X}"));
        }
    }
    out
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn hmac(key: &[u8], data: &str) -> Vec<u8> {
    let mut mac = Hmac::<Sha256>::new_from_slice(key).expect("HMAC takes a key of any length");
    mac.update(data.as_bytes());
    mac.finalize().into_bytes().to_vec()
}

/// The `Authorization` header of a request (AWS Signature Version 4):
/// `headers` are every signed header, names in lower case, values trimmed;
/// `path` is already URI-encoded; `query` is the canonical query string.
#[allow(clippy::too_many_arguments)] // the inputs of the canonical request
fn authorization(
    credentials: &Credentials,
    region: &str,
    service: &str,
    method: &str,
    path: &str,
    query: &str,
    headers: &[(&str, &str)],
    payload_sha256: &str,
    amz_date: &str,
) -> String {
    let mut sorted = headers.to_vec();
    sorted.sort_unstable_by_key(|(name, _)| *name);
    let canonical_headers: String = sorted.iter().map(|(n, v)| format!("{n}:{v}\n")).collect();
    let signed_headers = sorted.iter().map(|(n, _)| *n).collect::<Vec<_>>().join(";");
    let canonical = format!(
        "{method}\n{path}\n{query}\n{canonical_headers}\n{signed_headers}\n{payload_sha256}"
    );
    let date = &amz_date[..8]; // YYYYMMDD
    let scope = format!("{date}/{region}/{service}/{TERMINATOR}");
    let to_sign = format!(
        "{ALGORITHM}\n{amz_date}\n{scope}\n{}",
        hex(&Sha256::digest(canonical.as_bytes()))
    );
    let key = [date, region, service, TERMINATOR].iter().fold(
        format!("AWS4{}", credentials.secret_key).into_bytes(),
        |key, part| hmac(&key, part),
    );
    format!(
        "{ALGORITHM} Credential={}/{scope}, SignedHeaders={signed_headers}, Signature={}",
        credentials.access_key,
        hex(&hmac(&key, &to_sign))
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The example key of AWS's signing documentation and test suite.
    fn example() -> Credentials {
        Credentials::new("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY").unwrap()
    }

    /// AWS Signature Version 4 test suite, case get-vanilla
    /// (github.com/awslabs/aws-c-auth, tests/aws-signing-test-suite/v4/
    /// get-vanilla: context.json and header-signature.txt, read 2026-12-29).
    #[test]
    fn the_aws_test_suite_signature_matches() {
        let auth = authorization(
            &example(),
            "us-east-1",
            "service",
            "GET",
            "/",
            "",
            &[
                ("host", "example.amazonaws.com"),
                ("x-amz-date", "20150830T123600Z"),
            ],
            EMPTY_SHA256,
            "20150830T123600Z",
        );
        assert!(
            auth.ends_with(
                "Signature=5fa00fa31553b73ebf1942676e86291e8372ff2a2260956d9b8aae1d763fbf31"
            ),
            "{auth}"
        );
        assert!(auth.starts_with("AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20150830/us-east-1/service/aws4_request, SignedHeaders=host;x-amz-date, "));
    }

    /// The request this module sends, signed by botocore 1.43.127's
    /// S3SigV4Auth on 2026-12-29 (path-style URL
    /// http://rustfs:9000/runs-prod/dagster/storage/0b2c-run/compute_logs/a%20b~c.out,
    /// header Range: bytes=10-265, at 20261229T195849Z).
    #[test]
    fn an_s3_read_is_signed_as_botocore_signs_it() {
        let path = format!(
            "/runs-prod/{}",
            uri_encode("dagster/storage/0b2c-run/compute_logs/a b~c.out", false)
        );
        assert_eq!(
            path,
            "/runs-prod/dagster/storage/0b2c-run/compute_logs/a%20b~c.out"
        );
        let auth = authorization(
            &example(),
            "us-east-1",
            SERVICE,
            "GET",
            &path,
            "",
            &[
                ("x-amz-date", "20261229T195849Z"),
                ("host", "rustfs:9000"),
                ("range", "bytes=10-265"),
                ("x-amz-content-sha256", EMPTY_SHA256),
            ],
            EMPTY_SHA256,
            "20261229T195849Z",
        );
        assert_eq!(
            auth,
            "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20261229/us-east-1/s3/aws4_request, \
             SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, \
             Signature=b49e909af3a9da2a9d5a073234b62eef014b1e00beee7e1a6b6b0cd853d37695"
        );
    }

    #[test]
    fn encoding_dates_names_and_errors() {
        assert_eq!(uri_encode("a/b c+é", false), "a/b%20c%2B%C3%A9");
        assert_eq!(uri_encode("a/b", true), "a%2Fb");
        assert_eq!(
            amz_date(Timestamp::parse("2026-12-29T19:58:49Z").unwrap()),
            "20261229T195849Z"
        );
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
        assert!(!format!("{:?}", example()).contains("EXAMPLEKEY"));
        assert!(Credentials::new("a b", "c").is_err() && Credentials::new("a", "").is_err());
        assert!(ObjectStore::new("http://rustfs:9000", "us-east-1", example()).is_ok());
        assert!(ObjectStore::new("https://rustfs:9000", "us-east-1", example()).is_err());
        assert!(ObjectStore::new("http://rustfs:9000", "US", example()).is_err());
    }
}
