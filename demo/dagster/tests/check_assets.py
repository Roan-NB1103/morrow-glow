"""Checks of the Dagster asset graph and runs, through the webserver's GraphQL API.

Used by tests/integration.sh; standard library only. Prints TAP-style lines
("ok - ..." / "not ok - ...") for the checks.

    check_assets.py graph URL OUT              dump the asset graph as JSON
    check_assets.py compare MANIFEST GRAPH     graph equals what dbt's manifest declares
    check_assets.py wait URL RUN_ID [SECONDS [STATUS ...]]
                                               wait until the run ends (or reaches a STATUS); print its status
    check_assets.py run URL RUN_ID             the run materialized every model and passed every test
    check_assets.py queue URL RUN_A RUN_B      two runs launched at once ran one after the other
    check_assets.py failed URL RUN_ID          the run failed as the injected fault makes it: Silver only
    check_assets.py retry URL RUN_ID SECONDS   the daemon retried the failed run once: exactly the models it
                                               did not materialize and the checks that did not run
    check_assets.py progress URL RUN_ID SECONDS COUNT
                                               wait until the run has materialized COUNT models (or ended)
    check_assets.py killed URL RUN_ID SECONDS LIMIT
                                               the run was marked failed by run monitoring after LIMIT seconds
    check_assets.py exhausted URL RUN_ID RETRIES SECONDS QUIET
                                               a run whose fault stays is retried RETRIES times, then no more
    check_assets.py mutations URL              the read-only webserver refuses mutations in each request form
    check_assets.py schedules URL              the maintenance job's schedule runs, the pipeline's is stopped
"""

import json
import sys
import time
import urllib.parse
import urllib.request

GRAPH_QUERY = """{
  assetNodes {
    assetKey { path }
    groupName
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

RUN_FIELDS = """runId status creationTime startTime endTime tags { key value }
  assetSelection { path } assetCheckSelection { assetKey { path } name } assetMaterializations { assetKey { path } }"""

DETAIL_QUERY = "query($id: ID!) { runOrError(runId: $id) { __typename ... on Run { " + RUN_FIELDS + " } } }"

TAGGED_QUERY = (
    "query($filter: RunsFilter) { runsOrError(filter: $filter) { __typename ... on Runs { results { " + RUN_FIELDS + " } } } }"
)

TERMINAL = ("SUCCESS", "FAILURE", "CANCELED")

LOGS_QUERY = """query($id: ID!) {
  logsForRun(runId: $id) { __typename ... on EventConnection { events { __typename ... on MessageEvent { message } } } }
}"""

# The checks a run planned and the checks it ran (asset check evaluations), as "model:check".
CHECK_EVENTS_QUERY = """query($id: ID!) {
  logsForRun(runId: $id) { __typename ... on EventConnection { events { __typename
    ... on AssetCheckEvaluationPlannedEvent { assetKey { path } checkName }
    ... on AssetCheckEvaluationEvent { evaluation { assetKey { path } checkName } } } } }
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
    'mutation { launchRun(executionParams: {selector: {jobName: "refresh_warehouse", '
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
            "group": node["groupName"],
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
    """The asset graph that dbt's manifest implies, derived independently of dagster-dbt.

    dbt's sources are the Bronze tables, which the dlt ingestion materializes
    (src/mg_dagster/bronze.py): assets with no upstream asset.
    """
    keys = {}
    for unique_id, source in manifest["sources"].items():
        keys[unique_id] = key([source["source_name"], source["name"]])
    for unique_id, node in manifest["nodes"].items():
        if node["resource_type"] == "model":
            keys[unique_id] = key([node["config"].get("schema") or node["schema"], node["alias"]])
    assets = {}
    for unique_id, asset in keys.items():
        node = manifest["nodes"].get(unique_id)
        is_model = node is not None
        assets[asset] = {
            # One group per layer, named as the layer: bronze, silver, gold.
            "group": asset.split("/")[0],
            "executable": True,
            "materializable": True,
            "deps": sorted(keys[dep] for dep in node["depends_on"]["nodes"]) if is_model else [],
            "checks": [],
        }
    project = manifest["metadata"]["project_name"]
    for node in manifest["nodes"].values():
        if node["resource_type"] != "test":
            continue
        parents = node["depends_on"]["nodes"]
        if not parents:
            # dagster-dbt looks for a node's checks among the tests that depend
            # on it, so a test without a parent is no check, whatever its meta.
            sys.exit(f"error: test {node['unique_id']} depends on nothing, so it is no asset check")
        # dagster-dbt's documented rule: a generic test belongs to the node it is
        # attached to, a singular test to its only parent; a singular test with
        # another number of parents names its asset in meta.dagster.ref, as dbt's
        # ref() would. Source tests are checks too (enable_source_tests_as_checks
        # in src/mg_dagster/defs/dbt/defs.yaml).
        target = node.get("attached_node") or (parents[0] if len(parents) == 1 else None)
        ref = ((node.get("config") or {}).get("meta") or node.get("meta") or {}).get("dagster", {}).get("ref")
        if ref:
            named = (ref["name"], ref.get("package") or project, ref.get("version"))
            target = next(
                (
                    unique_id
                    for unique_id, other in manifest["nodes"].items()
                    if (other["name"], other["package_name"], other.get("version")) == named
                ),
                None,
            )
        if target is None:
            sys.exit(f"error: test {node['unique_id']} has no single model to attach to (meta.dagster.ref)")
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
    sources = sum(1 for name in expected if name.startswith("bronze/"))
    models = len(expected) - sources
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
        "models (dbt) and Bronze tables (the dlt ingestion) are materializable assets; none is external",
    )
    groups = sorted({asset["group"] for asset in expected.values()})
    report(
        all(actual[name]["group"] == expected[name]["group"] for name in common),
        f"each asset is in the group of its layer ({', '.join(groups)})",
    )
    for name in common:
        if actual[name]["group"] != expected[name]["group"]:
            print(f"#   {name}: group {actual[name]['group']}, expected {expected[name]['group']}")
    report(
        all(actual[name]["checks"] == expected[name]["checks"] for name in common),
        f"each of the manifest's {tests} tests is an asset check on the model it tests",
    )
    for name in common:
        if actual[name]["checks"] != expected[name]["checks"]:
            served = {json.dumps(check) for check in actual[name]["checks"]}
            declared = {json.dumps(check) for check in expected[name]["checks"]}
            print(f"#   {name}: checks differ")
            print(f"#     only served: {sorted(served - declared)}; only declared: {sorted(declared - served)}")


