"""End-to-end checks of the SQL editor on a running stack (integration.sh):

    docker compose exec -T model-editor python3 -I - [writes] <check_editor.py

Runs in the model editor's container, which reaches both the editor and the
webserver that the Control Plane starts runs through, and holds the volume of
saved models. A person's whole path: run a query, save it, build it twice,
change it, delete it; and what is refused. Needs the pipeline's tables (one
successful run) and no run in progress. Prints TAP-style lines and removes the
models it saves; their tables stay, as for a person.

writes: only the queries that try to write to the object store; integration.sh
counts the objects before and after.
"""

import datetime
import json
import os
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

EDITOR = f"http://127.0.0.1:{os.environ.get('MG_MODEL_EDITOR_CONTAINER_PORT', '8091')}"  # config/defaults.env
OPS = f"http://dagster-webserver-ops:{os.environ.get('MG_DAGSTER_WEBSERVER_CONTAINER_PORT', '3000')}/graphql"  # the same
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
SALES, TOP, LATE, BROKEN, FILE, BIG, TWIN, LINES = (
    f"{PREFIX}_{name}" for name in ("sales", "top", "late", "broken", "file", "big", "twin", "lines")
)
SOLD, EACH = f"{PREFIX}_sold", f"{PREFIX}_each"  # metrics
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
    """Loads the saved models into Dagster -> each Silver and Gold asset with what it reads."""
    data = graphql(
        "mutation($l: String!, $k: String!) { refreshComponentState(locationName: $l, defsStateKey: $k) { __typename } }",
        {"l": JOB["repositoryLocationName"], "k": STATE_KEY},
    )
    assert data["refreshComponentState"]["__typename"] == "RefreshComponentStateSuccess", data
    nodes = graphql("{ assetNodes { assetKey { path } dependencyKeys { path } } }")["assetNodes"]
    return {
        ".".join(node["assetKey"]["path"]): sorted(".".join(key["path"]) for key in node["dependencyKeys"])
        for node in nodes
        if node["assetKey"]["path"][0] in ("silver", "gold")
    }


def build(table: str | None, while_running: object = None) -> str:
    """Runs the pipeline, or one model of it, to its end -> its status."""
    selector = {**JOB, "assetSelection": [{"path": table.split(".")}], "assetCheckSelection": []} if table else JOB
    tags = [{"key": "dagster/max_retries", "value": "0"}]
    launched = graphql(
        "mutation($p: ExecutionParams!) { launchRun(executionParams: $p) { __typename "
        "... on LaunchRunSuccess { run { runId } } ... on Error { message } } }",
        {"p": {"selector": selector, "executionMetadata": {"tags": tags}}},
    )["launchRun"]
    assert launched["__typename"] == "LaunchRunSuccess", launched
    end = time.monotonic() + RUN_SECONDS
    while time.monotonic() < end:
        run = graphql("query($r: ID!) { runOrError(runId: $r) { ... on Run { status } } }", {"r": launched["run"]["runId"]})[
            "runOrError"
        ]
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


def warned(answer: dict) -> list[tuple]:
    return [(w["code"], w["line"], w["column"], w["name"], w["replacement"]) for w in answer.get("warnings", [])]


