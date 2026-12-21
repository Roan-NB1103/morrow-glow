//! Command line of the Control Plane. The local demo mode serves on loopback
//! only (decision D007): a listen address that is not loopback is refused.

use std::net::SocketAddr;

pub const DEFAULT_LISTEN: &str = "127.0.0.1:8090";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    pub listen: SocketAddr,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Command {
    Serve(Config),
    Help,
    Version,
}

pub fn help() -> String {
    format!(
        "Usage: morrow-glow-control-plane [--listen ADDR]\n\n\
         Serves the read API on ADDR (default {DEFAULT_LISTEN}; loopback only).\n"
    )
}

pub fn parse(args: impl IntoIterator<Item = String>) -> Result<Command, String> {
    let mut listen = None;
    let mut args = args.into_iter();
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--help" | "-h" => return Ok(Command::Help),
            "--version" => return Ok(Command::Version),
            "--listen" => {
                let value = args.next().ok_or("--listen needs an address")?;
                listen = Some(listen_addr(&value)?);
            }
            other => return Err(format!("unknown argument {other:?}; see --help")),
        }
    }
    let listen = match listen {
        Some(addr) => addr,
        None => listen_addr(DEFAULT_LISTEN)?,
    };
    Ok(Command::Serve(Config { listen }))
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
