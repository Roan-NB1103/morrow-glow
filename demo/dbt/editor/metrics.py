"""Metrics for the model editor's service (ADR-0025): the project's definitions,
and the SQL that answers a question about one of them.

The definitions are dbt's (models/gold/_gold_models.yml). `dbt parse` writes them
into semantic_manifest.json; MetricFlow reads that and makes SQL, without a
connection of its own. metric_query.py runs the SQL as it runs the editor's.

Rules that keep a plausible but wrong number out (ADR-0025 has the reasons):
- the period is a filter on the day, never MetricFlow's own period option;
- a filter's values are bound parameters: MetricFlow reads a filter as a template;
- groups are formed by key, and the name is only shown;
- money is always grouped by currency too, and two currencies are an error;
- the whole, each group and each point are computed on their own, never added up;
- a repeated key in a linked table is an error, because it would double rows.
"""

from __future__ import annotations

import calendar
import datetime
import json
import re
from dataclasses import dataclass, field

# Project choices, for a chart that can be read and an answer below the Control Plane's limit.
POINTS_MAX_COUNT = 400  # periods on the time axis
GROUPS_MAX_COUNT = 100
SERIES_MAX_COUNT = 6  # groups that are drawn by time
VALUES_MAX_COUNT = 1000  # values offered for a filter
FILTERS_MAX_COUNT = 10
FILTER_VALUES_MAX_COUNT = 100

GRAINS = ("day", "week", "month")
OPERATORS = ("any_of", "none_of")
WEEK = datetime.timedelta(days=7)
DAY = datetime.timedelta(days=1)
MONTHS_PER_YEAR = 12
PARAMETER = re.compile(r"\$mg_[a-z0-9]+")
TEMPLATE_MARK = re.compile(r"\{(?=[{%#])")


class Refused(Exception):
    """The question cannot be answered; `code` is one of the API's."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


@dataclass(frozen=True)
class Dimension:
    """Something to group and filter by. MetricFlow knows it as `element`."""

    table: str
    column: str
    label: str
    element: str
    # The column with the name of what the key identifies, and MetricFlow's name for it.
    label_column: str | None = None
    label_element: str | None = None
    # The key column of the linked table, when the dimension is in one.
    link_key: str | None = None

    @property
    def name(self) -> str:
        return f"{self.table}.{self.column}"

    @property
    def template(self) -> str:
        """The dimension in a filter of MetricFlow."""
        kind = "Dimension" if "__" in self.element else "Entity"
        return f"{{{{ {kind}('{self.element}') }}}}"


@dataclass(frozen=True)
class Metric:
    name: str
    label: str
    description: str
    category: str
    unit: str
    currency: str | None  # MetricFlow's name of the column with the currency
    table: str
    date_column: str
    # The moment behind the date, and the column with every time zone that a date may be in.
    moment: str | None
    time_zones: str | None
    dimensions: dict[str, Dimension] = field(default_factory=dict)


def table_of(model: dict) -> str:
    return f"{model['node_relation']['schema_name']}.{model['node_relation']['alias']}"


def meta(node: dict) -> dict:
    return (node.get("config") or {}).get("meta") or {}


def dimensions_of(model: dict, models: list[dict]) -> dict[str, Dimension]:
    """The model's own dimensions, and those of the tables that it is linked to."""
    found: list[Dimension] = []
    primary = {e["name"]: (other, e["expr"]) for other in models for e in other["entities"] if e["type"] == "primary"}

    def add(of: dict, entity: str, key: str | None) -> None:
        for dimension in of["dimensions"]:
            if dimension["type"] != "categorical":
                continue
            element, label = f"{entity}__{dimension['name']}", dimension["label"] or dimension["name"]
            if key and meta(dimension).get("names_entity"):
                found.append(Dimension(table_of(of), key, label, entity, dimension["expr"], element, key))
            else:
                found.append(Dimension(table_of(of), dimension["expr"], label, element, link_key=key))

    for entity in model["entities"]:
        if entity["type"] == "primary":
            add(model, entity["name"], None)
        elif entity["name"] in primary:
            other, key = primary[entity["name"]]
            add(other, entity["name"], key)
    return {d.name: d for d in sorted(found, key=lambda d: d.label)}