def queries() -> None:
    status, answer = call("POST", "/query", "select count(*) as n from fct_order_items ; -- how many")
    check(
        status == 200
        and set(answer) == {"columns", "rows", "truncated", "compiled_sql", "elapsed_ms", "warnings", "model"}
        and answer["rows"][0][0] > 0
        and answer["model"]
        == {
            "schema": "gold",
            "depends_on": ["gold.fct_order_items"],
            "problem": None,
            "key_required": False,
            "key_columns": [],
        }
        and warned(answer) == [("schema_missing", 1, 27, "fct_order_items", "gold.fct_order_items")],
        "a query runs as it is written, and says what its table's full name is and how it would be saved",
        answer,
    )
    by_name = rows("select count(*) from lake.silver.stores")
    check(rows("select count(*) from {{ ref('stores') }}") == by_name, "ref() names the same table")
    check(rows('select count(*) from Silver."STORES"') == by_name, "names ignore upper and lower case")
    status, answer = call("POST", "/query", "-- 注文\nselect '円', o.*\nfrom /* ü */ bronze.raw_orders o, raw_customers limit 1")
    check(
        warned(answer)
        == [
            ("reads_bronze", 3, 14, "bronze.raw_orders", "silver.orders"),
            ("schema_missing", 3, 35, "raw_customers", "bronze.raw_customers"),
            ("reads_bronze", 3, 35, "raw_customers", "silver.customers"),
        ]
        and "bronze.raw_customers" in answer["model"]["problem"],
        "a query of Bronze runs, with the Silver tables to read instead",
        answer,
    )
    status, answer = call("POST", "/query", WRITTEN)
    check(
        status == 200 and answer["model"]["depends_on"] == ["gold.fct_order_items", "silver.stores"] and answer["rows"],
        "of a create table ... as select, the select runs",
        answer,
    )
    status, answer = call("POST", "/query", f"create table silver.{TWIN} as select store_id from silver.stores")
    check(status == 200 and answer["model"]["schema"] == "silver", "a table of silver would be saved in Silver", answer)
    status, answer = call("POST", "/query", "from duckdb_settings()")
    check(
        status == 200 and "duckdb_settings" in answer["model"]["problem"],
        "a query that cannot be saved runs, and says why",
        answer,
    )
    for sql in (
        "drop table gold.dim_store",
        "insert into gold.dim_store select 1",
        "create view v as select 1",
        "create table v (a int)",
    ):
        refused("POST", "/query", sql, 422, "invalid_sql", "only reads")
    refused("POST", "/query", "select * from read_text('/run/secrets/polaris_reader_secret')", 422, "invalid_sql")
    refused("POST", "/query", "select {{ env_var('HOME') }}", 422, "invalid_sql", "Line 1")
    for sql, line in (
        ("selec 1", "LINE 1: selec 1"),
        ("select a\nfrom\n  gold.dim_store", "LINE 1: select a"),
        ("{# a\n#}\nselect store_id,\n  cast(store_name as integer)\nfrom gold.dim_store", "LINE 4:   cast("),
        ("\n" * 9 + "select 1 as a from gold.no_such_table", "LINE 10: select 1 as a"),
    ):
        refused("POST", "/query", sql, 422, "invalid_sql", line)


# What DuckDB offers besides statements to write a file or change a table, on
# the storage and the catalog of the lakehouse.
OBJECTS = "s3://warehouse/playground"
WRITES = (
    "from iceberg_rewrite_data_files('lake.gold.dim_store', rewrite_all => true)",
    "from iceberg_rewrite_data_files('lake.silver.orders', rewrite_all => true, min_input_files => 1)",
    "from iceberg_expire_snapshots('lake.silver.orders', older_than => now()::timestamp, retain_last => 1)",
    "from iceberg_rollback_to_snapshot('lake.silver.orders', 1)",
    "from set_iceberg_table_properties('lake.silver.orders', {'a': 'b'})",
    "from remove_iceberg_table_properties('lake.silver.orders', ['a'])",
    "from set_iceberg_schema_properties('lake.silver', {'a': 'b'})",
    "from remove_iceberg_schema_properties('lake.silver', ['a'])",
    "from iceberg_to_ducklake('lake', 'lake')",
    f"from enable_logging(storage := 'file', storage_path := '{OBJECTS}/log')",
    f"from enable_logging(level := 'debug', storage := 'file', storage_config := {{'path': '{OBJECTS}/log'}})",
    f"from enable_profiling(save_location := '{OBJECTS}/profile.json')",
    f"from query('copy (select 1) to $${OBJECTS}/x.csv$$')",
    f"from json_execute_serialized_sql(json_serialize_sql('copy (select 1) to $${OBJECTS}/x.csv$$'))",
    f"copy (select 1) to '{OBJECTS}/x.parquet'",
    f"select 1) to '{OBJECTS}/x.csv'; copy (select 1",
    "create table lake.gold.mg_e2e_written as select 1 as a",
    "create or replace table silver.orders as select 1 as a",
    "select 1); insert into lake.gold.dim_store select * from (from lake.gold.dim_store",
    "checkpoint lake",
)


