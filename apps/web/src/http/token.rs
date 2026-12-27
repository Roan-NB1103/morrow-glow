//! The install's access token (ADR-0011, Local mode; threat model D007,
//! option L2), read from the file in `CONTROL_PLANE_TOKEN_FILE`. The web UI
//! sends it to the Control Plane as a bearer token, and a person signs in by
//! entering it once; the browser then holds only a session cookie.
//!
//! The file is read on each use, so a rotated token takes effect without a
//! restart. It must not be readable by other users, as for an SSH key.

use morrow_glow_defaults::{BEARER_MAX_CHARS, BEARER_MIN_CHARS};
use std::path::PathBuf;
use std::sync::OnceLock;

static FILE: OnceLock<Option<PathBuf>> = OnceLock::new();

/// Records the token file from the application's environment (first call wins).
pub fn configure(file: Option<String>) {
    let _ = FILE.set(file.filter(|f| !f.is_empty()).map(PathBuf::from));
}

/// The token, or why there is none (shown on the sign-in page; never the value).
pub fn read() -> Result<String, String> {
    let path = FILE
        .get()
        .and_then(Option::as_deref)
        .ok_or("CONTROL_PLANE_TOKEN_FILE is not set")?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = std::fs::metadata(path)
            .map_err(|e| format!("the token file cannot be read: {e}"))?
            .permissions()
            .mode();
        if mode & 0o007 != 0 {
            return Err("the token file is accessible by other users; chmod o-rwx it".to_owned());
        }
    }
    let text =
        std::fs::read_to_string(path).map_err(|e| format!("the token file cannot be read: {e}"))?;
    let token = text.trim_end_matches(['\n', '\r']);
    let valid = (BEARER_MIN_CHARS..=BEARER_MAX_CHARS).contains(&token.len())
        && token
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_');
    if valid {
        Ok(token.to_owned())
    } else {
        Err(format!(
            "the token file does not hold a token ({BEARER_MIN_CHARS} to {BEARER_MAX_CHARS} characters of A-Z a-z 0-9 - _)"
        ))
    }
}

/// Compares in time that depends on the lengths only.
pub fn matches(token: &str, presented: &str) -> bool {
    let (a, b) = (token.as_bytes(), presented.as_bytes());
    let mut diff = a.len() ^ b.len();
    for (i, x) in a.iter().enumerate() {
        diff |= usize::from(x ^ b.get(i).copied().unwrap_or(0));
    }
    diff == 0
}

#[cfg(test)]
mod tests {
    use super::matches;

    #[test]
    fn matches_only_the_same_value() {
        let token = "a".repeat(40);
        assert!(matches(&token, &token));
        assert!(!matches(&token, &"a".repeat(39)));
        assert!(!matches(&token, &format!("{token}a")));
        assert!(!matches(&token, &format!("b{}", "a".repeat(39))));
        assert!(!matches(&token, ""));
    }
}
