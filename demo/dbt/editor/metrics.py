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
- a repeated key in a linked table is an error, because it would double rows;
- an average or a ratio is two numbers of MetricFlow, divided here in whole
  numbers; a group's is that of its own sums, never a mean of means.

own_metrics.py adds the metrics that people define.
"""

from __future__ import annotations

import calendar
import datetime
import hashlib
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

QUOTIENT_PLACES_COUNT = 6  # decimal places of an average or a ratio

GRAINS = ("day", "week", "month")
OPERATORS = ("any_of", "none_of")
WEEK = datetime.timedelta(days=7)
DAY = datetime.timedelta(days=1)
MONTHS_PER_YEAR = 12
COUNTABLE = ("sum", "count", "count_distinct")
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
class Filter:
    dimension: Dimension
    operator: str
    values: list[str | None]


@dataclass(frozen=True)
class Part:
    """A number that MetricFlow computes from one table. It knows it as `element`."""

    element: str
    table: str
    date_column: str
    # The moment behind the date, and the column with every time zone that a date may be in.
    moment: str | None = None
    time_zones: str | None = None
    currency: str | None = None  # MetricFlow's name of the column with the currency
    # A person's fixed filters. The project's are in its YAML.
    filters: tuple[Filter, ...] = ()


@dataclass(frozen=True)
class Metric:
    name: str
    label: str
    description: str
    category: str
    unit: str
    parts: tuple[Part, ...]  # one, or a dividend and a divisor
    dimensions: dict[str, Dimension] = field(default_factory=dict)
    # A sum or a count, which a ratio can use.
    countable: bool = False
    # Changes when the definition or its table's meaning does, not with a label.
    fingerprint: str = ""
    # What a person saved: {"form", "version"}; None for the project's.
    own: dict | None = None

    @property
    def tables(self) -> list[str]:
        return list(dict.fromkeys(part.table for part in self.parts))

    @property
    def stage(self) -> str | None:
        """People's averages and ratios are to be reviewed in v0.2.0 (founder, 2026-12-30)."""
        return "in_development" if len(self.parts) > 1 else None


def table_of(model: dict) -> str:
    return f"{model['node_relation']['schema_name']}.{model['node_relation']['alias']}"


def meta(node: dict) -> dict:
    return (node.get("config") or {}).get("meta") or {}


def words(name: str) -> str:
    return name.replace("_", " ").strip().capitalize()


def fingerprint(*of: object) -> str:
    return hashlib.sha256(json.dumps(of, sort_keys=True).encode()).hexdigest()


def key_of(model: dict) -> dict | None:
    """The entity that identifies the model's rows, if it is one column."""
    return next((e for e in model["entities"] if e["type"] == "primary"), None)


def dimensions_of(model: dict, models: list[dict]) -> dict[str, Dimension]:
    """The model's own dimensions, and those of the tables that it is linked to."""
    found: list[Dimension] = []
    primary = {key["name"]: (other, key["expr"]) for other in models if (key := key_of(other))}

    def add(of: dict, entity: str, key: str | None) -> None:
        for dimension in of["dimensions"]:
            if dimension["type"] != "categorical":
                continue
            element, label = f"{entity}__{dimension['name']}", dimension["label"] or words(dimension["expr"])
            names = key and meta(dimension).get("names_entity")
            if meta(dimension).get("hidden") and not names:
                continue
            if names:
                found.append(Dimension(table_of(of), key, label, entity, dimension["expr"], element, key))
            else:
                found.append(Dimension(table_of(of), dimension["expr"], label, element, link_key=key))

    if model["primary_entity"]:
        add(model, model["primary_entity"], None)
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

    def inputs(metric: dict) -> list[object]:
        parameters = metric["type_params"]
        return [parameters["expr"], metric["filter"], *(inputs(metrics[p["name"]]) for p in parameters["metrics"] or [])]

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
        part = Part(
            element=name,
            table=table_of(model),
            date_column=date["expr"],
            moment=meta(date).get("moment"),
            time_zones=meta(date).get("time_zones"),
            currency=unit.get("dimension"),
        )
        meaning = [[e["name"], e["type"], e["expr"]] for e in model["entities"]]
        found[name] = Metric(
            name=name,
            label=metric["label"] or name,
            description=metric["description"] or "",
            category=meta(metric)["category"],
            unit=unit["kind"],
            parts=(part,),
            dimensions=dimensions_of(model, list(models.values())),
            countable=metric["type"] == "simple" and counts["agg"] in COUNTABLE,
            fingerprint=fingerprint(inputs(metric), counts["agg"], counts["expr"], date["expr"], unit, meaning),
        )
    return found