def writes() -> None:
    """None of these may write; integration.sh counts the objects."""
    before = rows("from iceberg_snapshots('lake.silver.orders') order by all")
    oldest = rows("select min(snapshot_id)::varchar from iceberg_snapshots('lake.silver.orders')")[0][0]
    for sql in (*WRITES, f"from iceberg_rollback_to_snapshot('lake.silver.orders', {oldest})"):
        status, answer = call("POST", "/query", sql)
        print(f"# {status} {sql[:90]!r}: {str(answer.get('detail') or answer['rows'])[:200]!r}")
    check(
        bool(before) and rows("from iceberg_snapshots('lake.silver.orders') order by all") == before,
        "after queries that try to write, a table has the snapshots that it had",
    )


def save_refusals() -> None:
    path = f"/models/gold/{SALES}"
    for sql, *words in (
        ("create table gold.other as select 1 as a", "other", SALES),
        (f"create table silver.{SALES} as select 1 as a", "a table of silver, not of gold"),
        ("create view v as select 1 as a", "not as a view"),
        ("select * from gold.no_such_table", "not a table"),
        ("select order_id from bronze.raw_orders", "a table of silver, not of gold"),
        ("select order_id from raw_orders", "a table of silver, not of gold"),
        (f"select * from gold.{SALES}", "its own table"),
        ("select current_setting('threads') as a", "current_setting"),
        ("select * from query('select 1 as a')", "query()"),
        ("select content from read_text('/etc/hostname')", "read_text"),
        ("describe gold.dim_store", "DESCRIBE"),
        ('select 1 as "order"', "order"),
        ("select 1", "needs a name"),
        ("select [1] as a", "INTEGER[]"),
        ("select 1 as a, {{ var('x') }} as b", "Line 1"),
        ("select 1 as a,\n  nope as b", "LINE 2"),
    ):
        refused("PUT", path, sql, 422, "invalid_sql", *words)
    silver = f"/models/silver/{SALES}"
    refused("PUT", silver, "select store_id from silver.stores", 422, "invalid_sql", "create table silver.")
    refused("PUT", silver, f"create table silver.{SALES} as select * from gold.dim_store", 422, "invalid_sql", "Silver only")
    refused("PUT", "/models/gold/dim_store", "select 1 as a", 409, "model_name_taken")
    refused("PUT", "/models/silver/orders", "create table silver.orders as select 1 as a", 409, "model_name_taken")
    refused("PUT", "/models/bronze/x", "select 1 as a", 422, "invalid_sql")
    refused("PUT", "/models/x", "select 1 as a", 404, "not_found")


def saved(name: str, schema: str = "gold") -> dict:
    models = call("GET", "/models")[1]["models"]
    return next((m for m in models if (m["schema"], m["name"]) == (schema, name)), {})


def listed(name: str) -> dict[str, tuple]:
    """The declared tables of this name: schema -> kind and column names."""
    tables = call("GET", "/tables")[1]["tables"]
    return {t["schema"]: (t["kind"], t["columns"] and [c["name"] for c in t["columns"]]) for t in tables if t["name"] == name}


