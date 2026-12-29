//! The proxy: listens on its own Unix socket, applies the rules and forwards
//! what they allow to the Docker socket. Refused requests never reach Docker;
//! each decision is one JSON line on standard error.

use crate::{Action, Denial, Policy, Route, check_create, route};
use bytes::Bytes;
use http_body_util::{BodyExt, Full, Limited};
use hyper::body::Incoming;
use hyper::header::{CONNECTION, CONTENT_LENGTH, CONTENT_TYPE, HOST, HeaderMap, TRANSFER_ENCODING};
use hyper::{Method, Request, Response, StatusCode};
use hyper_util::rt::TokioIo;
use serde_json::{Value, json};
use std::collections::HashSet;
use std::convert::Infallible;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tokio::net::{UnixListener, UnixStream};

/// Largest request or reply body the proxy reads, in bytes. A create body from
/// docker-py is about 1 KiB and an inspect reply a few KiB (fixtures); 1 MiB
/// leaves room without letting a client exhaust memory.
pub const MAX_BODY_BYTES: usize = 1024 * 1024;
/// The label that names a container's environment; every policy requires it.
pub const ENVIRONMENT_LABEL: &str = "morrow-glow.environment";

/// The filter's state: the policies, the Docker socket, and the IDs of the
/// containers it created (others are looked up, see [`Gate::owns`]).
pub struct Gate {
    policies: Vec<Policy>,
    upstream: PathBuf,
    own: Mutex<HashSet<String>>,
}

type Reply = Response<Full<Bytes>>;

/// A buffered reply from Docker.
struct Upstream {
    status: StatusCode,
    headers: HeaderMap,
    body: Bytes,
}

impl Upstream {
    /// Hop-by-hop and length headers are dropped: the body was read whole.
    fn into_reply(self) -> Reply {
        let mut reply = Response::new(Full::new(self.body));
        *reply.status_mut() = self.status;
        for (name, value) in &self.headers {
            if ![CONNECTION, CONTENT_LENGTH, TRANSFER_ENCODING].contains(name) {
                reply.headers_mut().append(name, value.clone());
            }
        }
        reply
    }
}

impl Gate {
    pub fn new(policies: Vec<Policy>, upstream: PathBuf) -> Self {
        Self {
            policies,
            upstream,
            own: Mutex::new(HashSet::new()),
        }
    }

    /// Serve connections until the listener fails.
    pub async fn serve(self: Arc<Self>, listener: UnixListener) -> std::io::Result<()> {
        loop {
            let (stream, _) = listener.accept().await?;
            let gate = Arc::clone(&self);
            tokio::spawn(async move {
                let service = hyper::service::service_fn(move |request| {
                    let gate = Arc::clone(&gate);
                    async move { Ok::<_, Infallible>(gate.handle(request).await) }
                });
                let connection = hyper::server::conn::http1::Builder::new();
                if let Err(error) = connection
                    .serve_connection(TokioIo::new(stream), service)
                    .await
                {
                    log(json!({"event": "connection_error", "error": error.to_string()}));
                }
            });
        }
    }

    async fn handle(&self, request: Request<Incoming>) -> Reply {
        let method = request.method().clone();
        let target = request
            .uri()
            .path_and_query()
            .map_or("/", |t| t.as_str())
            .to_owned();
        let body = match Limited::new(request.into_body(), MAX_BODY_BYTES)
            .collect()
            .await
        {
            Ok(body) => body.to_bytes(),
            Err(_) => {
                return refuse(
                    &method,
                    &target,
                    &Denial("request body unreadable or too large".into()),
                );
            }
        };
        match self.decide(&method, &target, &body).await {
            Ok(created) => match self.forward(method.clone(), &target, body).await {
                Ok(reply) => {
                    self.record(&method, &target, created, &reply);
                    log(
                        json!({"decision": "allow", "method": method.as_str(), "path": target, "status": reply.status.as_u16()}),
                    );
                    reply.into_reply()
                }
                Err(error) => {
                    log(json!({"event": "upstream_error", "error": error}));
                    message(
                        StatusCode::BAD_GATEWAY,
                        "Docker is not reachable through the gate",
                    )
                }
            },
            Err(denial) => refuse(&method, &target, &denial),
        }
    }

    /// `Ok(true)` for an allowed create (its reply holds the new ID).
    async fn decide(&self, method: &Method, target: &str, body: &Bytes) -> Result<bool, Denial> {
        match route(method.as_str(), target)? {
            Route::Ping | Route::Version => Ok(false),
            Route::Create => {
                let body: Value = serde_json::from_slice(body)
                    .map_err(|_| Denial("create body is not JSON".into()))?;
                let environment = body["Labels"][ENVIRONMENT_LABEL].as_str();
                let Some(policy) = self
                    .policies
                    .iter()
                    .find(|p| Some(p.environment.as_str()) == environment)
                else {
                    return Err(Denial(format!(
                        "label {ENVIRONMENT_LABEL} names no environment of the gate"
                    )));
                };
                check_create(policy, &body).map(|()| true)
            }
            Route::Container { id, .. } => self.owns(&id).await.map(|()| false),
            Route::NetworkInspect { id } => self.network(&id).await.map(|()| false),
            Route::NetworkConnect { id } => {
                self.network(&id).await?;
                let body: Value = serde_json::from_slice(body)
                    .map_err(|_| Denial("connect body is not JSON".into()))?;
                let fields = body
                    .as_object()
                    .ok_or_else(|| Denial("connect body must be an object".into()))?;
                for (key, value) in fields {
                    let plain = key == "Container"
                        || (key == "EndpointConfig"
                            && (value.is_null()
                                || value.as_object().is_some_and(|m| m.is_empty())));
                    if !plain {
                        return Err(Denial(format!("connect field {key} is not allowed")));
                    }
                }
                let container = body["Container"]
                    .as_str()
                    .ok_or_else(|| Denial("connect needs a Container".into()))?;
                self.owns(container).await.map(|()| false)
            }
        }
    }