def read(manifest: dict) -> dict[str, Metric]:
    """The metrics of a semantic manifest, by name."""
    models = {m["name"]: m for m in manifest["semantic_models"]}
    metrics = {m["name"]: m for m in manifest["metrics"]}

    def aggregation(metric: dict) -> dict:
        """What a metric counts on; a formula's, that of its parts, which are of one table and date."""
        if found := metric["type_params"]["metric_aggregation_params"]:
            return found
        parts = [aggregation(metrics[part["name"]]) for part in metric["type_params"]["metrics"]]
        if len({(p["semantic_model"], p["agg_time_dimension"]) for p in parts}) != 1:
            raise ValueError(f"{metric['name']}: its parts are of different tables or dates")
        return parts[0]

    found = {}
    for name, metric in metrics.items():
        counts = aggregation(metric)
        model = models[counts["semantic_model"]]
        date = next(d for d in model["dimensions"] if d["name"] == counts["agg_time_dimension"])
        unit = meta(metric)["unit"]
        found[name] = Metric(
            name=name,
            label=metric["label"] or name,
            description=metric["description"] or "",
            category=meta(metric)["category"],
            unit=unit["kind"],
            currency=unit.get("dimension"),
            table=table_of(model),
            date_column=date["expr"],
            moment=meta(date).get("moment"),
            time_zones=meta(date).get("time_zones"),
            dimensions=dimensions_of(model, list(models.values())),
        )
    return found


def quoted(table: str) -> str:
    return ".".join(f'"{part}"' for part in ("lake", *table.split(".")))


def range_sql(metric: Metric) -> str:
    """One row: the first and the last day of the metric's table, and the first and the last complete one.

    Data is cut off at a moment. A day is complete when it began after the first
    moment and ended before the last one in every time zone. Without the moment
    only dates are known; one moment can be on two dates, so two at each end are left out."""
    table, date = quoted(metric.table), f'"{metric.date_column}"'
    if not (metric.moment and metric.time_zones):
        return f"SELECT min({date}), max({date}), min({date}) + 2, max({date}) - 2 FROM {table}"
    zones, _, zone = metric.time_zones.rpartition(".")
    return f"""SELECT any_value(first_day), any_value(last_day),
    max(CAST(timezone(zones."{zone}", began) AS DATE)) + 1, min(CAST(timezone(zones."{zone}", ended) AS DATE)) - 1
FROM (
    SELECT min({date}) AS first_day, max({date}) AS last_day, min("{metric.moment}") AS began, max("{metric.moment}") AS ended
    FROM {table}
) LEFT JOIN {quoted(zones)} AS zones ON true"""


def values_sql(dimension: Dimension) -> str:
    """The values to choose from: key and label."""
    label = f'coalesce(CAST("{dimension.label_column}" AS VARCHAR), key)' if dimension.label_column else "key"
    return f"""SELECT DISTINCT key, {label} AS label
FROM (SELECT *, CAST("{dimension.column}" AS VARCHAR) AS key FROM {quoted(dimension.table)})
WHERE key IS NOT NULL ORDER BY label, key LIMIT {VALUES_MAX_COUNT + 1}"""


def data_range(row: list[str | None] | None) -> dict[str, str | None] | None:
    """The `data` of a metric, from the row of range_sql(); null while there is none."""
    if row is None or row[0] is None:
        return None
    first, last, complete_first, complete_last = row
    if complete_first is None or complete_last is None or complete_first > complete_last:
        complete_first = complete_last = None
    return {"from": first, "through": last, "complete_from": complete_first, "complete_through": complete_last}


def definition(metric: Metric, data: dict | None, problem: str | None = None) -> dict[str, object]:
    return {
        "name": metric.name,
        "label": metric.label,
        "description": metric.description,
        "category": metric.category,
        "custom": False,
        "unit": {"kind": metric.unit},
        "table": metric.table,
        "date_column": metric.date_column,
        "grains": list(GRAINS),
        "dimensions": [{"name": d.name, "label": d.label} for d in metric.dimensions.values()],
        "data": data,
        "problem": problem,
        "warnings": [],
    }


@dataclass(frozen=True)
class Filter:
    dimension: Dimension
    operator: str
    values: list[str | None]


@dataclass(frozen=True)
class Question:
    metric: Metric
    dimension: Dimension | None
    grain: str
    start: datetime.date
    end: datetime.date
    filters: list[Filter]


