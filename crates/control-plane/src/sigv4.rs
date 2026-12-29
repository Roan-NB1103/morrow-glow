//! AWS Signature Version 4 for the Control Plane's reads from the object
//! store (RustFS, S3 API): the `Authorization` header that the AWS SDKs and
//! RustFS use (ADR-0021 decision 16, E2b part 2).
//!
//! HMAC-SHA256 with RustCrypto `hmac` and `sha2`; checked against AWS's own
//! signing test suite and botocore's signer in the tests below.

use hmac::{Hmac, KeyInit, Mac};
use morrow_glow_connector_sdk::Timestamp;
use sha2::{Digest, Sha256};
use std::fmt;

const ALGORITHM: &str = "AWS4-HMAC-SHA256";
const TERMINATOR: &str = "aws4_request";
/// SHA-256 of an empty body: a GET sends none, and S3 asks for its hash in
/// `x-amz-content-sha256`.
pub const EMPTY_SHA256: &str = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";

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

/// `YYYYMMDDTHHMMSSZ`, the form of `x-amz-date`.
pub fn amz_date(now: Timestamp) -> String {
    now.to_string().replace(['-', ':'], "")
}

/// S3's URI encoding: every byte but `A-Z a-z 0-9 - _ . ~` as `%XX`; `/`
/// kept in a path (`encode_slash` false), encoded in a query value.
pub fn uri_encode(text: &str, encode_slash: bool) -> String {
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

/// What a request signs: method, URI-encoded path, canonical query string,
/// every signed header (names in lower case, values trimmed), the body's
/// SHA-256 and the `x-amz-date` value.
pub struct Request<'a> {
    pub method: &'a str,
    pub path: &'a str,
    pub query: &'a str,
    pub headers: &'a [(&'a str, &'a str)],
    pub payload_sha256: &'a str,
    pub amz_date: &'a str,
}

/// The `Authorization` header of `request` for `service` in `region`.
pub fn authorization(
    credentials: &Credentials,
    region: &str,
    service: &str,
    request: &Request<'_>,
) -> String {
    let mut sorted = request.headers.to_vec();
    sorted.sort_unstable_by_key(|(name, _)| *name);
    let canonical_headers: String = sorted.iter().map(|(n, v)| format!("{n}:{v}\n")).collect();
    let signed_headers = sorted.iter().map(|(n, _)| *n).collect::<Vec<_>>().join(";");
    let canonical = format!(
        "{}\n{}\n{}\n{canonical_headers}\n{signed_headers}\n{}",
        request.method, request.path, request.query, request.payload_sha256
    );
    let amz_date = request.amz_date;
    let date = amz_date.get(..8).unwrap_or(amz_date); // YYYYMMDD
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
        let headers = [
            ("host", "example.amazonaws.com"),
            ("x-amz-date", "20150830T123600Z"),
        ];
        let request = Request {
            method: "GET",
            path: "/",
            query: "",
            headers: &headers,
            payload_sha256: EMPTY_SHA256,
            amz_date: "20150830T123600Z",
        };
        assert_eq!(
            authorization(&example(), "us-east-1", "service", &request),
            "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20150830/us-east-1/service/aws4_request, \
             SignedHeaders=host;x-amz-date, \
             Signature=5fa00fa31553b73ebf1942676e86291e8372ff2a2260956d9b8aae1d763fbf31"
        );
    }

    /// The object store read of E2b part 2, signed by botocore 1.43.127's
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
        let headers = [
            ("x-amz-date", "20261229T195849Z"),
            ("host", "rustfs:9000"),
            ("range", "bytes=10-265"),
            ("x-amz-content-sha256", EMPTY_SHA256),
        ];
        let request = Request {
            method: "GET",
            path: &path,
            query: "",
            headers: &headers,
            payload_sha256: EMPTY_SHA256,
            amz_date: "20261229T195849Z",
        };
        assert_eq!(
            authorization(&example(), "us-east-1", "s3", &request),
            "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20261229/us-east-1/s3/aws4_request, \
             SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, \
             Signature=b49e909af3a9da2a9d5a073234b62eef014b1e00beee7e1a6b6b0cd853d37695"
        );
    }

    #[test]
    fn encoding_dates_and_keys() {
        assert_eq!(uri_encode("a/b c+é", false), "a/b%20c%2B%C3%A9");
        assert_eq!(uri_encode("a/b", true), "a%2Fb");
        assert_eq!(
            amz_date(Timestamp::parse("2026-12-29T19:58:49Z").unwrap()),
            "20261229T195849Z"
        );
        assert!(!format!("{:?}", example()).contains("EXAMPLEKEY"));
        assert!(Credentials::new("a b", "c").is_err() && Credentials::new("a", "").is_err());
    }
}