SCHEDULES_QUERY = """{ schedulesOrError(repositorySelector: {repositoryLocationName: "demo", repositoryName: "__repository__"}) {
  ... on Schedules { results { name cronSchedule executionTimezone pipelineName scheduleState { status } } } } }"""


def schedules(url):
    found = {s["name"]: s for s in post(url, SCHEDULES_QUERY)["schedulesOrError"].get("results", [])}
    for name, job, cron, status in (
        ("retail_daily_schedule", "retail_daily", "0 6 * * *", "STOPPED"),
        ("run_history_maintenance_daily", "run_history_maintenance", "30 5 * * *", "RUNNING"),
    ):
        s = found.get(name) or {}
        report(
            (s.get("pipelineName"), s.get("cronSchedule"), s.get("executionTimezone"), (s.get("scheduleState") or {}).get("status"))
            == (job, cron, "UTC", status),
            f"schedule {name} starts {job} at {cron} UTC and is {status} ({s.get('cronSchedule')}, "
            f"{(s.get('scheduleState') or {}).get('status')})",
        )


def run_status(url, run_id):
    return post(url, RUN_QUERY, {"id": run_id})["runOrError"]


def wait(url, run_id, seconds, statuses=TERMINAL):
    deadline = time.monotonic() + seconds
    while True:
        status = run_status(url, run_id)
        if status.get("status") in statuses or time.monotonic() > deadline:
            print(json.dumps(status))
            return
        time.sleep(1)


ERRORS_QUERY = """query Errors($runId: ID!) { logsForRun(runId: $runId, limit: 1000) {
  ... on EventConnection { events { __typename
    ... on MessageEvent { message stepKey }
    ... on ErrorEvent { error { message } } } } } }"""


