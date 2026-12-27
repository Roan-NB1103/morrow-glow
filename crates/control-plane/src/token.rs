//! The per-install access token of the local mode (threat model, D007 option
//! L2; ADR-0011, Local mode). It is generated once per install into a file
//! that only its owner can read; the web UI exchanges it for a session cookie,
//! and the CLI, agents and the web UI's server send it as a bearer token.
//! Loopback alone is no authentication (TM-C3): every route but the health
//! check needs it.

use std::fmt;
use std::path::Path;

/// Shortest and longest accepted token; the web UI's server checks the same.
pub const MIN_LEN: usize = morrow_glow_defaults::BEARER_MIN_CHARS;
const MAX_LEN: usize = morrow_glow_defaults::BEARER_MAX_CHARS;

/// A token; its `Debug` output never shows the value.
#[derive(Clone, PartialEq, Eq)]
pub struct Token(String);

impl fmt::Debug for Token {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("Token(<redacted>)")
    }
}

impl Token {
    /// Reads the token file: one line of [A-Za-z0-9_-], at least
    /// [`MIN_LEN`] characters. On Unix the file must not be readable or
    /// writable by others (mode o-rwx), as for an SSH key.
    pub fn read(path: &Path) -> Result<Self, String> {
        let shown = path.display();
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let mode = std::fs::metadata(path)
                .map_err(|e| format!("token file {shown}: {e}"))?
                .permissions()
                .mode();
            if mode & 0o007 != 0 {
                return Err(format!(
                    "token file {shown} is accessible by other users (mode {:o}); chmod o-rwx it",
                    mode & 0o777
                ));
            }
        }
        let text = std::fs::read_to_string(path).map_err(|e| format!("token file {shown}: {e}"))?;
        Self::parse(text.trim_end_matches(['\n', '\r']))
            .map_err(|e| format!("token file {shown}: {e}"))
    }

    pub fn parse(value: &str) -> Result<Self, String> {
        if value.len() < MIN_LEN || value.len() > MAX_LEN {
            return Err(format!("a token has {MIN_LEN} to {MAX_LEN} characters"));
        }
        if !value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
        {
            return Err("a token has only the characters A-Z a-z 0-9 - _".to_owned());
        }
        Ok(Self(value.to_owned()))
    }

    /// Compares in time that depends on the lengths only, not on where the
    /// values differ.
    pub fn matches(&self, presented: &str) -> bool {
        let (a, b) = (self.0.as_bytes(), presented.as_bytes());
        let mut diff = a.len() ^ b.len();
        for (i, x) in a.iter().enumerate() {
            diff |= usize::from(x ^ b.get(i).copied().unwrap_or(0));
        }
        diff == 0
    }

    /// The bearer token of an `Authorization` header value, if it is one
    /// (RFC 6750, section 2.1; the scheme is case-insensitive).
    pub fn bearer(header: &str) -> Option<&str> {
        let (scheme, value) = header.split_once(' ')?;
        scheme
            .eq_ignore_ascii_case("bearer")
            .then(|| value.trim_matches(' '))
    }
}