    /// A container the gate created, or one whose labels and image match a
    /// policy (so a restarted gate still manages its runs).
    async fn owns(&self, id: &str) -> Result<(), Denial> {
        if self.own.lock().is_ok_and(|own| own.contains(id)) {
            return Ok(());
        }
        let denied = || Denial(format!("container {id} was not created through the gate"));
        let target = format!("/containers/{}/json", crate::route::plain(id)?);
        let reply = self
            .forward(Method::GET, &target, Bytes::new())
            .await
            .map_err(|_| denied())?;
        let info: Value = serde_json::from_slice(&reply.body).map_err(|_| denied())?;
        let config = &info["Config"];
        let matches = self.policies.iter().any(|p| {
            config["Labels"][ENVIRONMENT_LABEL].as_str() == Some(p.environment.as_str())
                && config["Image"].as_str() == Some(p.image.as_str())
        });
        if !(reply.status.is_success() && matches) {
            return Err(denied());
        }
        if let (Ok(mut own), Some(full)) = (self.own.lock(), info["Id"].as_str()) {
            own.extend([id.to_owned(), full.to_owned()]);
        }
        Ok(())
    }

    /// A network named in a policy, by name or by ID.
    async fn network(&self, id: &str) -> Result<(), Denial> {
        if self.policies.iter().any(|p| p.network == id) {
            return Ok(());
        }
        let denied = || Denial(format!("network {id} is not an environment's"));
        let target = format!("/networks/{}", crate::route::plain(id)?);
        let reply = self
            .forward(Method::GET, &target, Bytes::new())
            .await
            .map_err(|_| denied())?;
        let info: Value = serde_json::from_slice(&reply.body).unwrap_or(Value::Null);
        let name = info["Name"].as_str();
        if reply.status.is_success()
            && self
                .policies
                .iter()
                .any(|p| Some(p.network.as_str()) == name)
        {
            Ok(())
        } else {
            Err(denied())
        }
    }

    /// Keep the ID of a created container; forget a removed one.
    fn record(&self, method: &Method, target: &str, created: bool, reply: &Upstream) {
        let Ok(mut own) = self.own.lock() else { return };
        if created && reply.status.is_success() {
            let body: Value = serde_json::from_slice(&reply.body).unwrap_or(Value::Null);
            own.extend(body["Id"].as_str().map(str::to_owned));
        }
        if let Ok(Route::Container {
            id,
            action: Action::Remove,
        }) = route(method.as_str(), target)
        {
            own.remove(&id);
        }
    }

    /// One request to the Docker socket; the reply is read whole (no
    /// streaming call is allowed, so every reply is finite and small).
    async fn forward(&self, method: Method, target: &str, body: Bytes) -> Result<Upstream, String> {
        let stream = UnixStream::connect(&self.upstream)
            .await
            .map_err(|e| e.to_string())?;
        let (mut sender, connection) = hyper::client::conn::http1::handshake(TokioIo::new(stream))
            .await
            .map_err(|e| e.to_string())?;
        tokio::spawn(connection);
        let mut request = Request::builder()
            .method(method)
            .uri(target)
            .header(HOST, "docker");
        if !body.is_empty() {
            request = request.header(CONTENT_TYPE, "application/json");
        }
        let request = request.body(Full::new(body)).map_err(|e| e.to_string())?;
        let reply = sender
            .send_request(request)
            .await
            .map_err(|e| e.to_string())?;
        let (parts, body) = reply.into_parts();
        let body = Limited::new(body, MAX_BODY_BYTES)
            .collect()
            .await
            .map_err(|e| e.to_string())?
            .to_bytes();
        Ok(Upstream {
            status: parts.status,
            headers: parts.headers,
            body,
        })
    }
}

fn refuse(method: &Method, target: &str, denial: &Denial) -> Reply {
    log(json!({"decision": "deny", "method": method.as_str(), "path": target, "reason": denial.0}));
    message(
        StatusCode::FORBIDDEN,
        &format!("refused by the morrow-glow docker gate: {denial}"),
    )
}

/// An error in Docker's own shape, so docker-py raises it as an API error.
fn message(status: StatusCode, text: &str) -> Reply {
    let mut reply = Response::new(Full::new(Bytes::from(json!({"message": text}).to_string())));
    *reply.status_mut() = status;
    reply.headers_mut().insert(
        CONTENT_TYPE,
        hyper::header::HeaderValue::from_static("application/json"),
    );
    reply
}

fn log(line: Value) {
    eprintln!("{line}");
}