def path_of_a_model() -> None:
    table = f"gold.{SALES}"
    status, answer = call("PUT", f"/models/gold/{SALES}", WRITTEN)
    reads = ["gold.fct_order_items", "silver.stores"]
    check(
        status == 200
        and (answer["schema"], answer["name"], answer["depends_on"], answer["warnings"]) == ("gold", SALES, reads, [])
        and '"lake"."gold"."fct_order_items"' in answer["compiled_sql"],
        "a create table ... as select is saved, with the tables it reads",
        answer,
    )
    model = saved(SALES)
    check(
        model
        == {
            "schema": "gold",
            "name": SALES,
            "custom": True,
            "sql": WRITTEN,
            "depends_on": reads,
            "problem": None,
            "key": None,
            "check": None,
        },
        "the list gives the text as it was written",
        model,
    )
    check(listed(SALES) == {"gold": ("saved", None)}, "the tables name it, without columns", listed(SALES))
    assets = refresh()
    check(assets.get(table) == reads, "Dagster shows the model with the same dependencies", assets.get(table))
    first = build(table)
    expected = rows(f"select * from (\n{answer['compiled_sql']}\n) order by store_id")
    content = f"select * from gold.{SALES} order by store_id"
    check(first == "SUCCESS" and rows(content) == expected, "built alone, its table holds the rows of the query", first)
    counts: list = []
    second = build(table, lambda: counts.append(rows(f"select count(*) from gold.{SALES}")[0][0]))
    check(second == "SUCCESS" and rows(content) == expected, "built again, no row is twice there", second)
    check(set(counts) == {len(expected)}, f"{len(counts)} reads during that build saw every row", counts)

    check(
        listed(SALES) == {"gold": ("saved", ["store_id", "store_name", "revenue"])},
        "the tables have its columns after the first build",
        listed(SALES),
    )

    more = WRITTEN.replace(
        "s.revenue\n",
        "s.revenue, cast(1.25 as decimal(38, 2)) as rate, cast(7 as bigint) as visits,\n"
        "    timestamptz '2026-01-01 00:00:00+00' as seen_at\n",
    )
    status, answer = call("PUT", f"/models/gold/{SALES}", more)
    previous = (MODELS / "previous" / "gold" / f"{SALES}.sql").read_text(encoding="utf-8")
    check(status == 200 and previous == WRITTEN, "saved again with three more columns; the text before is kept", answer)
    refresh()
    status = build(table)
    columns = {c["name"]: c["type"] for c in call("POST", "/query", f"select * from gold.{SALES}")[1]["columns"]}
    check(
        status == "SUCCESS"
        and (columns.get("rate"), columns.get("visits"), columns.get("seen_at"))
        == ("DECIMAL(38,2)", "BIGINT", "TIMESTAMP WITH TIME ZONE"),
        "the new columns have the types of the query",
        (status, columns),
    )
    check([r[:3] for r in rows(content)] == expected, "and the other columns their rows")
    refused("PUT", f"/models/gold/{SALES}", WRITTEN, 422, "invalid_sql", "another name")
    refused("PUT", f"/models/gold/{SALES}", more.replace("7 as bigint", "7 as varchar"), 422, "invalid_sql", "another name")


def failing_build() -> None:
    """A model that works when it is saved and first built, and fails later."""
    fails_at = (datetime.datetime.now(datetime.UTC) + datetime.timedelta(seconds=50)).isoformat()  # after the first build
    status, answer = call(
        "PUT",
        f"/models/gold/{LATE}",
        f"select store_id, cast(case when now() > timestamptz '{fails_at}' then 'late' else '1' end as integer) as one "
        "from silver.stores",
    )
    check(status == 200, "a model that will fail later is saved", answer)
    refresh()
    first = build(f"gold.{LATE}")
    before = rows(f"select * from gold.{LATE} order by all")
    while datetime.datetime.now(datetime.UTC).isoformat() < fails_at:
        time.sleep(POLL_SECONDS)
    second = build(f"gold.{LATE}")
    after = rows(f"select * from gold.{LATE} order by all")
    check((first, second) == ("SUCCESS", "FAILURE"), "its first build succeeds, the next one fails", (first, second))
    check(bool(before) and after == before, "the table keeps its rows when a build fails", after)
    call("DELETE", f"/models/gold/{LATE}")


def plant(name: str, model: str) -> None:
    """Saves a model, then puts a dbt model in its place that the editor would not write."""
    status, answer = call("PUT", f"/models/gold/{name}", "select 1 as a")
    assert status == 200, answer  # HTTP OK
    (MODELS / "build" / f"gold__{name}.sql").write_text(model, encoding="utf-8")


def closed_session() -> None:
    plant(FILE, "select cast(length(content) as integer) as a from read_text('/etc/hostname')")
    refresh()
    status = build(f"gold.{FILE}")
    check(status == "FAILURE", "the pipeline builds saved models without access to local files", status)
    call("DELETE", f"/models/gold/{FILE}")
    plant(FILE, "select 1 as a")
    refresh()
    status = build(f"gold.{FILE}")
    check(status == "SUCCESS", "the same model without the file is built", status)
    call("DELETE", f"/models/gold/{FILE}")


