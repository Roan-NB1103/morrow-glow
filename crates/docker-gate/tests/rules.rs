//! The filter's rules against the requests docker-py really sends, and
//! against each way a create could widen what a container reaches.

use morrow_glow_docker_gate::{Policy, Route, check_create, route};
use serde_json::{Value, json};

fn policy() -> Policy {
    serde_json::from_str(include_str!("fixtures/policy-prod.json")).expect("policy fixture")
}

fn recorded() -> Vec<Value> {
    serde_json::from_str(include_str!("fixtures/docker-py-7.2.0-launcher.json"))
        .expect("request fixture")
}

/// The recorded create body.
fn create_body() -> Value {
    let create = recorded().into_iter().find(|r| {
        r["path"]
            .as_str()
            .is_some_and(|p| p.contains("/containers/create"))
    });
    create.expect("a create in the fixture")["body"].clone()
}

/// The create body after `change`, which must be refused with a reason that
/// contains `reason`.
fn refused(change: impl FnOnce(&mut Value), reason: &str) {
    let mut body = create_body();
    change(&mut body);
    let denial = check_create(&policy(), &body).expect_err("must be refused");
    assert!(
        denial.0.contains(reason),
        "reason {:?} lacks {reason:?}",
        denial.0
    );
}

#[test]
fn every_recorded_launcher_call_is_allowed() {
    for request in recorded() {
        let (method, path) = (
            request["method"].as_str().unwrap(),
            request["path"].as_str().unwrap(),
        );
        let found = route(method, path).unwrap_or_else(|d| panic!("{method} {path}: {d}"));
        if found == Route::Create {
            check_create(&policy(), &request["body"]).expect("recorded create allowed");
        }
    }
}

#[test]
fn calls_the_launchers_do_not_need_are_refused() {
    for (method, path) in [
        ("POST", "/v1.45/images/create?fromImage=alpine"), // pull: images stay local
        ("POST", "/v1.45/containers/c0ffee/exec"),
        ("POST", "/v1.45/containers/c0ffee/attach"),
        ("PUT", "/v1.45/containers/c0ffee/archive?path=/"),
        ("POST", "/v1.45/volumes/create"),
        ("POST", "/v1.45/networks/create"),
        ("GET", "/v1.45/containers/json"),
        ("POST", "/v1.45/build"),
        ("GET", "/v1.45/info"),
    ] {
        assert!(
            route(method, path).is_err(),
            "{method} {path} must be refused"
        );
    }
}

#[test]
fn routes_check_ids_and_query_parameters() {
    assert_eq!(
        route("GET", "/_ping"),
        Ok(Route::Ping),
        "version prefix is optional"
    );
    assert!(route("POST", "/v1.45/containers/c0ffee/stop?t=10").is_ok());
    assert!(
        route("POST", "/v1.45/containers/c0ffee/stop?signal=KILL").is_err(),
        "unknown parameter"
    );
    assert!(
        route("POST", "/v1.45/containers/create?name=a%2Fb").is_err(),
        "encoded name"
    );
    assert!(
        route("GET", "/v1.45/containers/../json").is_err(),
        "dot segment"
    );
    assert!(
        route("GET", "/v1.45/containers/c0ffee/json/").is_err(),
        "trailing slash"
    );
}

#[test]
fn host_mounts_and_other_environments_are_refused() {
    refused(
        |b| b["HostConfig"]["Binds"] = json!(["/:/host:rw"]),
        "not in the policy",
    );
    refused(
        |b| b["HostConfig"]["Binds"] = json!(["/var/run/docker.sock:/var/run/docker.sock"]),
        "not in the policy",
    );
    refused(
        |b| {
            b["HostConfig"]["Binds"] = json!([
                "/srv/mg/secrets/dev/polaris_writer_secret:/run/secrets/polaris_writer_secret:ro"
            ])
        },
        "not in the policy",
    );
    refused(
        |b| {
            b["HostConfig"]["Binds"] = json!([
                "/srv/mg/secrets/prod/polaris_writer_secret:/run/secrets/polaris_writer_secret:rw"
            ])
        },
        "must be ro",
    );
    refused(
        |b| b["HostConfig"]["Mounts"] = json!([{"Type": "bind", "Source": "/", "Target": "/host"}]),
        "Mounts",
    );
    refused(|b| b["Volumes"]["/scratch"] = json!({}), "not a mount");
}

