"""Checks of the Dagster asset graph and runs, through the webserver's GraphQL API.

Used by tests/integration.sh; standard library only. Prints TAP-style lines
("ok - ..." / "not ok - ...") for the checks.

    check_assets.py graph URL OUT              dump the asset graph as JSON
    check_assets.py compare MANIFEST GRAPH     graph equals what dbt's manifest declares
    check_assets.py wait URL RUN_ID [SECONDS]  wait until the run ends; print its status
    check_assets.py run URL RUN_ID             the run materialized every model and passed every test
    check_assets.py mutations URL              the read-only webserver refuses mutations in each request form
"""

import json
import sys
import time
import urllib.parse
import urllib.request

GRAPH_QUERY = """{
  assetNodes {
    assetKey { path }
    isExecutable
    isMaterializable
    dependencyKeys { path }
    assetChecksOrError { ... on AssetChecks { checks { name additionalAssetKeys { path } } } }
  }
}"""

RUN_QUERY = """query($id: ID!) {
  runOrError(runId: $id) {
    __typename
    ... on Run {
      status
      startTime
      endTime
      stats { ... on RunStatsSnapshot { stepsSucceeded stepsFailed materializations } }
    }
  }
}"""

LATEST_QUERY = """{
  assetNodes {
    assetKey { path }
    isMaterializable
    assetMaterializations(limit: 1) { runId }
    assetChecksOrError {
      ... on AssetChecks { checks { name executionForLatestMaterialization { runId status } } }
    }
  }
}"""

# A mutation that would launch a run of every asset if it were accepted.
LAUNCH = (
    'mutation { launchRun(executionParams: {selector: {jobName: "__ASSET_JOB", '
    'repositoryName: "__repository__", repositoryLocationName: "demo"}}) { __typename } }'
)

failures = 0


def report(passed, text):
    global failures
    print(f"{'ok' if passed else 'not ok'} - {text}")
    if not passed:
        failures += 1