def models_together() -> None:
    top = f"select store_name, revenue from {SALES} order by revenue desc limit 3"
    status, answer = call("PUT", f"/models/gold/{TOP}", top)
    check(status == 200 and answer["depends_on"] == [f"gold.{SALES}"], "a saved model reads another one", answer)
    check(warned(answer) == [("schema_missing", 1, 33, SALES, f"gold.{SALES}")], "and is told the table's full name", answer)
    refused("DELETE", f"/models/gold/{SALES}", None, 422, "invalid_sql", f"gold.{TOP}")
    refused("PUT", f"/models/gold/{SALES}", f"select * from gold.{TOP}", 422, "invalid_sql", "circle")
    # As after an upgrade that removed a model of the project.
    plant(BROKEN, "select * from {{ ref('removed') }}")
    status, answer = call("PUT", f"/models/gold/{TOP}", top + " -- saved beside a broken model")
    check(status == 200, "a broken saved model does not stop another one's save", answer)
    check("removed, which no longer" in (saved(BROKEN).get("problem") or ""), "the list says why it is left out", saved(BROKEN))
    assets = refresh()
    check(
        f"gold.{BROKEN}" not in assets and {f"gold.{SALES}", f"gold.{TOP}"} <= set(assets),
        "Dagster has the other saved models",
        sorted(assets),
    )
    refused("PUT", f"/models/gold/{LATE}", f"select * from gold.{BROKEN}", 422, "invalid_sql", "is not built")
    status = build(None)
    check(status == "SUCCESS", "a run of the whole pipeline builds the project's and the saved models", status)
    check(len(rows(f"select * from gold.{TOP}")) == 3, "in the order of their dependencies")  # the query's limit


def memory() -> None:
    """2.5 GB of rows: more than a saved model's limit, less than the machine's memory."""
    plant(
        BIG,
        "select cast(r as integer) as a from (select r, repeat(md5(r::varchar), 8) as h from range(10000000) t(r)) order by h",
    )
    refresh()
    status = build(f"gold.{BIG}")
    check(status == "FAILURE", "the pipeline ends a saved model that needs too much memory", status)
    plant(BIG, "select cast(round(split_part(current_setting('memory_limit'), ' ', 1)::double) as integer) as a")
    refresh()
    build(f"gold.{BIG}")
    limit = rows(f"select a from gold.{BIG}")
    check(limit == [[954]], "its limit is 1 GB (954 MiB)", limit)  # macros/saved_models.sql
    call("DELETE", f"/models/gold/{BIG}")


def twins() -> None:
    """Two tables of one name, in silver and gold."""
    silver, gold = f"silver.{TWIN}", f"gold.{TWIN}"
    status, answer = call(
        "PUT", f"/models/silver/{TWIN}", f"create table {silver} as select store_id, store_name from silver.stores"
    )
    check(
        status == 200 and (answer["schema"], answer["depends_on"]) == ("silver", ["silver.stores"]),
        "a joined or intermediate step is saved in Silver",
        answer,
    )
    refresh()
    built = [build(silver)]
    text = f"select store_id, 'gold' as made from {TWIN}"
    for time_ in ("first", "second"):
        status, answer = call("PUT", f"/models/gold/{TWIN}", text)
        check(
            status == 200 and answer["depends_on"] == [silver],
            f"a Gold model of the same name reads the Silver one ({time_} save)",
            answer,
        )
    refused("PUT", f"/models/gold/{LATE}", text, 422, "invalid_sql", f"{gold} and {silver}")
    refused("DELETE", f"/models/silver/{TWIN}", None, 422, "invalid_sql", gold)
    assets = refresh()
    check(
        assets.get(silver) == ["silver.stores"] and assets.get(gold) == [silver],
        "Dagster has both, each under its schema",
        (assets.get(silver), assets.get(gold)),
    )
    built.append(build(gold))
    stores = rows("select count(*) from silver.stores")
    check(
        built == ["SUCCESS", "SUCCESS"]
        and rows(f"select count(*) from {silver} where store_name is not null") == stores
        and rows(f"select count(*) from {gold} where made = 'gold'") == stores,
        "both are built, each into its own table",
        built,
    )
    expected = {"silver": ("saved", ["store_id", "store_name"]), "gold": ("saved", ["store_id", "made"])}
    check(listed(TWIN) == expected, "the tables list both with their own columns", listed(TWIN))
    status, answer = call("POST", "/query", f"select *\nfrom {TWIN}")
    check(
        status == 200
        and [c["name"] for c in answer["columns"]] == ["store_id", "made"]
        and warned(answer) == [("schema_ambiguous", 2, 6, TWIN, gold)]
        and gold in answer["model"]["problem"],
        "a query of the bare name reads the Gold one and says so",
        answer,
    )
    answers = [call("DELETE", f"/models/{schema}/{TWIN}") for schema in ("gold", "silver")]
    check([a[0] for a in answers] == [200, 200], "both are deleted", answers)