def quoted(table: str) -> str:
    return ".".join(f'"{part}"' for part in ("lake", *table.split(".")))


def range_sql(part: Part) -> str:
    """One row: the first and the last day of the part's table, and the first and the last complete one.

    Data is cut off at a moment. A day is complete when it began after the first
    moment and ended before the last one in every time zone. Without the moment
    only dates are known; one moment can be on two dates, so two at each end are left out."""
    table, date = quoted(part.table), f'"{part.date_column}"'
    if not (part.moment and part.time_zones):
        return f"SELECT min({date}), max({date}), min({date}) + 2, max({date}) - 2 FROM {table}"
    zones, _, zone = part.time_zones.rpartition(".")
    return f"""SELECT any_value(first_day), any_value(last_day),
    max(CAST(timezone(zones."{zone}", began) AS DATE)) + 1, min(CAST(timezone(zones."{zone}", ended) AS DATE)) - 1
FROM (
    SELECT min({date}) AS first_day, max({date}) AS last_day, min("{part.moment}") AS began, max("{part.moment}") AS ended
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


def common(ranges: list[dict | None]) -> dict[str, str | None] | None:
    """The days that are in the data of every table: only they count in a ratio."""
    if not all(ranges):
        return None
    ends = {"from": max, "through": min, "complete_from": max, "complete_through": min}
    found = {name: None if None in (days := [r[name] for r in ranges]) else pick(days) for name, pick in ends.items()}
    first, last, complete_first, complete_last = found.values()
    return None if first > last else data_range([first, last, complete_first, complete_last])


def left_out(asked: Question, ranges: dict[str, dict | None]) -> list[dict[str, str]]:
    """The warning about days of the period that only one table of a ratio has data for."""
    seen = {
        table: (max(asked.start.isoformat(), days["from"]), min(asked.end.isoformat(), days["through"]))
        for table, days in ranges.items()
        if days
    }
    if len(set(seen.values())) < 2:  # noqa: PLR2004 - two ranges that differ
        return []
    start, end = max(first for first, _ in seen.values()), min(last for _, last in seen.values())
    counted = f"only {start} to {end} counts" if start <= end else "no day counts"
    of = " and ".join(
        f"{table} has {first} to {last}" if first <= last else f"{table} has none" for table, (first, last) in seen.items()
    )
    return [{"code": "days_left_out", "message": f"The two tables have data for different days, so {counted}: {of}."}]


def definition(
    metric: Metric, data: dict | None, problem: str | None = None, warnings: list[dict] | None = None
) -> dict[str, object]:
    own = metric.own or {}
    return {
        "name": metric.name,
        "label": metric.label,
        "description": metric.description,
        "category": metric.category,
        "custom": metric.own is not None,
        "unit": {"kind": metric.unit},
        "table": metric.tables[0] if len(metric.tables) == 1 else None,
        "date_column": metric.parts[0].date_column if len(metric.tables) == 1 else None,
        "grains": list(GRAINS),
        "dimensions": [{"name": d.name, "label": d.label} for d in metric.dimensions.values()],
        "data": data,
        "problem": problem,
        "warnings": warnings or [],
        "stage": metric.stage,
        "countable": metric.countable,
        "version": own.get("version"),
        "form": own.get("form"),
    }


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


def bad(detail: str) -> Refused:
    return Refused("invalid_body", detail)


def only(body: object, *names: str) -> dict:
    """The body, an object with no other fields than these."""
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


def day_of(period: dict, name: str) -> datetime.date:
    try:
        return datetime.datetime.strptime(period.get(name) or "", "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise Refused("invalid_period", f"The period's {name} is a date like 2026-01-31.") from None


def dimension_of(metric: Metric, name: object) -> Dimension:
    if not isinstance(name, str) or name not in metric.dimensions:
        raise Refused("unknown_dimension", f"{metric.name} has no dimension {name}. It has {', '.join(metric.dimensions)}.")
    return metric.dimensions[name]


def filters_in(listed: object) -> list[dict]:
    """The filters of a body, each {"dimension", "operator", "values"}; the dimension is not looked up yet."""
    if not isinstance(listed, list):
        raise bad("The field filters is a list.")
    if len(listed) > FILTERS_MAX_COUNT:
        raise Refused("invalid_filter", f"At most {FILTERS_MAX_COUNT} filters.")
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
    return listed


def filters_of(metric: Metric, listed: object) -> list[Filter]:
    return [Filter(dimension_of(metric, f.get("dimension")), f["operator"], f["values"]) for f in filters_in(listed)]


def question(asked: dict, metrics: dict[str, Metric]) -> Question:
    """The question that a request asks, checked: names from the lists, dates parsed."""
    only(asked, "metrics", "dimensions", "grain", "period", "filters")
    names, by = texts(asked.get("metrics"), "metrics"), texts(asked.get("dimensions", []), "dimensions")
    if len(names) != 1 or len(by) > 1:
        raise Refused("not_supported", "Ask for one metric and at most one dimension.")
    if names[0] not in metrics:
        raise Refused("unknown_metric", f"No metric is named {names[0]}.")
    metric = metrics[names[0]]
    if asked.get("grain") not in GRAINS:
        raise bad(f"The grain is one of {', '.join(GRAINS)}.")
    grain = asked["grain"]
    period = only(asked.get("period"), "start", "end")
    start, end = day_of(period, "start"), day_of(period, "end")
    if start > end:
        raise Refused("invalid_period", "The period starts after its end.")
    if buckets_count(start, end, grain) > POINTS_MAX_COUNT:
        raise Refused("invalid_period", f"A period has at most {POINTS_MAX_COUNT} {grain}s: choose a longer grain.")
    dimension = dimension_of(metric, by[0]) if by else None
    return Question(metric, dimension, grain, start, end, filters_of(metric, asked.get("filters", [])))


def constraints(asked: Question) -> tuple[list[list[str]], dict[str, str]]:
    """The filters of each part for MetricFlow, and the values of the parameters in them."""
    period = "{{ TimeDimension('metric_time', 'day') }} between cast($mg_start as date) and cast($mg_end as date)"
    values = {"mg_start": asked.start.isoformat(), "mg_end": asked.end.isoformat()}

    def condition(chosen: Filter) -> str:
        column, names = chosen.dimension.template, []
        for value in (v for v in chosen.values if v is not None):
            values[f"mg_{len(values)}"] = value
            names.append(f"$mg_{len(values) - 1}")
        listed = f"cast({column} as varchar) in ({', '.join(names)})" if names else None
        empty = f"{column} is null" if None in chosen.values else None
        either = " or ".join(filter(None, (listed, empty)))
        # `not in` alone would drop the rows without a value.
        return f"coalesce({either}, false)" if chosen.operator == "any_of" else f"not coalesce({either}, false)"

    asked_for = [condition(chosen) for chosen in asked.filters]
    return [[period, *asked_for, *(condition(own) for own in part.filters)] for part in asked.metric.parts], values


def quotient(dividend: str, divisor: str) -> str:
    """Divides two columns of whole numbers or decimals exactly, rounded half away
    from zero. DuckDB's own division gives a floating-point number, a cent off at times."""

    def whole(column: str) -> str:
        return f"abs(CAST(replace(CAST({column} AS VARCHAR), '.', '') AS HUGEINT))"

    def times(column: str, places: str) -> str:
        return f"{whole(column)} * CAST(rpad('1', 1 + greatest({places}, 0), '0') AS HUGEINT)"

    def places(column: str) -> str:
        return f"CAST(length(split_part(CAST({column} AS VARCHAR), '.', 2)) AS INTEGER)"

    more = f"{QUOTIENT_PLACES_COUNT} + {places(divisor)} - {places(dividend)}"
    top, bottom = f"({times(dividend, more)})", f"({times(divisor, f'-({more})')})"
    unit = f"CAST(0.{'1'.rjust(QUOTIENT_PLACES_COUNT, '0')} AS DECIMAL({QUOTIENT_PLACES_COUNT}, {QUOTIENT_PLACES_COUNT}))"
    return (
        f"CASE WHEN {divisor} <> 0 THEN CAST((2 * {top} + {bottom}) // (2 * {bottom}) AS DECIMAL(38, 0))\n"
        f"    * CAST(sign({dividend}) * sign({divisor}) AS INTEGER) * {unit} END"
    )