def errors(url, run_id):
    """The run's failure events, as '# ' lines for the test log."""
    events = post(url, ERRORS_QUERY, {"runId": run_id})["logsForRun"].get("events") or []
    for event in events:
        if event["__typename"] in ("ExecutionStepFailureEvent", "RunFailureEvent", "EngineEvent") and (
            event.get("error") or event["__typename"] != "EngineEvent"
        ):
            message = ((event.get("error") or {}).get("message") or event.get("message") or "").strip()
            for line in [f"{event['__typename']} {event.get('stepKey') or ''}"] + message.splitlines()[:12]:
                print(f"#   {line}")


def run(url, run_id):
    status = run_status(url, run_id)
    stats = status.get("stats") or {}
    seconds = (status.get("endTime") or 0) - (status.get("startTime") or 0)
    succeeded = status.get("status") == "SUCCESS" and stats.get("stepsFailed") == 0
    report(succeeded, f"run {run_id} succeeded in {seconds:.0f} s ({status.get('status')})")
    if not succeeded:
        errors(url, run_id)
    nodes = post(url, LATEST_QUERY)["assetNodes"]
    models = [node for node in nodes if node["isMaterializable"]]
    bronze = [node for node in models if node["assetKey"]["path"][0] == "bronze"]
    by_run = [node for node in models if [m["runId"] for m in node["assetMaterializations"]] == [run_id]]
    report(
        len(by_run) == len(models) == stats.get("materializations"),
        f"the latest materialization of each of the {len(models)} assets ({len(bronze)} Bronze tables, "
        f"{len(models) - len(bronze)} models) is from this run",
    )
    executions = [
        check["executionForLatestMaterialization"] for node in nodes for check in node["assetChecksOrError"].get("checks", [])
    ]
    passed = [e for e in executions if e and e["runId"] == run_id and e["status"] == "SUCCEEDED"]
    report(
        len(passed) == len(executions),
        f"all {len(executions)} asset checks (dbt tests) ran in this run and passed ({len(passed)})",
    )


def summary(run):
    """The fields of a run that the checks below use."""
    return {
        "id": run["runId"],
        "status": run["status"],
        "created": run["creationTime"],
        "start": run["startTime"] or 0,
        "end": run["endTime"] or 0,
        "tags": {tag["key"]: tag["value"] for tag in run["tags"]},
        "selection": sorted(key(asset["path"]) for asset in run["assetSelection"] or []),
        "materialized": sorted({key(m["assetKey"]["path"]) for m in run["assetMaterializations"]}),
        "checks": sorted(f"{key(c['assetKey']['path'])}:{c['name']}" for c in run["assetCheckSelection"] or []),
    }


def detail(url, run_id):
    return summary(post(url, DETAIL_QUERY, {"id": run_id})["runOrError"])


def settled(url, run_id, seconds=30):
    """The run, once Dagster has finished recording its failure.

    Dagster 1.13.33 records a failed run in two writes: first the status, then the tag
    dagster/will_retry (DagsterInstance.handle_new_event), so a reader can see FAILURE without
    the tag. Wait up to SECONDS for the tag.
    """
    deadline = time.monotonic() + seconds
    while True:
        run = detail(url, run_id)
        if run["status"] != "FAILURE" or "dagster/will_retry" in run["tags"] or time.monotonic() > deadline:
            return run
        time.sleep(0.5)


def tagged(url, tag, value):
    """Runs with the tag, oldest first."""
    result = post(url, TAGGED_QUERY, {"filter": {"tags": [{"key": tag, "value": value}]}})["runsOrError"]
    return sorted((summary(run) for run in result["results"]), key=lambda run: run["created"])


def models(url):
    return sorted(key(node["assetKey"]["path"]) for node in post(url, GRAPH_QUERY)["assetNodes"] if node["isMaterializable"])


def queue(url, first, second):
    """Two runs launched at once: the run queue (max_concurrent_runs 1) ran them one after the other."""
    runs = [detail(url, first), detail(url, second)]
    report(all(run["status"] == "SUCCESS" for run in runs), "both runs launched at once succeeded")
    earlier, later = sorted(runs, key=lambda run: run["start"])
    report(
        later["created"] < earlier["end"] <= later["start"],
        f"the queue ran them one after the other: the second was submitted {earlier['end'] - later['created']:.0f} s "
        f"before the first ended and started {later['start'] - earlier['end']:.1f} s after it ended",
    )


