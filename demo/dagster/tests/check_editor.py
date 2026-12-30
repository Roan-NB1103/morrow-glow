"""End-to-end checks of the SQL editor on a running stack (integration.sh):

    docker compose exec -T model-editor python3 -I - <check_editor.py

Runs in the model editor's container, which reaches both the editor and the
webserver that the Control Plane starts runs through, and holds the volume of
saved models. A person's whole path: run a query, save it, build it twice,
change it, delete it; and what is refused. Needs the pipeline's tables (one
successful run) and no run in progress. Prints TAP-style lines and removes the
models it saves; their tables stay, as for a person.
"""

import datetime
import json
import os
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

EDITOR = f"http://127.0.0.1:{os.environ.get('MG_MODEL_EDITOR_CONTAINER_PORT', '8091')}"  # config/defaults.env
OPS = (
    f"http://dagster-webserver-ops:{os.environ.get('MG_DAGSTER_WEBSERVER_CONTAINER_PORT', '3000')}/graphql"  # the same
)
MODELS = Path(os.environ["MG_USER_MODELS_DIR"])
# As the Control Plane calls them (crates/control-plane/src/runs.rs).
JOB = {"repositoryLocationName": "demo", "repositoryName": "__repository__", "jobName": "retail_daily"}
STATE_KEY = "DbtProjectComponent[dbt]"
REQUEST_SECONDS = 60
RUN_SECONDS = 300
POLL_SECONDS = 0.5
ENDED = ("SUCCESS", "FAILURE", "CANCELED")

# Names of this run: the tables of an earlier one stay.
PREFIX = f"mg_e2e_{int(time.time())}"
SALES, TOP, LATE, BROKEN, FILE = (f"{PREFIX}_{name}" for name in ("sales", "top", "late", "broken", "file"))
WRITTEN = f"""-- Revenue per store, as a person writes it: gold.fct_order_items
create or replace table gold.{SALES} as
with sales as (
    select store_id, sum(line_amount) as revenue from gold.fct_order_items group by store_id
)
select s.store_id, stores.store_name, s.revenue
from sales s join silver.stores using (store_id); -- end"""


def check(ok: bool, what: str, found: object = None) -> None:
    print(f"ok - {what}" if ok else f"not ok - {what} (found: {str(found)[:600]})", flush=True)


def call(method: str, path: str, sql: str | None = None) -> tuple[int, dict]:
    body = None if sql is None else json.dumps({"sql": sql}).encode()
    request = urllib.request.Request(EDITOR + path, body, method=method)
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_SECONDS) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def graphql(query: str, variables: dict | None = None) -> dict:
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    request = urllib.request.Request(OPS, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=REQUEST_SECONDS) as answer:
        return json.load(answer)["data"]


def rows(sql: str) -> list:
    status, answer = call("POST", "/query", sql)
    assert status == 200, answer  # HTTP OK
    return answer["rows"]


def refresh() -> dict[str, list[str]]:
    """Loads the saved models into Dagster -> each Gold asset with what it reads."""
    data = graphql(
        "mutation($l: String!, $k: String!) { refreshComponentState(locationName: $l, defsStateKey: $k) { __typename } }",
        {"l": JOB["repositoryLocationName"], "k": STATE_KEY},
    )
    assert data["refreshComponentState"]["__typename"] == "RefreshComponentStateSuccess", data
    nodes = graphql("{ assetNodes { assetKey { path } dependencyKeys { path } } }")["assetNodes"]
    return {
        node["assetKey"]["path"][-1]: sorted(".".join(key["path"]) for key in node["dependencyKeys"])
        for node in nodes
        if node["assetKey"]["path"][0] == "gold"
    }


def build(name: str | None, while_running: object = None) -> str:
    """Runs the pipeline, or one model of it, to its end -> its status."""
    selector = {**JOB, "assetSelection": [{"path": ["gold", name]}], "assetCheckSelection": []} if name else JOB
    tags = [{"key": "dagster/max_retries", "value": "0"}]
    launched = graphql(
        "mutation($p: ExecutionParams!) { launchRun(executionParams: $p) { __typename "
        "... on LaunchRunSuccess { run { runId } } ... on Error { message } } }",
        {"p": {"selector": selector, "executionMetadata": {"tags": tags}}},
    )["launchRun"]
    assert launched["__typename"] == "LaunchRunSuccess", launched
    end = time.monotonic() + RUN_SECONDS
    while time.monotonic() < end:
        run = graphql(
            "query($r: ID!) { runOrError(runId: $r) { ... on Run { status } } }", {"r": launched["run"]["runId"]}
        )["runOrError"]
        if run["status"] in ENDED:
            return run["status"]
        if while_running:
            while_running()
        time.sleep(POLL_SECONDS)
    return "TIMEOUT"