#[test]
fn privilege_and_escape_settings_are_refused() {
    refused(
        |b| b["HostConfig"]["Privileged"] = json!(true),
        "Privileged",
    );
    refused(|b| b["User"] = json!("0:0"), "User");
    refused(
        |b| drop(b.as_object_mut().unwrap().remove("User")),
        "User is required",
    );
    refused(
        |b| b["HostConfig"]["CapAdd"] = json!(["SYS_ADMIN"]),
        "CapAdd",
    );
    refused(
        |b| b["HostConfig"]["CapDrop"] = json!(["NET_RAW"]),
        "CapDrop",
    );
    refused(
        |b| b["HostConfig"]["SecurityOpt"] = json!(["no-new-privileges", "seccomp=unconfined"]),
        "only",
    );
    refused(|b| b["HostConfig"]["PidMode"] = json!("host"), "PidMode");
    refused(
        |b| b["HostConfig"]["Devices"] = json!([{"PathOnHost": "/dev/sda"}]),
        "Devices",
    );
    refused(
        |b| b["HostConfig"]["MaskedPaths"] = json!([]),
        "MaskedPaths",
    );
    refused(|b| b["HostConfig"]["GroupAdd"] = json!(["0"]), "GroupAdd");
    refused(|b| b["Image"] = json!("alpine:latest"), "Image");
    refused(|b| b["Entrypoint"] = json!(["/bin/sh"]), "Entrypoint");
    refused(
        |b| b["Labels"]["morrow-glow.environment"] = json!("dev"),
        "label",
    );
}

#[test]
fn execution_inside_the_container_is_confined() {
    refused(
        |b| b["HostConfig"]["ReadonlyRootfs"] = json!(false),
        "ReadonlyRootfs",
    );
    refused(
        |b| b["HostConfig"]["ReadonlyRootfs"] = Value::Null,
        "read-only root",
    );
    refused(
        |b| b["HostConfig"]["Tmpfs"]["/tmp"] = json!("size=512m,nosuid"),
        "noexec",
    );
    refused(
        |b| b["HostConfig"]["Tmpfs"]["/home"] = json!("noexec,nosuid"),
        "not in the policy",
    );
    refused(
        |b| b["HostConfig"]["NetworkMode"] = json!("host"),
        "NetworkMode",
    );
    refused(
        |b| b["NetworkingConfig"] = json!({"bridge": null}),
        "network bridge",
    );
    refused(
        |b| b["ExposedPorts"] = json!({"8080/tcp": {}}),
        "ExposedPorts",
    );
    refused(|b| b["HostConfig"]["Memory"] = Value::Null, "memory limit");
    refused(
        |b| b["HostConfig"]["Memory"] = json!(8_589_934_592_u64),
        "Memory",
    ); // 8 GiB, over the fixture's 4 GiB
    refused(|b| b["HostConfig"]["MemorySwap"] = json!(-1), "no swap");
    refused(
        |b| b["HostConfig"]["PidsLimit"] = Value::Null,
        "process limit",
    );
    refused(|b| b["HostConfig"]["PidsLimit"] = json!(-1), "PidsLimit");
}

#[test]
fn null_fields_count_as_unset() {
    let mut body = create_body();
    body["HostConfig"]["Devices"] = Value::Null;
    body["MacAddress"] = Value::Null;
    check_create(&policy(), &body).expect("null fields are unset");
}
