//! Command line of the Control Plane. The local demo mode serves on loopback
//! only (decision D007): a listen address that is not loopback is refused.
//! The one exception is `--container`: inside a container the server may bind
//! the unspecified address (0.0.0.0 or [::]) so that the port can be
//! published, and Compose publishes it on the host's 127.0.0.1 only.

use crate::features;
use crate::store::{DbtSource, Sources};
use crate::token::Token;
use std::net::SocketAddr;
use std::path::PathBuf;

use morrow_glow_defaults::CONTROL_PLANE_CONTAINER_PORT;

/// The address `serve` and `health` use without one: loopback, on the
/// Control Plane's port.
pub fn default_listen() -> String {
    format!("127.0.0.1:{CONTROL_PLANE_CONTAINER_PORT}")
}
/// Longer than any path of the API or the web UI's `/up`.
const MAX_HEALTH_PATH_BYTES: usize = 64;
/// The longest DNS name in text form (RFC 1035 section 2.3.4, without the
/// final dot).
const MAX_DNS_NAME_BYTES: usize = 253;
/// The path `health` asks for unless `--path` names another one (the web
/// UI's container asks its own server for `/up` with this binary).
pub const HEALTH_PATH: &str = "/api/v1/health";

/// A path for `health --path`: one or more `/segment`s of letters, digits,
/// `-` and `_`, so that nothing else can be put into the request line.
fn health_path(path: &str) -> bool {
    path.len() <= MAX_HEALTH_PATH_BYTES
        && path.starts_with('/')
        && path[1..].split('/').all(|s| {
            !s.is_empty()
                && s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
        })
}
/// Host names served when no `--allowed-host` is given.
pub const DEFAULT_HOSTS: [&str; 3] = ["localhost", "127.0.0.1", "[::1]"];

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    pub listen: SocketAddr,
    /// `--container`: the unspecified address may be bound (see above).
    pub container: bool,
    /// Host names (without port) accepted in the `Host` header, lower case.
    pub allowed_hosts: Vec<String>,
    pub sources: Sources,
    /// `--token-file`: the access token every route but the health check
    /// needs (`Authorization: Bearer`). `None` only when a caller of the
    /// library builds the configuration itself; the command line requires it.
    pub token: Option<Token>,
    /// `--dagster-url`: the orchestrator's webserver that accepts mutations.
    pub dagster: Option<crate::runs::Dagster>,
    /// `--model-editor-url`: the service behind the SQL editor.
    pub editor: Option<crate::editor::Editor>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Command {
    Serve(Box<Config>),
    /// `health [ADDR] [--path PATH]`: asks a running server on loopback for
    /// its health (PATH, default /api/v1/health, must answer 200).
    Health(SocketAddr, String),
    Help,
    Version,
}

pub fn help() -> String {
    let default_listen = default_listen();
    format!(
        "Usage: morrow-glow-control-plane --token-file FILE [--listen ADDR] [--container]\n\
         \x20      [--allowed-host NAME]...\n\
         \x20      [--dbt-runs DIR --dbt-catalogs FILE] [--dbt-docs DIR]\n\
         \x20      [--dlt-runs DIR]\n\
         \x20      [--ontology FILE --open-ontologies BINARY] [--features LIST]\n\
         \x20      [--environment NAME]\n\
         \x20      [--dagster-url http://HOST:PORT] [--model-editor-url http://HOST:PORT]\n\
         \x20      morrow-glow-control-plane health [ADDR] [--path PATH]\n\n\
         Serves the read API on ADDR (default {default_listen}; loopback only).\n\
         --token-file    the access token (one line, 32+ characters of A-Za-z0-9_-,\n\
         \x20               not readable by other users); every route but\n\
         \x20               /api/v1/health needs it as `Authorization: Bearer`\n\
         --container     inside a container only: ADDR may also be 0.0.0.0 or [::]\n\
         \x20               (publish the port on the host's 127.0.0.1 only)\n\
         --allowed-host  a host name the Host header may name, besides {}\n\
         \x20               (repeat; for example a Codespaces forwarding host)\n\
         --dbt-runs      dagster-dbt's run directories (DBT_TARGET_PATH)\n\
         --dbt-catalogs  the dbt project's catalogs.yml\n\
         --dbt-docs      the dbt docs site (index.html, assets/, info_schema/)\n\
         --dlt-runs      the dlt run reports (<pipeline>/<load id>/load.json)\n\
         --ontology      the project's ontology (Turtle)\n\
         --open-ontologies  the pinned open-ontologies binary that reads it\n\
         --features      the optional features of this installation (default {}),\n\
         \x20               or none\n\
         --environment   environment name in canonical keys (default playground)\n\
         --dagster-url   the orchestrator's webserver that accepts mutations, on an\n\
         \x20               internal network (runs API: start, list, cancel)\n\
         --model-editor-url  the service that runs queries and stores models, on an\n\
         \x20               internal network (query and models API)\n\
         health          exits 0 if the server on ADDR answers its health check\n",
        DEFAULT_HOSTS.join(", "),
        features::ALL.join(",")
    )
}