def refused(method: str, path: str, sql: str | None, status: int, code: str, *words: str) -> None:
    found = call(method, path, sql)
    ok = found[0] == status and found[1].get("code") == code and all(w in found[1]["detail"] for w in words)
    check(ok, f"refused: {method} {path} {(sql or '')[:70]!r}", found)


def queries() -> None:
    status, answer = call("POST", "/query", "select count(*) as n from fct_order_items ; -- how many")
    check(
        status == 200
        and set(answer) == {"columns", "rows", "truncated", "compiled_sql", "elapsed_ms"}
        and answer["rows"][0][0] > 0,
        "a query runs as it is written: a plain table name, a semicolon and a comment at the end",
        answer,
    )
    by_name = rows("select count(*) from lake.silver.stores")
    check(rows("select count(*) from {{ ref('stores') }}") == by_name, "ref() names the same table")
    refused("POST", "/query", WRITTEN, 422, "invalid_sql", "Save as model", f"gold.{SALES}")
    for sql in ("drop table gold.dim_store", "insert into gold.dim_store select 1", "create view v as select 1"):
        refused("POST", "/query", sql, 422, "invalid_sql", "only reads")
    refused("POST", "/query", "select * from read_text('/run/secrets/polaris_reader_secret')", 422, "invalid_sql")
    refused("POST", "/query", "select {{ env_var('HOME') }}", 422, "invalid_sql", "Line 1")


def save_refusals() -> None:
    path = f"/models/{SALES}"
    for sql, *words in (
        ("create table gold.other as select 1 as a", "other", SALES),
        (f"create table silver.{SALES} as select 1 as a", "tables of gold"),
        ("select * from gold.no_such_table", "not a table"),
        (f"select * from gold.{SALES}", "its own table"),
        ("select current_setting('threads') as a", "current_setting"),
        ("select * from query('select 1 as a')", "query()"),
        ("select content from read_text('/etc/hostname')", "read_text"),
        ("describe gold.dim_store", "DESCRIBE"),
        ('select 1 as "order"', "order"),
        ("select 1", "needs a name"),
        ("select [1] as a", "INTEGER[]"),
        ("select 1 as a, {{ var('x') }} as b", "Line 1"),
    ):
        refused("PUT", path, sql, 422, "invalid_sql", *words)
    refused("PUT", "/models/dim_store", "select 1 as a", 409, "model_name_taken")


def saved(name: str) -> dict:
    return next((m for m in call("GET", "/models")[1]["models"] if m["name"] == name), {})


def path_of_a_model() -> None:
    status, answer = call("PUT", f"/models/{SALES}", WRITTEN)
    reads = ["gold.fct_order_items", "silver.stores"]
    check(
        status == 200 and answer["depends_on"] == reads and '"lake"."gold"."fct_order_items"' in answer["compiled_sql"],
        "a create table ... as select is saved, with the tables it reads",
        answer,
    )
    listed = saved(SALES)
    check(
        listed == {"name": SALES, "custom": True, "sql": WRITTEN, "depends_on": reads, "problem": None},
        "the list gives the text as it was written",
        listed,
    )
    assets = refresh()
    check(assets.get(SALES) == reads, "Dagster shows the model with the same dependencies", assets.get(SALES))
    first = build(SALES)
    expected = rows(f"select * from (\n{answer['compiled_sql']}\n) order by store_id")
    table = f"select * from gold.{SALES} order by store_id"
    check(first == "SUCCESS" and rows(table) == expected, "built alone, its table holds the rows of the query", first)
    counts: list = []
    second = build(SALES, lambda: counts.append(rows(f"select count(*) from gold.{SALES}")[0][0]))
    check(second == "SUCCESS" and rows(table) == expected, "built again, no row is twice there", second)
    check(set(counts) == {len(expected)}, f"{len(counts)} reads during that build saw every row", counts)

    more = WRITTEN.replace(
        "s.revenue\n",
        "s.revenue, cast(1.25 as decimal(38, 2)) as rate, cast(7 as bigint) as visits,\n"
        "    timestamptz '2026-01-01 00:00:00+00' as seen_at\n",
    )
    status, answer = call("PUT", f"/models/{SALES}", more)
    previous = (MODELS / "previous" / f"{SALES}.sql").read_text(encoding="utf-8")
    check(status == 200 and previous == WRITTEN, "saved again with three more columns; the text before is kept", answer)
    refresh()
    status = build(SALES)
    columns = {c["name"]: c["type"] for c in call("POST", "/query", f"select * from gold.{SALES}")[1]["columns"]}
    check(
        status == "SUCCESS"
        and (columns.get("rate"), columns.get("visits"), columns.get("seen_at"))
        == ("DECIMAL(38,2)", "BIGINT", "TIMESTAMP WITH TIME ZONE"),
        "the new columns have the types of the query",
        (status, columns),
    )
    check([r[:3] for r in rows(table)] == expected, "and the other columns their rows")
    refused("PUT", f"/models/{SALES}", WRITTEN, 422, "invalid_sql", "another name")
    refused("PUT", f"/models/{SALES}", more.replace("7 as bigint", "7 as varchar"), 422, "invalid_sql", "another name")