def bucket(day: datetime.date, grain: str) -> datetime.date:
    """The first day of the day's week (from Monday) or month."""
    if grain == "week":
        return day - datetime.timedelta(days=day.weekday())
    return day.replace(day=1) if grain == "month" else day


def last_day(start: datetime.date, grain: str) -> datetime.date:
    """The last day of the period that starts on `start`."""
    if grain == "month":
        return start.replace(day=calendar.monthrange(start.year, start.month)[1])
    return start + WEEK - DAY if grain == "week" else start


def buckets_count(start: datetime.date, end: datetime.date, grain: str) -> int:
    first, last = bucket(start, grain), bucket(end, grain)
    if grain == "month":
        return (last.year - first.year) * MONTHS_PER_YEAR + last.month - first.month + 1
    return (last - first) // (WEEK if grain == "week" else DAY) + 1


def question(asked: dict, metrics: dict[str, Metric]) -> Question:
    """The question that a request asks, checked: names from the lists, dates parsed."""

    def bad(detail: str) -> Refused:
        return Refused("invalid_body", detail)

    def only(body: object, *names: str) -> dict:
        if not isinstance(body, dict):
            raise bad(f"An object with {', '.join(names)} is expected.")
        for name in body:
            if name not in names:
                raise bad(f"Unknown field {name}.")
        return body

    def texts(value: object, name: str) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise bad(f"The field {name} is a list of names.")
        return value

    def day(name: str) -> datetime.date:
        try:
            return datetime.datetime.strptime(period.get(name) or "", "%Y-%m-%d").date()
        except (TypeError, ValueError):
            raise Refused("invalid_period", f"The period's {name} is a date like 2026-01-31.") from None

    only(asked, "metrics", "dimensions", "grain", "period", "filters")
    names, by = texts(asked.get("metrics"), "metrics"), texts(asked.get("dimensions", []), "dimensions")
    if len(names) != 1 or len(by) > 1:
        raise Refused("not_supported", "Ask for one metric and at most one dimension.")
    if names[0] not in metrics:
        raise Refused("unknown_metric", f"No metric is named {names[0]}.")
    metric = metrics[names[0]]

    def dimension(name: object) -> Dimension:
        if not isinstance(name, str) or name not in metric.dimensions:
            raise Refused("unknown_dimension", f"{metric.name} has no dimension {name}. It has {', '.join(metric.dimensions)}.")
        return metric.dimensions[name]

    if asked.get("grain") not in GRAINS:
        raise bad(f"The grain is one of {', '.join(GRAINS)}.")
    grain = asked["grain"]
    period = only(asked.get("period"), "start", "end")
    start, end = day("start"), day("end")
    if start > end:
        raise Refused("invalid_period", "The period starts after its end.")
    if buckets_count(start, end, grain) > POINTS_MAX_COUNT:
        raise Refused("invalid_period", f"A period has at most {POINTS_MAX_COUNT} {grain}s: choose a longer grain.")

    listed = asked.get("filters", [])
    if not isinstance(listed, list):
        raise bad("The field filters is a list.")
    if len(listed) > FILTERS_MAX_COUNT:
        raise Refused("invalid_filter", f"At most {FILTERS_MAX_COUNT} filters.")
    filters = []
    for entry in listed:
        only(entry, "dimension", "operator", "values")
        values = entry.get("values")
        if entry.get("operator") not in OPERATORS:
            raise Refused("invalid_filter", f"A filter's operator is one of {', '.join(OPERATORS)}.")
        if (
            not isinstance(values, list)
            or not 1 <= len(values) <= FILTER_VALUES_MAX_COUNT
            or not all(v is None or isinstance(v, str) for v in values)
        ):
            raise Refused("invalid_filter", f"A filter has 1 to {FILTER_VALUES_MAX_COUNT} values, each a text or null.")
        filters.append(Filter(dimension(entry.get("dimension")), entry["operator"], values))
    return Question(metric, dimension(by[0]) if by else None, grain, start, end, filters)


