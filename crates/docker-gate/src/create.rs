//! The body of `POST /containers/create`, checked against the [`Policy`].

use crate::{Denial, Policy, deny};
use serde_json::{Map, Value};
use std::collections::BTreeSet;

/// `noexec` and `nosuid` on every tmpfs: nothing written there runs as a
/// program or gains privileges (ADR-0021 decision 16, approved 2026-12-29).
const TMPFS_REQUIRED: [&str; 2] = ["noexec", "nosuid"];
/// The two spellings Docker accepts for no-new-privileges.
const NO_NEW_PRIVILEGES: [&str; 2] = ["no-new-privileges", "no-new-privileges:true"];

/// Allow the create only if every field matches `policy`. A field not named
/// here is refused unless it is `null`.
pub fn check_create(policy: &Policy, body: &Value) -> Result<(), Denial> {
    let body = object(body, "the body")?;
    let mut targets = BTreeSet::new();
    for (key, value) in present(body) {
        match key {
            "Image" => equal(value, &policy.image, key)?,
            "User" => equal(value, &policy.user, key)?,
            "Entrypoint" => strings_equal(value, &policy.entrypoint, key)?,
            "Cmd" | "Env" => strings(value, key).map(drop)?,
            "Labels" => labels(policy, value)?,
            "HostConfig" => targets = host_config(policy, value)?,
            "NetworkingConfig" => networking(policy, value)?,
            "AttachStdin" | "AttachStdout" | "AttachStderr" | "OpenStdin" | "StdinOnce" | "Tty"
            | "NetworkDisabled" => boolean(value, key)?,
            "WorkingDir" | "Hostname" | "Domainname" | "StopSignal" => {
                text(value, key).map(drop)?
            }
            "Volumes" => {}
            _ => return deny(format!("field {key} is not allowed")),
        }
    }
    for key in ["Image", "User", "Entrypoint", "Labels", "HostConfig"] {
        if body.get(key).is_none_or(Value::is_null) {
            return deny(format!("field {key} is required"));
        }
    }
    // docker-py declares each bind target again under `Volumes`; any other
    // entry would be an anonymous volume, writable and outside the policy.
    for target in present(body)
        .filter(|(key, _)| *key == "Volumes")
        .flat_map(|(_, v)| v.as_object())
        .flat_map(Map::keys)
    {
        if !targets.contains(target.as_str()) {
            return deny(format!(
                "Volumes entry {target} is not a mount of the policy"
            ));
        }
    }
    Ok(())
}

/// The HostConfig checks; returns the targets of the allowed binds.
fn host_config<'a>(policy: &'a Policy, value: &Value) -> Result<BTreeSet<&'a str>, Denial> {
    let host = object(value, "HostConfig")?;
    let mut targets = BTreeSet::new();
    for (key, value) in present(host) {
        match key {
            "Binds" => {
                for bind in strings(value, key)? {
                    targets.insert(allowed_bind(policy, bind)?);
                }
            }
            "Tmpfs" => {
                for (target, options) in object(value, key)? {
                    let options = text(options, key)?;
                    let flags: Vec<&str> = options.split(',').collect();
                    if !policy.tmpfs.contains(target) {
                        return deny(format!("tmpfs on {target} is not in the policy"));
                    }
                    if let Some(flag) = TMPFS_REQUIRED.iter().find(|flag| !flags.contains(flag)) {
                        return deny(format!("tmpfs on {target} lacks {flag}"));
                    }
                }
            }
            "ReadonlyRootfs" => require(
                value == &Value::Bool(true),
                "HostConfig.ReadonlyRootfs must be true",
            )?,
            "Privileged" => require(
                value == &Value::Bool(false),
                "HostConfig.Privileged must be false",
            )?,
            "CapDrop" => require(
                strings(value, key)?.contains(&"ALL"),
                "HostConfig.CapDrop must hold ALL",
            )?,
            "CapAdd" => require(
                strings(value, key)?.is_empty(),
                "HostConfig.CapAdd must be empty",
            )?,
            "SecurityOpt" => {
                let options = strings(value, key)?;
                require(
                    options.iter().any(|o| NO_NEW_PRIVILEGES.contains(o)),
                    "HostConfig.SecurityOpt must hold no-new-privileges",
                )?;
                require(
                    options.iter().all(|o| NO_NEW_PRIVILEGES.contains(o)),
                    "HostConfig.SecurityOpt may hold only no-new-privileges",
                )?;
            }
            "NetworkMode" => equal(value, &policy.network, key)?,
            "GroupAdd" => {
                for group in strings(value, key)? {
                    require(
                        policy.group_add.iter().any(|g| g == group),
                        "HostConfig.GroupAdd names a group outside the policy",
                    )?;
                }
            }
            "Memory" => limit(value, policy.max_memory_bytes, key)?,
            "MemorySwap" => require(
                host.get("Memory") == Some(value),
                "HostConfig.MemorySwap must equal Memory (no swap)",
            )?,
            "PidsLimit" => limit(value, policy.max_pids, key)?,
            "AutoRemove" | "Init" => boolean(value, key)?,
            _ => return deny(format!("field HostConfig.{key} is not allowed")),
        }
    }
    for (key, reason) in [
        ("ReadonlyRootfs", "a read-only root file system"),
        ("CapDrop", "dropped capabilities"),
        ("SecurityOpt", "no-new-privileges"),
        ("NetworkMode", "the environment's network"),
        ("Memory", "a memory limit"),
        ("PidsLimit", "a process limit"),
    ] {
        if host.get(key).is_none_or(Value::is_null) {
            return deny(format!("HostConfig.{key} is required: {reason}"));
        }
    }
    Ok(targets)
}

