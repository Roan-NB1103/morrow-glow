//! Command line of the Control Plane. The local demo mode serves on loopback
//! only (decision D007): a listen address that is not loopback is refused.

use std::net::SocketAddr;

pub const DEFAULT_LISTEN: &str = "127.0.0.1:8090";
/// Host names served when no `--allowed-host` is given.
pub const DEFAULT_HOSTS: [&str; 3] = ["localhost", "127.0.0.1", "[::1]"];

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    pub listen: SocketAddr,
    /// Host names (without port) accepted in the `Host` header, lower case.
    pub allowed_hosts: Vec<String>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Command {
    Serve(Config),
    Help,
    Version,
}

pub fn help() -> String {
    format!(
        "Usage: morrow-glow-control-plane [--listen ADDR] [--allowed-host NAME]...\n\n\
         Serves the read API on ADDR (default {DEFAULT_LISTEN}; loopback only).\n\
         --allowed-host  a host name the Host header may name, besides {}\n\
         \x20               (repeat; for example a Codespaces forwarding host)\n",
        DEFAULT_HOSTS.join(", ")
    )
}

pub fn parse(args: impl IntoIterator<Item = String>) -> Result<Command, String> {
    let mut listen = None;
    let mut hosts: Vec<String> = DEFAULT_HOSTS.iter().map(|h| (*h).to_owned()).collect();
    let mut args = args.into_iter();
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--help" | "-h" => return Ok(Command::Help),
            "--version" => return Ok(Command::Version),
            "--listen" => {
                let value = args.next().ok_or("--listen needs an address")?;
                listen = Some(listen_addr(&value)?);
            }
            "--allowed-host" => {
                let value = args.next().ok_or("--allowed-host needs a host name")?;
                let host = host_name(&value)?;
                if !hosts.contains(&host) {
                    hosts.push(host);
                }
            }
            other => return Err(format!("unknown argument {other:?}; see --help")),
        }
    }
    let listen = match listen {
        Some(addr) => addr,
        None => listen_addr(DEFAULT_LISTEN)?,
    };
    Ok(Command::Serve(Config {
        listen,
        allowed_hosts: hosts,
    }))
}

/// A socket address on loopback (127.0.0.0/8 or ::1).
pub fn listen_addr(text: &str) -> Result<SocketAddr, String> {
    let addr: SocketAddr = text
        .parse()
        .map_err(|_| format!("{text:?} is not an address such as {DEFAULT_LISTEN}"))?;
    if !addr.ip().is_loopback() {
        return Err(format!(
            "{addr} is not a loopback address: the local demo mode serves on loopback only (D007)"
        ));
    }
    Ok(addr)
}

/// A DNS name or a bracketed IPv6 address, lower case, without port.
fn host_name(text: &str) -> Result<String, String> {
    let host = text.to_ascii_lowercase();
    let bracketed = host.starts_with('[') && host.ends_with(']') && host.len() > 2;
    let dns = !host.is_empty()
        && host.len() <= 253
        && host
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '.' || c == '-')
        && !host.starts_with(['.', '-']);
    if bracketed || dns {
        Ok(host)
    } else {
        Err(format!("{text:?} is not a host name (no port, no scheme)"))
    }
}