def constraints(asked: Question) -> tuple[list[str], dict[str, str]]:
    """The filters for MetricFlow, and the values of the parameters in them."""
    where = ["{{ TimeDimension('metric_time', 'day') }} between cast($mg_start as date) and cast($mg_end as date)"]
    values = {"mg_start": asked.start.isoformat(), "mg_end": asked.end.isoformat()}
    for chosen in asked.filters:
        column, names = chosen.dimension.template, []
        for value in (v for v in chosen.values if v is not None):
            values[f"mg_{len(values)}"] = value
            names.append(f"$mg_{len(values) - 1}")
        listed = f"cast({column} as varchar) in ({', '.join(names)})" if names else None
        empty = f"{column} is null" if None in chosen.values else None
        condition = " or ".join(filter(None, (listed, empty)))
        # `not in` alone would drop the rows without a value.
        where.append(f"coalesce({condition}, false)" if chosen.operator == "any_of" else f"not coalesce({condition}, false)")
    return where, values


class Engine:
    """MetricFlow over one semantic manifest. It only makes SQL."""

    def __init__(self, manifest: str) -> None:
        from metricflow.engine.metricflow_engine import MetricFlowEngine
        from metricflow.protocols.sql_client import SqlEngine
        from metricflow.sql.render.duckdb_renderer import DuckDbSqlPlanRenderer
        from metricflow_semantics.model.dbt_manifest_parser import parse_manifest_from_dbt_generated_manifest
        from metricflow_semantics.model.semantic_manifest_lookup import SemanticManifestLookup

        class RenderOnly:
            """MetricFlow's SqlClient without a database: explain() asks it for nothing else."""

            sql_engine_type = SqlEngine.DUCKDB
            sql_plan_renderer = DuckDbSqlPlanRenderer()

            def query(self, *args: object, **kwargs: object) -> object:
                raise NotImplementedError

            execute = dry_run = query

            def close(self) -> None:
                pass

            def render_bind_parameter_key(self, key: str) -> str:
                return f"${key}"

        self.metrics = read(json.loads(manifest))
        self.flow = MetricFlowEngine(SemanticManifestLookup(parse_manifest_from_dbt_generated_manifest(manifest)), RenderOnly())

    def sql(self, metric: str, by: list[str], where: list[str]) -> str:
        from metricflow.engine.metricflow_engine import MetricFlowQueryRequest

        request = MetricFlowQueryRequest.create(metric_names=[metric], group_by_names=by, where_constraints=where)
        made = self.flow.explain(request).sql_statement
        if made.bind_parameter_set.param_items:
            raise ValueError("MetricFlow made parameters of its own")
        return "\n".join(line for line in made.sql.splitlines() if not line.lstrip().startswith("--"))

    def plan(self, asked: Question) -> dict[str, object]:
        """The one statement that answers a question, with its parameters: rows of
        part, period, key, label, currency, value and place (see answer()); and
        `shown`, the SQL of what is drawn, with the values written in."""
        metric, by = asked.metric, asked.dimension
        where, values = constraints(asked)
        money = [metric.currency] if metric.currency else []
        time = [f"metric_time__{asked.grain}"]
        group = [by.element, *([by.label_element] if by.label_element else [])] if by else []
        value = f'"{metric.name}"'

        def currency(of: str = "") -> str:
            return f'CAST({of}"{metric.currency}" AS VARCHAR)' if metric.currency else "CAST(NULL AS VARCHAR)"

        line = self.sql(metric.name, [*time, *money], where)
        parts = [f"total AS (\n{self.sql(metric.name, money, where)}\n)", f"line AS (\n{line}\n)"]
        rows = [
            f"SELECT 'total' AS part, CAST(NULL AS DATE) AS period, CAST(NULL AS VARCHAR) AS key, "
            f"CAST(NULL AS VARCHAR) AS label, {currency()} AS currency, CAST({value} AS VARCHAR) AS value, "
            "CAST(NULL AS BIGINT) AS place FROM total",
            f"SELECT 'line', CAST({time[0]} AS DATE), NULL, NULL, {currency()}, CAST({value} AS VARCHAR), NULL FROM line",
        ]
        shown, order = line, time[0]
        if by:
            # Grouped by currency itself, the column is there already.
            group = list(dict.fromkeys([*group, *money]))
            shown, order = self.sql(metric.name, group, where), f"{value} DESC"
            points = self.sql(metric.name, [*time, *group], where)
            label = f'CAST("{by.label_element or by.element}" AS VARCHAR)'
            key = f'"{by.element}"'
            parts += [
                f"grouped AS (\n{shown}\n)",
                f"ranked AS (SELECT *, row_number() OVER (ORDER BY {value} DESC NULLS LAST, {key} NULLS LAST) AS place FROM grouped)",
                f"points AS (\n{points}\n)",
            ]
            rows += [
                f"SELECT 'group', NULL, CAST({key} AS VARCHAR), {label}, {currency()}, CAST({value} AS VARCHAR), place "
                f"FROM ranked WHERE place <= {GROUPS_MAX_COUNT}",
                f"SELECT 'point', CAST(p.{time[0]} AS DATE), NULL, NULL, {currency('p.')}, CAST(p.{value} AS VARCHAR), r.place "
                f"FROM points AS p JOIN ranked AS r ON p.{key} IS NOT DISTINCT FROM r.{key} WHERE r.place <= {SERIES_MAX_COUNT}",
                "SELECT 'count', NULL, NULL, NULL, NULL, CAST(count(*) AS VARCHAR), NULL FROM ranked",
            ]
        used = [d for d in (by, *(f.dimension for f in asked.filters)) if d and d.link_key]
        for table, link in sorted({(d.table, d.link_key) for d in used}):
            rows.append(
                f"SELECT 'repeated', NULL, '{table}.{link}', NULL, NULL, CAST(count(*) AS VARCHAR), NULL FROM ("
                f'SELECT "{link}" FROM {quoted(table)} WHERE "{link}" IS NOT NULL GROUP BY "{link}" HAVING count(*) > 1)'
            )
        statement = "WITH " + ",\n".join(parts) + "\n" + "\nUNION ALL ".join(rows) + "\nORDER BY part, place, period"
        return {"sql": statement, "values": values, "shown": f"{written_in(shown, values)}\nORDER BY {order}"}