/// `source:target[:mode]` must be one of the policy's binds, read-only when
/// the policy says so. Returns the target.
fn allowed_bind<'a>(policy: &'a Policy, bind: &str) -> Result<&'a str, Denial> {
    let mut parts = bind.splitn(3, ':'); // source, target, mode
    let (source, target, mode) = (
        parts.next().unwrap_or(""),
        parts.next().unwrap_or(""),
        parts.next(),
    );
    let Some(allowed) = policy
        .binds
        .iter()
        .find(|b| b.source == source && b.target == target)
    else {
        return deny(format!("bind of {source} on {target} is not in the policy"));
    };
    match (mode, allowed.read_only) {
        (Some("ro"), true) | (None | Some("rw"), false) => Ok(&allowed.target),
        _ => deny(format!(
            "bind on {target} must be {}",
            if allowed.read_only { "ro" } else { "rw" }
        )),
    }
}

fn labels(policy: &Policy, value: &Value) -> Result<(), Denial> {
    let labels = object(value, "Labels")?;
    for (key, value) in labels {
        text(value, "Labels")?;
        if key.starts_with("com.docker.") {
            return deny(format!("label {key} is reserved"));
        }
    }
    for (key, expected) in &policy.labels {
        require(
            labels.get(key).and_then(Value::as_str) == Some(expected),
            &format!("label {key} must be {expected}"),
        )?;
    }
    Ok(())
}

/// Only the policy's network, as docker-py writes it (`{name: null}`) or as
/// the API documents it (`{"EndpointsConfig": {name: {...}}}`).
fn networking(policy: &Policy, value: &Value) -> Result<(), Denial> {
    let config = object(value, "NetworkingConfig")?;
    let endpoints = match config.get("EndpointsConfig") {
        Some(endpoints) if config.len() == 1 => {
            object(endpoints, "NetworkingConfig.EndpointsConfig")?
        }
        _ => config,
    };
    for (network, endpoint) in endpoints {
        require(
            network == &policy.network,
            &format!("network {network} is not the environment's"),
        )?;
        require(
            endpoint.is_null() || endpoint.as_object().is_some_and(Map::is_empty),
            "endpoint settings are not allowed",
        )?;
    }
    Ok(())
}

/// Non-null fields; `null` is what docker-py sends for an unset field.
fn present(map: &Map<String, Value>) -> impl Iterator<Item = (&str, &Value)> {
    map.iter()
        .filter(|(_, v)| !v.is_null())
        .map(|(k, v)| (k.as_str(), v))
}

fn object<'a>(value: &'a Value, what: &str) -> Result<&'a Map<String, Value>, Denial> {
    value
        .as_object()
        .map_or_else(|| deny(format!("{what} must be an object")), Ok)
}

fn text<'a>(value: &'a Value, what: &str) -> Result<&'a str, Denial> {
    value
        .as_str()
        .map_or_else(|| deny(format!("{what} must be a string")), Ok)
}

fn strings<'a>(value: &'a Value, what: &str) -> Result<Vec<&'a str>, Denial> {
    let Some(items) = value.as_array() else {
        return deny(format!("{what} must be a list of strings"));
    };
    items.iter().map(|item| text(item, what)).collect()
}

fn boolean(value: &Value, what: &str) -> Result<(), Denial> {
    require(value.is_boolean(), &format!("{what} must be true or false"))
}

fn equal(value: &Value, expected: &str, what: &str) -> Result<(), Denial> {
    require(
        value.as_str() == Some(expected),
        &format!("{what} must be {expected}"),
    )
}

fn strings_equal(value: &Value, expected: &[String], what: &str) -> Result<(), Denial> {
    require(
        strings(value, what)? == expected,
        &format!("{what} must be {expected:?}"),
    )
}

fn limit(value: &Value, max: u64, what: &str) -> Result<(), Denial> {
    let ok = value.as_u64().is_some_and(|n| n > 0 && n <= max);
    require(
        ok,
        &format!("HostConfig.{what} must be between 1 and {max}"),
    )
}

fn require(ok: bool, reason: &str) -> Result<(), Denial> {
    if ok { Ok(()) } else { deny(reason) }
}