def failed(url, run_id):
    """The run that met the injected fault (Polaris refuses the writer's Gold commits)."""
    run = settled(url, run_id)
    names = models(url)
    bronze = [name for name in names if name.startswith("bronze/")]
    silver = [name for name in names if name.startswith("silver/")]
    gold = [name for name in names if name.startswith("gold/")]
    reason = run["tags"].get("dagster/failure_reason")
    report(
        run["status"] == "FAILURE" and reason == "STEP_FAILURE",
        f"run {run_id} failed on a step ({run['status']}, dagster/failure_reason {reason})",
    )
    report(
        run["materialized"] == sorted(bronze + silver) and not set(run["materialized"]) & set(gold),
        f"it materialized the {len(bronze)} Bronze tables and the {len(silver)} Silver models, "
        f"none of the {len(gold)} Gold models",
    )
    report(
        run["tags"].get("dagster/will_retry") == "true" and run["tags"].get("dagster/retry_strategy") == "FROM_ASSET_FAILURE",
        "it is marked for a retry (dagster/will_retry true) of the assets it did not materialize (FROM_ASSET_FAILURE)",
    )


def retry(url, parent_id, seconds):
    """The daemon retried the failed run once, with what the failed run did not finish.

    With the FROM_ASSET_FAILURE strategy, Dagster 1.13.33 re-runs a model that the failed run did not
    materialize or whose blocking check failed, and every check that did not run, on its own if its
    model was materialized (upstream source: get_keys_to_reexecute). No check fails in these tests,
    so the retry selects exactly the models that the failed run did not materialize.
    """
    deadline = time.monotonic() + seconds
    started = time.monotonic()
    while True:
        children = tagged(url, "dagster/parent_run_id", parent_id)
        if (children and children[0]["status"] in TERMINAL) or time.monotonic() > deadline:
            break
        time.sleep(1)
    report(
        len(children) == 1,
        f"the daemon launched {len(children)} retry of the failed run, ended {time.monotonic() - started:.0f} s later",
    )
    if not children:
        return
    child = children[0]
    parent = detail(url, parent_id)
    missed = sorted(set(models(url)) - set(parent["materialized"]))
    tags = child["tags"]
    report(
        tags.get("dagster/parent_run_id") == parent_id
        and tags.get("dagster/root_run_id") == parent_id
        and tags.get("dagster/retry_number") == "1",
        "the retry names the failed run as parent and root, retry number 1",
    )
    report(
        child["selection"] == missed,
        f"the retry selects exactly the {len(missed)} models that the failed run did not materialize",
    )
    # The checks: those of the models the retry re-runs, and those that the failed run planned but did
    # not run, also for models it did materialize. Dagster runs the latter on their own, without
    # re-running their model (seen when the run's process is killed between a model and its tests).
    nodes = post(url, LATEST_QUERY)["assetNodes"]
    checks_of = {
        key(node["assetKey"]["path"]): [check["name"] for check in node["assetChecksOrError"].get("checks", [])]
        for node in nodes
        if node["isMaterializable"]
    }
    events = post(url, CHECK_EVENTS_QUERY, {"id": parent_id})["logsForRun"].get("events", [])
    planned = {
        f"{key(e['assetKey']['path'])}:{e['checkName']}" for e in events if e["__typename"] == "AssetCheckEvaluationPlannedEvent"
    }
    evaluated = {
        f"{key(e['evaluation']['assetKey']['path'])}:{e['evaluation']['checkName']}"
        for e in events
        if e["__typename"] == "AssetCheckEvaluationEvent"
    }
    of_models = {f"{name}:{check}" for name in child["selection"] for check in checks_of.get(name, [])}
    left = (planned - evaluated) - of_models
    report(
        set(child["checks"]) == of_models | left,
        f"the retry runs the {len(of_models)} checks of those models and the {len(left)} checks of other models "
        "that the failed run planned but did not run, and no other",
    )
    report(
        child["status"] == "SUCCESS" and child["materialized"] == child["selection"],
        f"retry {child['id']} succeeded and materialized the {len(child['selection'])} models it selected and no other",
    )
    # Each model's latest materialization comes from the run that materialized it last, and each
    # check's latest execution from the run that ran it last; every check passed.
    wrong = []
    for node in nodes:
        if not node["isMaterializable"]:
            continue
        name = key(node["assetKey"]["path"])
        expected = child["id"] if name in child["materialized"] else parent_id
        if [m["runId"] for m in node["assetMaterializations"]] != [expected]:
            wrong.append(name)
        for check in node["assetChecksOrError"].get("checks", []):
            ran = child["id"] if f"{name}:{check['name']}" in child["checks"] else parent_id
            execution = check["executionForLatestMaterialization"] or {}
            if (execution.get("runId"), execution.get("status")) != (ran, "SUCCEEDED"):
                wrong.append(f"{name}:{check['name']}")
    report(
        not wrong,
        "every model's latest materialization is from the run that materialized it last, every check's latest "
        "result from the run that ran it last, and every check passed",
    )
    for item in wrong[:10]:
        print(f"#   not as expected: {item}")