def failing_build() -> None:
    """A model that works when it is saved and first built, and fails later."""
    fails_at = (
        datetime.datetime.now(datetime.UTC) + datetime.timedelta(seconds=50)
    ).isoformat()  # after the first build
    status, answer = call(
        "PUT",
        f"/models/{LATE}",
        f"select store_id, cast(case when now() > timestamptz '{fails_at}' then 'late' else '1' end as integer) as one "
        "from silver.stores",
    )
    check(status == 200, "a model that will fail later is saved", answer)
    refresh()
    first = build(LATE)
    before = rows(f"select * from gold.{LATE} order by all")
    while datetime.datetime.now(datetime.UTC).isoformat() < fails_at:
        time.sleep(POLL_SECONDS)
    second = build(LATE)
    after = rows(f"select * from gold.{LATE} order by all")
    check((first, second) == ("SUCCESS", "FAILURE"), "its first build succeeds, the next one fails", (first, second))
    check(bool(before) and after == before, "the table keeps its rows when a build fails", after)
    call("DELETE", f"/models/{LATE}")


def plant(name: str, model: str) -> None:
    """Saves a model, then puts a dbt model in its place that the editor would not write."""
    status, answer = call("PUT", f"/models/{name}", "select 1 as a")
    assert status == 200, answer  # HTTP OK
    (MODELS / "build" / f"{name}.sql").write_text(model, encoding="utf-8")


def closed_session() -> None:
    plant(FILE, "select cast(length(content) as integer) as a from read_text('/etc/hostname')")
    refresh()
    status = build(FILE)
    check(status == "FAILURE", "the pipeline builds saved models without access to local files", status)
    call("DELETE", f"/models/{FILE}")
    plant(FILE, "select 1 as a")
    refresh()
    status = build(FILE)
    check(status == "SUCCESS", "the same model without the file is built", status)
    call("DELETE", f"/models/{FILE}")


def models_together() -> None:
    top = f"select store_name, revenue from {SALES} order by revenue desc limit 3"
    status, answer = call("PUT", f"/models/{TOP}", top)
    check(status == 200 and answer["depends_on"] == [f"gold.{SALES}"], "a saved model reads another one", answer)
    refused("DELETE", f"/models/{SALES}", None, 409, "model_in_use", TOP)
    refused("PUT", f"/models/{SALES}", f"select * from gold.{TOP}", 422, "invalid_sql", "circle")
    # As after an upgrade that removed a model of the project.
    plant(BROKEN, "select * from {{ ref('removed') }}")
    status, answer = call("PUT", f"/models/{TOP}", top + " -- saved beside a broken model")
    check(status == 200, "a broken saved model does not stop another one's save", answer)
    check("gold.removed" in (saved(BROKEN).get("problem") or ""), "the list says why it is left out", saved(BROKEN))
    assets = refresh()
    check(BROKEN not in assets and {SALES, TOP} <= set(assets), "Dagster has the other saved models", sorted(assets))
    refused("PUT", f"/models/{LATE}", f"select * from gold.{BROKEN}", 422, "invalid_sql", "is not built")
    status = build(None)
    check(status == "SUCCESS", "a run of the whole pipeline builds the project's and the saved models", status)
    check(len(rows(f"select * from gold.{TOP}")) == 3, "in the order of their dependencies")  # the query's limit


def deletes() -> None:
    answers = [call("DELETE", f"/models/{name}") for name in (BROKEN, TOP, SALES)]
    check([status for status, _ in answers] == [200] * len(answers), "the models are deleted", answers)
    refused("DELETE", f"/models/{SALES}", None, 404, "model_not_found")
    assets = refresh()
    left = [name for name in assets if name.startswith(PREFIX)]
    check(not left and not list(MODELS.rglob("*.sql")), "neither Dagster nor the volume has them any more", left)
    check(bool(rows(f"select * from gold.{SALES}")), "their tables stay")


for part in (queries, save_refusals, path_of_a_model, failing_build, closed_session, models_together, deletes):
    try:
        part()
    except Exception:  # noqa: BLE001 - the next part still says something
        check(False, f"{part.__name__} ended with an error", traceback.format_exc())