pub fn parse(args: impl IntoIterator<Item = String>) -> Result<Command, String> {
    let mut listen: Option<String> = None;
    let mut container = false;
    let mut token_file: Option<PathBuf> = None;
    let mut dagster = None;
    let mut editor = None;
    let (mut dbt_runs, mut dbt_catalogs) = (None, None);
    let mut sources = Sources {
        dbt: None,
        dbt_docs: None,
        dlt_runs: None,
        ontology: None,
        open_ontologies: None,
        features: features::ALL.map(str::to_owned).to_vec(),
        environment: "playground".to_owned(),
    };
    let mut hosts: Vec<String> = DEFAULT_HOSTS.iter().map(|h| (*h).to_owned()).collect();
    let mut args = args.into_iter().peekable();
    if args.peek().is_some_and(|a| a == "health") {
        let addr = args.nth(1).unwrap_or_else(default_listen);
        let path = match (args.next().as_deref(), args.next()) {
            (None, _) => HEALTH_PATH.to_owned(),
            (Some("--path"), Some(path)) if health_path(&path) => path,
            (Some("--path"), _) => return Err("--path needs a path such as /up".to_owned()),
            (Some(extra), _) => return Err(format!("unknown argument {extra:?}; see --help")),
        };
        return match args.next() {
            None => Ok(Command::Health(listen_addr(&addr)?, path)),
            Some(extra) => Err(format!("unknown argument {extra:?}; see --help")),
        };
    }
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--help" | "-h" => return Ok(Command::Help),
            "--version" => return Ok(Command::Version),
            "--listen" => listen = Some(args.next().ok_or("--listen needs an address")?),
            "--container" => container = true,
            "--token-file" => token_file = Some(path(args.next(), "--token-file")?),
            "--dagster-url" => {
                let url = args.next().ok_or("--dagster-url needs a URL")?;
                dagster = Some(crate::runs::Dagster::parse(&url)?);
            }
            "--model-editor-url" => {
                let url = args.next().ok_or("--model-editor-url needs a URL")?;
                editor = Some(crate::editor::Editor::parse(&url)?);
            }
            "--allowed-host" => {
                let value = args.next().ok_or("--allowed-host needs a host name")?;
                let host = host_name(&value)?;
                if !hosts.contains(&host) {
                    hosts.push(host);
                }
            }
            "--dbt-runs" => dbt_runs = Some(path(args.next(), "--dbt-runs")?),
            "--dbt-catalogs" => dbt_catalogs = Some(path(args.next(), "--dbt-catalogs")?),
            "--dbt-docs" => sources.dbt_docs = Some(path(args.next(), "--dbt-docs")?),
            "--dlt-runs" => sources.dlt_runs = Some(path(args.next(), "--dlt-runs")?),
            "--ontology" => sources.ontology = Some(path(args.next(), "--ontology")?),
            "--open-ontologies" => {
                sources.open_ontologies = Some(path(args.next(), "--open-ontologies")?);
            }
            "--features" => {
                let list = args.next().ok_or("--features needs a list, or none")?;
                sources.features = match list.as_str() {
                    "none" => Vec::new(),
                    _ => list.split(',').map(str::to_owned).collect(),
                };
                if let Some(unknown) = sources
                    .features
                    .iter()
                    .find(|f| !features::ALL.contains(&f.as_str()))
                {
                    return Err(format!("--features: {unknown:?} is not a feature"));
                }
            }
            "--environment" => {
                sources.environment = args.next().ok_or("--environment needs a name")?;
            }
            other => return Err(format!("unknown argument {other:?}; see --help")),
        }
    }
    let text = listen.unwrap_or_else(default_listen);
    let text = text.as_str();
    let listen = match listen_addr(text) {
        Err(_)
            if container
                && text
                    .parse()
                    .is_ok_and(|a: SocketAddr| a.ip().is_unspecified()) =>
        {
            text.parse().map_err(|_| text.to_owned())?
        }
        other => other?,
    };
    sources.dbt = match (dbt_runs, dbt_catalogs) {
        (Some(runs), Some(catalogs)) => Some(DbtSource { runs, catalogs }),
        (None, None) => None,
        _ => return Err("--dbt-runs and --dbt-catalogs go together".to_owned()),
    };
    if sources.ontology.is_some() != sources.open_ontologies.is_some() {
        return Err("--ontology and --open-ontologies go together".to_owned());
    }
    let token = Token::read(&token_file.ok_or(
        "--token-file is required: loopback alone is not authentication (threat model TM-C3)",
    )?)?;
    Ok(Command::Serve(Box::new(Config {
        listen,
        container,
        allowed_hosts: hosts,
        sources,
        token: Some(token),
        dagster,
        editor,
    })))
}

/// A socket address on loopback (127.0.0.0/8 or ::1).
pub fn listen_addr(text: &str) -> Result<SocketAddr, String> {
    let addr: SocketAddr = text
        .parse()
        .map_err(|_| format!("{text:?} is not an address such as {}", default_listen()))?;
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
    let bracketed = host.starts_with('[') && host.ends_with(']') && host.len() > "[]".len();
    let dns = !host.is_empty()
        && host.len() <= MAX_DNS_NAME_BYTES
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

fn path(value: Option<String>, flag: &str) -> Result<PathBuf, String> {
    value
        .filter(|v| !v.is_empty())
        .map(PathBuf::from)
        .ok_or_else(|| format!("{flag} needs a path"))
}