def post(url, query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.load(response)
    if result.get("errors"):
        sys.exit(f"error: GraphQL errors: {result['errors']}")
    return result["data"]


def key(path):
    return "/".join(path)


def graph(url, out):
    nodes = post(url, GRAPH_QUERY)["assetNodes"]
    assets = {}
    for node in nodes:
        checks = node["assetChecksOrError"].get("checks", [])
        assets[key(node["assetKey"]["path"])] = {
            "executable": node["isExecutable"],
            "materializable": node["isMaterializable"],
            "deps": sorted(key(dep["path"]) for dep in node["dependencyKeys"]),
            "checks": sorted(
                [check["name"], sorted(key(extra["path"]) for extra in check["additionalAssetKeys"])] for check in checks
            ),
        }
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(assets, handle, indent=1, sort_keys=True)


def expected_from_manifest(manifest):
    """The asset graph that dbt's manifest implies, derived independently of dagster-dbt."""
    keys = {}
    for unique_id, source in manifest["sources"].items():
        keys[unique_id] = key([source["source_name"], source["name"]])
    for unique_id, node in manifest["nodes"].items():
        if node["resource_type"] == "model":
            keys[unique_id] = key([node["config"].get("schema") or node["schema"], node["name"]])
    assets = {}
    for unique_id, asset in keys.items():
        node = manifest["nodes"].get(unique_id)
        is_model = node is not None
        assets[asset] = {
            "executable": is_model,
            "materializable": is_model,
            "deps": sorted(keys[dep] for dep in node["depends_on"]["nodes"]) if is_model else [],
            "checks": [],
        }
    for node in manifest["nodes"].values():
        if node["resource_type"] != "test":
            continue
        parents = node["depends_on"]["nodes"]
        target = node.get("attached_node") or (parents[0] if len(parents) == 1 else None)
        if target is None:
            sys.exit(f"error: test {node['unique_id']} has no single model to attach to")
        others = sorted(keys[parent] for parent in parents if parent != target)
        assets[keys[target]]["checks"].append([node["name"], others])
    for asset in assets.values():
        asset["checks"].sort()
    return assets


def compare(manifest_path, graph_path):
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    with open(graph_path, encoding="utf-8") as handle:
        actual = json.load(handle)
    expected = expected_from_manifest(manifest)
    models = sum(1 for asset in expected.values() if asset["materializable"])
    sources = len(expected) - models
    tests = sum(len(asset["checks"]) for asset in expected.values())
    report(
        sorted(actual) == sorted(expected),
        f"the webserver shows {len(actual)} assets; the manifest declares {models} models and {sources} sources",
    )
    for name in sorted(set(actual) ^ set(expected)):
        print(f"#   only in {'the webserver' if name in actual else 'the manifest'}: {name}")
    common = sorted(set(actual) & set(expected))
    edges = [(name, dep) for name in common for dep in actual[name]["deps"]]
    report(
        all(actual[name]["deps"] == expected[name]["deps"] for name in common),
        f"every dependency edge ({len(edges)}) is one that the manifest declares, and none is missing",
    )
    for name in common:
        if actual[name]["deps"] != expected[name]["deps"]:
            print(f"#   {name}: webserver {actual[name]['deps']}, manifest {expected[name]['deps']}")
    report(
        all(
            (actual[name]["executable"], actual[name]["materializable"])
            == (expected[name]["executable"], expected[name]["materializable"])
            for name in common
        ),
        "models are materializable assets; Bronze sources are external assets that Dagster does not run",
    )
    report(
        all(actual[name]["checks"] == expected[name]["checks"] for name in common),
        f"each of the manifest's {tests} tests is an asset check on the model it tests",
    )
    for name in common:
        if actual[name]["checks"] != expected[name]["checks"]:
            print(f"#   {name}: checks differ")


def run_status(url, run_id):
    return post(url, RUN_QUERY, {"id": run_id})["runOrError"]


def wait(url, run_id, seconds):
    deadline = time.monotonic() + seconds
    while True:
        status = run_status(url, run_id)
        if status.get("status") in ("SUCCESS", "FAILURE", "CANCELED") or time.monotonic() > deadline:
            print(json.dumps(status))
            return
        time.sleep(2)


def run(url, run_id):
    status = run_status(url, run_id)
    stats = status.get("stats") or {}
    seconds = (status.get("endTime") or 0) - (status.get("startTime") or 0)
    report(
        status.get("status") == "SUCCESS" and stats.get("stepsFailed") == 0,
        f"run {run_id} succeeded in {seconds:.0f} s",
    )
    nodes = post(url, LATEST_QUERY)["assetNodes"]
    models = [node for node in nodes if node["isMaterializable"]]
    by_run = [node for node in models if [m["runId"] for m in node["assetMaterializations"]] == [run_id]]
    report(
        len(by_run) == len(models) == stats.get("materializations"),
        f"the latest materialization of each of the {len(models)} models is from this run",
    )
    executions = [
        check["executionForLatestMaterialization"] for node in nodes for check in node["assetChecksOrError"].get("checks", [])
    ]
    passed = [e for e in executions if e and e["runId"] == run_id and e["status"] == "SUCCEEDED"]
    report(
        len(passed) == len(executions),
        f"all {len(executions)} asset checks (dbt tests) ran in this run and passed ({len(passed)})",
    )


def mutations(url):
    """The read-only webserver refuses the launch mutation in each request form it parses."""
    encoded = urllib.parse.quote(LAUNCH)
    attempts = {
        "POST with JSON": urllib.request.Request(
            url, data=json.dumps({"query": LAUNCH}).encode(), headers={"Content-Type": "application/json"}
        ),
        "POST with application/graphql": urllib.request.Request(
            url, data=LAUNCH.encode(), headers={"Content-Type": "application/graphql"}
        ),
        "GET": urllib.request.Request(f"{url}?query={encoded}"),
        "form POST": urllib.request.Request(
            f"{url}?query={encoded}",
            data=b"x=1",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        ),
    }
    for name, request in attempts.items():
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.load(response)
        typename = ((result.get("data") or {}).get("launchRun") or {}).get("__typename")
        report(typename == "UnauthorizedError", f"the webserver refuses to launch a run ({name}): {typename}")


def main(argv):
    command, args = argv[1], argv[2:]
    if command == "graph":
        graph(*args)
    elif command == "compare":
        compare(*args)
    elif command == "wait":
        wait(args[0], args[1], float(args[2]) if len(args) > 2 else 600)
    elif command == "run":
        run(*args)
    elif command == "mutations":
        mutations(*args)
    else:
        sys.exit(__doc__)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