def progress(url, run_id, seconds, count):
    """Wait until the run has materialized COUNT models or has ended; print its status and count."""
    deadline = time.monotonic() + seconds
    while True:
        run = detail(url, run_id)
        if len(run["materialized"]) >= count or run["status"] in TERMINAL or time.monotonic() > deadline:
            print(json.dumps({"status": run["status"], "materialized": len(run["materialized"])}))
            return
        time.sleep(0.5)


def killed(url, run_id, seconds, limit):
    """The run whose process died was marked failed by run monitoring once it exceeded LIMIT seconds."""
    deadline = time.monotonic() + seconds
    while True:
        run = detail(url, run_id)
        if run["status"] in TERMINAL or time.monotonic() > deadline:
            break
        time.sleep(2)
    run = settled(url, run_id)
    events = post(url, LOGS_QUERY, {"id": run_id})["logsForRun"].get("events", [])
    messages = [event.get("message") or "" for event in events]
    timed_out = any("maximum runtime" in message for message in messages)
    report(
        run["status"] == "FAILURE" and timed_out and run["end"] - run["start"] >= limit,
        f"run monitoring marked the run failed {run['end'] - run['start']:.0f} s after it started "
        f"(limit {limit:.0f} s; its log says it exceeded the maximum runtime)",
    )
    total = len(models(url))
    report(
        len(run["materialized"]) < total,
        f"the run had materialized {len(run['materialized'])} of the {total} models when its process died",
    )
    report(
        run["tags"].get("dagster/will_retry") == "true",
        "it is marked for a retry (dagster/will_retry true)",
    )


def exhausted(url, root_id, retries, seconds, quiet):
    """A fault that stays: the run and each retry fail; after RETRIES retries the daemon stops."""
    deadline = time.monotonic() + seconds
    while True:
        chain = [detail(url, root_id)] + tagged(url, "dagster/root_run_id", root_id)
        if (len(chain) > retries and all(run["status"] in TERMINAL for run in chain)) or time.monotonic() > deadline:
            break
        time.sleep(1)
    time.sleep(quiet)
    chain = [detail(url, root_id)] + tagged(url, "dagster/root_run_id", root_id)
    report(
        all(run["status"] == "FAILURE" for run in chain),
        f"with the fault in place, the run and its retries all failed ({len(chain)} runs)",
    )
    linked = all(
        run["tags"].get("dagster/parent_run_id") == previous["id"] and run["tags"].get("dagster/retry_number") == str(number)
        for number, (previous, run) in enumerate(zip(chain, chain[1:], strict=False), start=1)
    )
    report(
        len(chain) == retries + 1 and linked and chain[-1]["tags"].get("dagster/will_retry") == "false",
        f"the daemon retried {len(chain) - 1} times (max_retries {retries}), each retry the child of the one before; "
        f"the last is marked dagster/will_retry false and no further retry came within {quiet:.0f} s",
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
        wait(args[0], args[1], float(args[2]) if len(args) > 2 else 600, tuple(args[3:]) or TERMINAL)
    elif command == "run":
        run(*args)
    elif command == "queue":
        queue(*args)
    elif command == "failed":
        failed(*args)
    elif command == "retry":
        retry(args[0], args[1], float(args[2]))
    elif command == "progress":
        progress(args[0], args[1], float(args[2]), int(args[3]))
    elif command == "killed":
        killed(args[0], args[1], float(args[2]), float(args[3]))
    elif command == "exhausted":
        exhausted(args[0], args[1], int(args[2]), float(args[3]), float(args[4]))
    elif command == "mutations":
        mutations(*args)
    elif command == "schedules":
        schedules(*args)
    else:
        sys.exit(__doc__)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