# The column with the value of a person's metric. Its own name could be that of a
# column beside it, such as `store`; no name that a person gives has a space.
VALUE = '"mg value"'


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

        read_from = json.loads(manifest)
        self.metrics = read(read_from)
        self.tables = {table_of(model): model for model in read_from["semantic_models"]}
        self.flow = MetricFlowEngine(SemanticManifestLookup(parse_manifest_from_dbt_generated_manifest(manifest)), RenderOnly())

    def sql(self, metric: str, by: list[str], where: list[str]) -> str:
        from metricflow.engine.metricflow_engine import MetricFlowQueryRequest

        request = MetricFlowQueryRequest.create(metric_names=[metric], group_by_names=by, where_constraints=where)
        made = self.flow.explain(request).sql_statement
        if made.bind_parameter_set.param_items:
            raise ValueError("MetricFlow made parameters of its own")
        return "\n".join(line for line in made.sql.splitlines() if not line.lstrip().startswith("--"))

    def values(
        self, metric: Metric, by: list[str], where: list[list[str]], none: str = "n.here IS NULL"
    ) -> tuple[str, str, str | None]:
        """The SQL of the metric's values by these elements, the name of the column
        with the value and that of the one with the currency. `none` says that the
        dividend has no rows, which makes it 0; rows with only empty values do not."""
        made = [
            self.sql(part.element, list(dict.fromkeys([*by, *([part.currency] if part.currency else [])])), filters)
            for part, filters in zip(metric.parts, where, strict=True)
        ]
        first, name = metric.parts[0], f'"{metric.name}"' if metric.own is None else VALUE
        extra = [first.currency] if first.currency and first.currency not in by else []
        if len(made) == 1:
            if metric.own is None:
                return made[0], name, first.currency
            columns = "".join(f'"{column}", ' for column in [*by, *extra])
            return f'SELECT {columns}"{first.element}" AS {name}\nFROM (\n{made[0]}\n)', name, first.currency
        columns = "".join(f'"{column}", ' for column in [*by, *extra])
        both = [f'coalesce(n."{column}", d."{column}") AS "{column}"' for column in by] + [f'n."{column}"' for column in extra]
        same = "".join(f' AND n."{column}" IS NOT DISTINCT FROM d."{column}"' for column in by)
        of, to = (f'"{part.element}"' for part in metric.parts)
        both += [f"CASE WHEN {none} THEN 0 ELSE n.{of} END AS dividend", f"d.{to} AS divisor"]
        return (
            (
                f"SELECT {columns}{quotient('dividend', 'divisor')} AS {name}\nFROM (SELECT {', '.join(both)}\n"
                f"FROM (SELECT *, true AS here FROM (\n{made[0]}\n)) AS n\n"
                f"FULL JOIN (SELECT *, true AS here FROM (\n{made[1]}\n)) AS d ON n.here = d.here{same})"
            ),
            name,
            first.currency,
        )

    def plan(self, asked: Question) -> dict[str, object]:
        """The one statement that answers a question, with its parameters: rows of
        part, period, key, label, currency, value and place (see answer()); and
        `shown`, the SQL of what is drawn."""
        metric, by = asked.metric, asked.dimension
        where, values = constraints(asked)
        time = f"metric_time__{asked.grain}"
        line, value, money = self.values(metric, [time], where)

        def currency(of: str = "") -> str:
            return f'CAST({of}"{money}" AS VARCHAR)' if money else "CAST(NULL AS VARCHAR)"

        parts = [f"line AS (\n{line}\n)"]
        rows = [f"SELECT 'line', CAST({time} AS DATE), NULL, NULL, {currency()}, CAST({value} AS VARCHAR), NULL FROM line"]
        if len(metric.parts) > 1:
            # Each part alone: whether it has rows, and in which currencies.
            for place, part in enumerate(metric.parts, start=1):
                if place == 1 or part.currency:
                    grouped = [time, *([part.currency] if part.currency else [])]
                    parts.append(f"part_{place} AS (\n{self.sql(part.element, grouped, where[place - 1])}\n)")
                if part.currency:
                    rows.append(
                        f"SELECT DISTINCT 'currency', CAST(NULL AS DATE), NULL, NULL, CAST(\"{part.currency}\" AS VARCHAR), "
                        f"NULL, NULL FROM part_{place}"
                    )
        parts.append(f"total AS (\n{self.values(metric, [], where, 'NOT EXISTS (SELECT 1 FROM part_1)')[0]}\n)")
        rows.insert(
            0,
            f"SELECT 'total' AS part, CAST(NULL AS DATE) AS period, CAST(NULL AS VARCHAR) AS key, "
            f"CAST(NULL AS VARCHAR) AS label, {currency()} AS currency, CAST({value} AS VARCHAR) AS value, "
            "CAST(NULL AS BIGINT) AS place FROM total",
        )
        shown, order = line, time
        if by:
            group = [by.element, *([by.label_element] if by.label_element else [])]
            shown, order = self.values(metric, group, where)[0], f"{value} DESC"
            points = self.values(metric, [time, *group], where)[0]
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
                f"SELECT 'point', CAST(p.{time} AS DATE), NULL, NULL, {currency('p.')}, CAST(p.{value} AS VARCHAR), r.place "
                f"FROM points AS p JOIN ranked AS r ON p.{key} IS NOT DISTINCT FROM r.{key} WHERE r.place <= {SERIES_MAX_COUNT}",
                "SELECT 'count', NULL, NULL, NULL, NULL, CAST(count(*) AS VARCHAR), NULL FROM ranked",
            ]
        used = [by, *(f.dimension for f in (*asked.filters, *(own for part in metric.parts for own in part.filters)))]
        for table, link in sorted({(d.table, d.link_key) for d in used if d and d.link_key}):
            rows.append(
                f"SELECT 'repeated', NULL, '{table}.{link}', NULL, NULL, CAST(count(*) AS VARCHAR), NULL FROM ("
                f'SELECT "{link}" FROM {quoted(table)} WHERE "{link}" IS NOT NULL GROUP BY "{link}" HAVING count(*) > 1)'
            )
        statement = "WITH " + ",\n".join(parts) + "\n" + "\nUNION ALL ".join(rows) + "\nORDER BY part, place, period"
        shown = f"{shown}\nORDER BY {order}"
        if metric.own is not None:  # a person reads the metric's name, unless a column beside it has the same
            taken = {time, *([by.element, by.label_element] if by else []), *(part.currency for part in metric.parts)}
            shown = shown.replace(VALUE, f'"{metric.name}{"_value" if metric.name in taken else ""}"')
        return {"sql": statement, "values": values, "shown": shown}


