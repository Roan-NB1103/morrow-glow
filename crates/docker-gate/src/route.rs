//! Which Docker API call a request is, from its method and path.

use crate::{Denial, deny};

/// A Docker API call the filter knows. Anything else is refused.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Route {
    /// `GET`/`HEAD /_ping`.
    Ping,
    /// `GET /version`.
    Version,
    /// `POST /containers/create`; the body goes to [`crate::check_create`].
    Create,
    /// A call on one container. The proxy allows it only for a container it
    /// created itself (it keeps their IDs and checks the environment label).
    Container { id: String, action: Action },
    /// `GET /networks/{id}`; the proxy allows only the policy's network.
    NetworkInspect { id: String },
    /// `POST /networks/{id}/connect`; the policy's network and an own container.
    NetworkConnect { id: String },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Action {
    Inspect,
    Start,
    Stop,
    Wait,
    Remove,
}

/// Parse `method` and `target` (path and query, as on the request line).
/// The API version prefix (`/v1.45`) is optional, as in Docker itself.
pub fn route(method: &str, target: &str) -> Result<Route, Denial> {
    let (path, query) = target.split_once('?').unwrap_or((target, ""));
    let segments: Vec<&str> = path.strip_prefix('/').unwrap_or(path).split('/').collect();
    let segments = match segments.split_first() {
        Some((first, rest)) if is_version(first) => rest.to_vec(),
        _ => segments,
    };
    let (found, allowed_query): (Route, &[&str]) = match (method, segments.as_slice()) {
        ("GET" | "HEAD", ["_ping"]) => (Route::Ping, &[]),
        ("GET", ["version"]) => (Route::Version, &[]),
        ("POST", ["containers", "create"]) => (Route::Create, &["name"]),
        ("GET", ["containers", id, "json"]) => (container(id, Action::Inspect)?, &[]),
        ("POST", ["containers", id, "start"]) => (container(id, Action::Start)?, &[]),
        ("POST", ["containers", id, "stop"]) => (container(id, Action::Stop)?, &["t"]),
        ("POST", ["containers", id, "wait"]) => (container(id, Action::Wait)?, &["condition"]),
        ("DELETE", ["containers", id]) => (container(id, Action::Remove)?, &["v", "force"]),
        ("GET", ["networks", id]) => (Route::NetworkInspect { id: plain(id)? }, &[]),
        ("POST", ["networks", id, "connect"]) => (Route::NetworkConnect { id: plain(id)? }, &[]),
        _ => return deny(format!("{method} {path} is not a call the launchers need")),
    };
    for pair in query.split('&').filter(|pair| !pair.is_empty()) {
        let (key, value) = pair.split_once('=').unwrap_or((pair, ""));
        if !allowed_query.contains(&key) {
            return deny(format!(
                "query parameter {key:?} is not allowed on {method} {path}"
            ));
        }
        plain(value)?;
    }
    Ok(found)
}

fn container(id: &str, action: Action) -> Result<Route, Denial> {
    Ok(Route::Container {
        id: plain(id)?,
        action,
    })
}

/// IDs, names and query values: letters, digits, `_`, `.` and `-` only, so no
/// percent-encoding or path tricks reach Docker.
pub(crate) fn plain(text: &str) -> Result<String, Denial> {
    let plain = text
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || matches!(c, '_' | '.' | '-'));
    if text.is_empty() || !plain || text.starts_with('.') {
        return deny(format!("{text:?} is not a plain ID or name"));
    }
    Ok(text.to_owned())
}

/// `v1.45` and the like.
fn is_version(segment: &str) -> bool {
    segment
        .strip_prefix('v')
        .and_then(|rest| rest.split_once('.'))
        .is_some_and(|(major, minor)| {
            [major, minor]
                .iter()
                .all(|part| !part.is_empty() && part.chars().all(|c| c.is_ascii_digit()))
        })
}
