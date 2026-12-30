//! Where the web UI listens and where its encryption key comes from.
//!
//! The local mode serves on loopback only (decision D007), as the Control
//! Plane does: a `SERVER_HOST` that is not a loopback address is refused. The
//! one exception is `WEB_CONTAINER=true`: inside a container the server may
//! bind the unspecified address (0.0.0.0 or ::) so that Compose can publish
//! the port, on the host's 127.0.0.1 only.
//!
//! The session key is read from the file that `APP_KEY_FILE` names, a Compose
//! secret, so that it never passes through the environment or the command
//! line; `APP_KEY` still works for development.

use std::net::IpAddr;

/// Checks the listen host; returns the reason when it is refused.
pub fn check_host(host: &str, container: bool) -> Result<(), String> {
    let name = host.trim_start_matches('[').trim_end_matches(']');
    if name.eq_ignore_ascii_case("localhost") {
        return Ok(());
    }
    match name.parse::<IpAddr>() {
        Ok(ip) if ip.is_loopback() => Ok(()),
        Ok(ip) if ip.is_unspecified() && container => Ok(()),
        Ok(ip) if ip.is_unspecified() => Err(format!(
            "SERVER_HOST {host} is allowed only inside a container (WEB_CONTAINER=true)"
        )),
        _ => Err(format!(
            "SERVER_HOST {host} is not a loopback address; the local mode serves on this machine only"
        )),
    }
}

/// Reads the key from `path`: one line, `base64:` and 32 bytes encoded.
pub fn read_key(path: &str) -> Result<String, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("APP_KEY_FILE {path}: {e}"))?;
    let key = text.trim();
    if key.starts_with("base64:") && key.len() > "base64:".len() {
        Ok(key.to_owned())
    } else {
        Err(format!("APP_KEY_FILE {path} does not hold a base64: key"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loopback_hosts_are_accepted_everywhere() {
        for host in ["127.0.0.1", "localhost", "::1", "[::1]", "127.0.0.2"] {
            assert_eq!(check_host(host, false), Ok(()), "{host}");
        }
    }

    #[test]
    fn the_unspecified_address_needs_a_container() {
        assert!(check_host("0.0.0.0", false).is_err());
        assert!(check_host("::", false).is_err());
        assert_eq!(check_host("0.0.0.0", true), Ok(()));
        assert_eq!(check_host("::", true), Ok(()));
    }

    #[test]
    fn other_addresses_are_refused_even_in_a_container() {
        for host in ["192.168.1.10", "10.0.0.1", "example.com", ""] {
            assert!(check_host(host, true).is_err(), "{host}");
        }
    }

    #[test]
    fn the_key_file_must_hold_a_base64_key() {
        let dir = std::env::temp_dir().join(format!("mg-web-key-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let good = dir.join("good");
        std::fs::write(
            &good,
            "base64:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=\n",
        )
        .unwrap();
        assert_eq!(
            read_key(good.to_str().unwrap()).as_deref(),
            Ok("base64:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
        );
        let bad = dir.join("bad");
        std::fs::write(&bad, "not a key").unwrap();
        assert!(read_key(bad.to_str().unwrap()).is_err());
        assert!(read_key(dir.join("missing").to_str().unwrap()).is_err());
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