def written_in(sql: str, values: dict[str, str]) -> str:
    """The SQL with its parameters written as quoted texts, for the SQL editor.
    That refuses a template mark, so a value that has one is put together from two texts."""

    def text(value: str) -> str:
        quoted_text = "'" + value.replace("'", "''") + "'"
        parted = TEMPLATE_MARK.sub("{' || '", quoted_text)
        return quoted_text if parted == quoted_text else f"({parted})"

    return PARAMETER.sub(lambda found: text(values[found[0][1:]]), sql).strip()


def answer(asked: Question, rows: list[list], data: dict | None, sql: str) -> dict[str, object]:
    """The API's result, from the rows of Engine.plan()."""
    parts: dict[str, list[list]] = {name: [] for name in ("total", "line", "group", "point", "count", "repeated")}
    for part, *rest in rows:
        parts[part].append(rest)
    for _, key, _, _, count, _ in parts["repeated"]:
        if count != "0":
            raise Refused("key_not_unique", f"{key} is there more than once for {count} keys, so rows would count twice.")
    currencies = sorted({row[3] or "no currency" for row in parts["total"]})
    if len(currencies) > 1:
        raise Refused("mixed_currencies", f"The amounts are in {', '.join(currencies)}: filter by one currency.")

    def complete(start: str) -> bool:
        first = datetime.date.fromisoformat(start)
        last = last_day(first, asked.grain)
        if not data or not data["complete_from"] or not data["complete_through"]:
            return False
        known = (datetime.date.fromisoformat(data["complete_from"]), datetime.date.fromisoformat(data["complete_through"]))
        return max(asked.start, known[0]) <= first and last <= min(asked.end, known[1])

    unit = {"kind": asked.metric.unit}
    if asked.metric.currency:
        unit["code"] = parts["total"][0][3] if parts["total"] else None
    return {
        "metrics": [{"name": asked.metric.name, "unit": unit, "data": data, "warnings": []}],
        "period": {"start": asked.start.isoformat(), "end": asked.end.isoformat()},
        "total": [parts["total"][0][4] if parts["total"] else None],
        "line": [
            {"start": period, "complete": [complete(period)], "values": [value]} for period, _, _, _, value, _ in parts["line"]
        ],
        "groups": [
            {"keys": [key], "labels": [label if label is not None else key], "values": [value]}
            for _, key, label, _, value, _ in parts["group"]
        ],
        "points": [
            {"start": period, "group": place - 1, "complete": [complete(period)], "values": [value]}
            for period, _, _, _, value, place in parts["point"]
        ],
        "groups_count": int(parts["count"][0][4]) if parts["count"] else 0,
        "sql": sql,
    }