def ask(path: str, body: dict | None = None, method: str | None = None) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(EDITOR + path, data, method=method), timeout=REQUEST_SECONDS) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def metrics() -> None:
    """ADR-0025: the metrics on the real tables give what the golden query gives, which knows no metric layer."""
    listed = {m["name"]: m for m in ask("/metrics")[1]["metrics"]}
    data = listed["total_revenue"]["data"]
    check(
        len(listed) == 5 and data["from"] < data["complete_from"], "the project's five metrics, with the days of their data", data
    )
    text = Path("/opt/morrow-glow/dbt/golden/revenue_metrics.sql").read_text(encoding="utf-8")
    status, golden = call("POST", "/query", text)
    names = [c["name"] for c in golden["columns"]]
    expected = [dict(zip(names, row, strict=True)) for row in golden["rows"]]
    everything = {"grain": "day", "period": {"start": data["from"], "end": data["through"]}}
    for name in listed:
        status, answer = ask("/metrics/query", {**everything, "metrics": [name]})
        found = {p["start"]: p["values"][0] for p in answer.get("line", [])}
        found[None] = answer.get("total", [None])[0]
        wanted = {row["order_date_local"]: str(row[name]) for row in expected}
        check(status == 200 and found == wanted, f"{name} by day and in total is what the golden query gives", (found, wanted))
    store = "gold.dim_store.store_id"
    status, answer = ask("/metrics/query", {**everything, "metrics": ["total_revenue"], "dimensions": [store]})
    shown = rows(answer["sql"])
    check(
        status == 200 and sorted(g["values"][0] for g in answer["groups"]) == sorted(row[-1] for row in shown),
        "the SQL of a chart runs in the editor and gives its numbers",
        (answer, shown),
    )
    values = ask(f"/metrics/values?dimension={store}")[1]["values"]
    check(len(values) == rows("select count(*) from gold.dim_store")[0][0] + 1, "the stores to choose from, and no value", values)
    status, answer = ask("/metrics/query", {**everything, "metrics": ["profit"]})
    check((status, answer["code"]) == (422, "unknown_metric"), "an unknown metric is refused", answer)