def written_in(sql: str, values: dict[str, str]) -> str:
    """The SQL with its parameters written as quoted texts, for the SQL editor.
    That refuses a template mark, so a value that has one is put together from two texts."""

    def text(value: str) -> str:
        quoted_text = "'" + value.replace("'", "''") + "'"
        parted = TEMPLATE_MARK.sub("{' || '", quoted_text)
        return quoted_text if parted == quoted_text else f"({parted})"

    return PARAMETER.sub(lambda found: text(values[found[0][1:]]), sql).strip()


def answer(asked: Question, rows: list[list], data: dict | None, sql: str, warnings: list[dict] | None = None) -> dict[str, object]:
    """The API's result, from the rows of Engine.plan()."""
    parts: dict[str, list[list]] = {name: [] for name in ("total", "line", "group", "point", "count", "repeated", "currency")}
    for part, *rest in rows:
        parts[part].append(rest)
    for _, key, _, _, count, _ in parts["repeated"]:
        if count != "0":
            raise Refused("key_not_unique", f"{key} is there more than once for {count} keys, so rows would count twice.")
    amounts = parts["currency"] or parts["total"]
    currencies = sorted({row[3] or "no currency" for row in amounts})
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
    if asked.metric.unit == "currency":
        unit["code"] = amounts[0][3] if amounts else None
    return {
        "metrics": [
            {"name": asked.metric.name, "unit": unit, "data": data, "warnings": warnings or [], "stage": asked.metric.stage}
        ],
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