def own_metrics() -> None:
    """ADR-0025, decisions 4 to 10: a person's own table, from its meaning to a metric, a ratio and a chart."""
    table = f"gold.{LINES}"
    text = (
        "select order_item_id, payment_completed_date_local as day, store_id, order_status, line_amount, currency "
        "from gold.fct_order_items"
    )
    status, answer = call("PUT", f"/models/gold/{LINES}", text)
    assert status == 200, answer  # HTTP OK
    refresh()
    check(build(table) == "SUCCESS", "a table to measure is built")
    status, found = ask(f"/metrics/tables/gold/{LINES}")
    store = {"column": "store_id", "table": "gold.dim_store"}
    check(
        status == 200
        and "order_item_id" in found["keys"]
        and found["dates"] == ["day"]
        and {**store, "unmatched": 0} in found["links"],
        "its data suggests a key, a date and the link to the stores",
        found,
    )
    meaning = {"key": ["order_item_id"], "date_column": "day", "group_by": ["order_status"], "links": [store]}
    status, answer = ask(f"/metrics/tables/gold/{LINES}", meaning, "PUT")
    check(status == 200 and answer["meaning"] == meaning, "a person says what it means", answer)
    sold = {
        "label": "売上 {{ 7 * 7 }}",
        "table": table,
        "calculation": "sum",
        "column": "line_amount",
        "unit": {"kind": "currency", "column": "currency"},
        "filters": [{"dimension": f"{table}.order_status", "operator": "none_of", "values": ["cancelled"]}],
    }
    status, answer = ask(f"/metrics/definitions/{SOLD}", sold, "PUT")
    check(
        status == 200 and answer["label"] == sold["label"] and answer["data"] is not None,
        "and defines a metric without a run",
        answer,
    )
    each = {"label": "Per order", "calculation": "ratio", "parts": [SOLD, "order_count"]}
    status, answer = ask(f"/metrics/definitions/{EACH}", each, "PUT")
    check(status == 200 and answer["stage"] == "in_development", "a ratio with a metric of the project is in development", answer)
    data = {m["name"]: m for m in ask("/metrics")[1]["metrics"]}["gross_revenue"]["data"]
    period = {"start": data["from"], "end": data["through"]}
    by = {"grain": "week", "period": period, "dimensions": ["gold.dim_store.store_id"]}
    mine, project = (ask("/metrics/query", {**by, "metrics": [name]})[1] for name in (SOLD, "gross_revenue"))
    parts = ("total", "groups", "points")
    check(
        all(mine[k] == project[k] for k in parts) and mine["metrics"][0]["unit"]["code"] == "USD",
        "its numbers are those of the project's metric of the same meaning",
        (mine["total"], project["total"]),
    )
    status, answer = ask("/metrics/query", {**by, "metrics": [EACH]})
    exact = rows(
        "select round(sum(line_amount) / count(distinct order_id), 6)::decimal(18, 6)::varchar from gold.fct_order_items "
        "where order_status <> 'cancelled' and payment_completed_date_local is not null"
    )
    check(status == 200 and answer["total"] == exact[0], "the ratio is what SQL gives", (answer.get("total"), exact))
    chart = {"name": SOLD, "metric": SOLD, "grain": "day", "period": {"kind": "last", "days": 30}, "chart": "line"}
    status, saved = ask("/metrics/charts", chart, "POST")
    check(status == 200 and saved["problem"] is None, "a chart of it is saved", saved)
    refused("DELETE", f"/models/gold/{LINES}", None, 422, "in_use", SOLD)
    status, answer = call("PUT", f"/models/gold/{LINES}", text.replace("currency", "currency, 1::bigint as one"))
    warnings = ask("/metrics/query", {**by, "metrics": [SOLD]})[1]["metrics"][0]["warnings"]
    check([w["code"] for w in warnings] == ["table_behind"], "a table older than its SQL is said", (status, warnings))
    refresh()
    check(build(table) == "SUCCESS", "it is built again")
    warnings = ask("/metrics/query", {**by, "metrics": [SOLD]})[1]["metrics"][0]["warnings"]
    check(warnings == [], "and the warning goes", warnings)
    paths = (f"/metrics/definitions/{EACH}", f"/metrics/definitions/{SOLD}", f"/metrics/charts/{saved['id']}")
    answers = [ask(path, None, "DELETE") for path in paths]
    left = [m["name"] for m in ask("/metrics")[1]["metrics"] if m["custom"]]
    check([status for status, _ in answers] == [200] * len(paths) and not left, "all three are deleted", (answers, left))


def deletes() -> None:
    answers = [call("DELETE", f"/models/gold/{name}") for name in (BROKEN, TOP, SALES, LINES)]
    check([status for status, _ in answers] == [200] * len(answers), "the models are deleted", answers)
    refused("DELETE", f"/models/gold/{SALES}", None, 404, "model_not_found")
    assets = refresh()
    left = [table for table in assets if PREFIX in table]
    kept = [*MODELS.rglob("*.sql"), *MODELS.glob("m*/**/*.json")]
    check(not left and not kept, "neither Dagster nor the volume has them any more", (left, kept))
    check(bool(rows(f"select * from gold.{SALES}")), "their tables stay")


PARTS = (
    queries,
    save_refusals,
    path_of_a_model,
    failing_build,
    closed_session,
    memory,
    twins,
    models_together,
    metrics,
    own_metrics,
    deletes,
)
for part in (writes,) if sys.argv[1:] == ["writes"] else PARTS:
    try:
        part()
    except Exception:  # noqa: BLE001 - the next part still says something
        check(False, f"{part.__name__} ended with an error", traceback.format_exc())
