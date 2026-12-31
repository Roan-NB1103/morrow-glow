"""What people say about their tables, and the metrics and charts that they save
(ADR-0025, decisions 4 to 10). In the volume user-models, one JSON file each:

    meanings/SCHEMA/NAME.json   what a table means: key, date, columns to group by, links
    metrics/NAME.json           a metric: the form that the person filled in
    charts/ID.json              a chart: its settings, never its numbers
    previous/...                the file that a save replaced

From the first two, dbt's YAML is made in a temporary copy of the project, and
only there: the pipeline never sees them. The YAML holds checked names and no
text of a person, because dbt evaluates templates in it. A metric NAME is
own_NAME there, an average also filled_NAME (how many values it has), and a
ratio is not in it: metrics.py divides the numbers of its two parts.
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import re
import secrets
import sys
import tempfile
import threading
import traceback
from collections.abc import Callable
from pathlib import Path

import metrics
import saved_models
from metrics import Metric, Refused, bad, only

METRICS_MAX_COUNT = 200
CHARTS_MAX_COUNT = 200
TEXT_MAX_CHARS = 80  # a label or a chart's name, to fit a line
DESCRIPTION_MAX_CHARS = 500
COLUMNS_MAX_COUNT = 50  # of a key, to group by, or with links
VERSION_CHARS = 16  # of a hash: enough to tell saves apart
ID_BYTES = 6  # of a chart's random ID

CATEGORY = "Your metrics"
CHECKING = "The metrics are being checked after a start of the service: try again in a moment."
# A calculation -> MetricFlow's.
AGGREGATIONS = {
    "sum": "sum",
    "average": "sum",
    "smallest": "min",
    "largest": "max",
    "count": "count",
    "count_distinct": "count_distinct",
}
OF_NUMBERS = ("sum", "average", "smallest", "largest")
PERIOD_FIELDS = {"last": ("days",), "all": (), "year": ("year",), "dates": ("start", "end")}
LAST_DAYS = (7, 30, 90)  # days
CHART_KINDS = ("line", "bar", "rank", "table")

NUMBER = re.compile(r"(TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT|DECIMAL\(\d+,\d+\))")
GROUPABLE = re.compile(r"(VARCHAR|BOOLEAN|TINYINT|SMALLINT|INTEGER|BIGINT)")
KEYS = re.compile(r"(VARCHAR|DATE|TINYINT|SMALLINT|INTEGER|BIGINT)")
# What goes into SQL and YAML: names of these forms, also when a file from a backup says otherwise.
COLUMN = re.compile(r"[a-z_][a-z0-9_]*")
TABLE = re.compile(r"(silver|gold)\.[a-z][a-z0-9_]*")
NAME = re.compile(r"[a-z][a-z0-9_]*")
CHART_ID = re.compile(rf"[0-9a-f]{{{2 * ID_BYTES}}}")
YAML = "models/gold/_gold_models.yml"

Columns = dict[str, str]  # a table's columns: name -> DuckDB's type
Read = Callable[[dict], dict]  # one call of metric_query.py


def version_of(content: dict) -> str:
    return metrics.fingerprint(content)[:VERSION_CHARS]


def text(body: dict, name: str, limit: int, required: bool = True) -> str:
    value = body.get(name)
    if not isinstance(value, str) or len(value) > limit or required and not value.strip():
        raise bad(f"The field {name} is a text of {1 if required else 0} to {limit} characters.")
    return value.strip()


def names_in(pattern: re.Pattern[str], *names: str | None) -> None:
    for name in names:
        if name is not None and not (isinstance(name, str) and pattern.fullmatch(name)):
            raise bad(f"{name!r} is not a name that a table, a column or a metric can have.")


def filters_in(body: dict) -> list[dict]:
    found = [dict(entry) for entry in metrics.filters_in(body.get("filters", []))]
    if not all(isinstance(entry.get("dimension"), str) for entry in found):
        raise bad("A filter's dimension is a name.")
    return found


# --- The shape of what is stored; bodies and files are checked alike, because the volume can come from a backup.


def meaning_in(body: object) -> dict:
    only(body, "key", "date_column", "group_by", "links")
    found = {name: metrics.texts(body.get(name, []), name) for name in ("key", "group_by")}
    links = body.get("links", [])
    if not isinstance(links, list) or not all(isinstance(only(link, "column", "table"), dict) for link in links):
        raise bad("The field links is a list.")
    metrics.texts([part for link in links for part in (link.get("column"), link.get("table"))], "links")
    if not isinstance(body.get("date_column"), str | None):
        raise bad("The field date_column is a name or null.")
    names_in(COLUMN, *found["key"], *found["group_by"], body.get("date_column"), *(link["column"] for link in links))
    names_in(TABLE, *(link["table"] for link in links))
    for listed in (*found.values(), links):
        if len(listed) > COLUMNS_MAX_COUNT:
            raise bad(f"A list has at most {COLUMNS_MAX_COUNT} entries.")
    return {"key": found["key"], "date_column": body.get("date_column"), "group_by": found["group_by"], "links": links}


def form_in(body: object) -> dict:
    only(body, "label", "description", "table", "calculation", "column", "unit", "parts", "filters")
    calculation, unit = body.get("calculation"), body.get("unit")
    form = {
        "label": text(body, "label", TEXT_MAX_CHARS),
        "description": text({"description": "", **body}, "description", DESCRIPTION_MAX_CHARS, required=False),
        "table": body.get("table"),
        "calculation": calculation,
        "column": body.get("column"),
        "unit": unit and dict(only(unit, "kind", "column")),
        "parts": body.get("parts"),
        "filters": filters_in(body),
    }
    ratio = calculation == "ratio"
    if not ratio and calculation not in tuple(AGGREGATIONS):
        raise bad(f"The calculation is one of {', '.join([*AGGREGATIONS, 'ratio'])}.")
    names_in(TABLE, form["table"])
    names_in(COLUMN, form["column"], (form["unit"] or {}).get("column"))
    if ratio:
        if form["table"] is not None or form["column"] is not None or form["filters"]:
            raise bad("A ratio has parts, and neither a table, a column nor filters.")
        if len(metrics.texts(form["parts"], "parts")) != 2:  # noqa: PLR2004 - dividend and divisor
            raise bad("A ratio has two parts.")
        if unit not in (None, {"kind": "percentage"}):
            raise bad("The unit of a ratio is a percentage or left out.")
        return form
    if not isinstance(form["table"], str) or form["parts"] is not None:
        raise bad("A metric has a table; only a ratio has parts.")
    if isinstance(form["column"], str) == (calculation == "count"):
        raise bad("A number of rows has no column; every other calculation has one.")
    if calculation in OF_NUMBERS:
        kind, column = (unit or {}).get("kind"), (unit or {}).get("column")
        if kind not in ("number", "currency") or isinstance(column, str) != (kind == "currency"):
            raise bad("The unit is a number, or a currency with the column that has it.")
    elif unit is not None:
        raise bad("A count has no unit.")
    return form


def settings_in(body: object) -> dict:
    only(body, "name", "metric", "grain", "period", "dimension", "filters", "chart")
    period = body.get("period")
    kind = period.get("kind") if isinstance(period, dict) else None
    if not isinstance(kind, str) or kind not in PERIOD_FIELDS:
        raise bad(f"The period's kind is one of {', '.join(PERIOD_FIELDS)}.")
    only(period, "kind", *PERIOD_FIELDS[kind])
    if kind == "last" and period.get("days") not in LAST_DAYS:
        raise bad(f"The last days are one of {', '.join(map(str, LAST_DAYS))}.")
    if kind == "year" and (type(period.get("year")) is not int or not datetime.MINYEAR <= period["year"] <= datetime.MAXYEAR):
        raise bad("The year is a number like 2026.")
    if kind == "dates" and metrics.day_of(period, "start") > metrics.day_of(period, "end"):
        raise Refused("invalid_period", "The period starts after its end.")
    if not isinstance(body.get("metric"), str) or not isinstance(body.get("dimension"), str | None):
        raise bad("The metric is a name, and the dimension a name or null.")
    if body.get("grain") not in metrics.GRAINS or body.get("chart") not in CHART_KINDS:
        raise bad(f"The grain is one of {', '.join(metrics.GRAINS)}, and the chart one of {', '.join(CHART_KINDS)}.")
    return {
        "name": text(body, "name", TEXT_MAX_CHARS),
        "metric": body["metric"],
        "grain": body["grain"],
        "period": dict(period),
        "dimension": body.get("dimension"),
        "filters": filters_in(body),
        "chart": body["chart"],
    }


def chart_in(content: object) -> dict[str, object]:
    """A chart as it is stored: its settings, and the definition that it was saved with."""
    if not isinstance(content, dict):
        raise Refused("invalid_body", "A chart is an object.")
    settings = settings_in({name: value for name, value in content.items() if name != "definition"})
    return {**settings, "definition": content.get("definition")}


# --- The files.


def file(kind: str, name: str) -> Path:
    return saved_models.MODELS / kind / f"{name.replace('.', '/')}.json"


FILE_MAX_BYTES = saved_models.shared("MG_MODEL_SQL_MAX_BYTES")  # a backup refuses a larger file (archive.py)
FILES = {"meanings": ("*/*.json", TABLE), "metrics": ("*.json", NAME), "charts": ("*.json", CHART_ID)}


def stored(kind: str, shape: Callable[[object], dict]) -> dict[str, dict]:
    """The files of a kind by name. One that is not of its shape is left out, and stays where it is."""
    root, found = saved_models.MODELS / kind, {}
    pattern, names = FILES[kind]
    for path in sorted(root.glob(pattern)):
        name = ".".join(path.relative_to(root).with_suffix("").parts)
        try:
            names_in(names, name)
            content = json.loads(path.read_text(encoding="utf-8"))
            json.dumps(content, ensure_ascii=False).encode()  # half a character would break every answer that has it
            found[name] = shape(content)
        except (Refused, ValueError, OSError, RecursionError) as error:
            print(f"{path} is left out: {error}", file=sys.stderr, flush=True)
    return found


def write(kind: str, name: str, content: dict) -> None:
    path, text = file(kind, name), json.dumps(content, indent=2, ensure_ascii=False) + "\n"  # spaces
    if len(text.encode()) > FILE_MAX_BYTES:
        raise Refused("too_large", f"The texts and filter values take more than {FILE_MAX_BYTES} bytes: choose fewer values.")
    if path.is_file():
        saved_models.replace(saved_models.PREVIOUS / path.relative_to(saved_models.MODELS), path.read_text(encoding="utf-8"))
    saved_models.replace(path, text)


def remove(kind: str, name: str) -> None:
    path = file(kind, name)
    path.unlink(missing_ok=True)
    (saved_models.PREVIOUS / path.relative_to(saved_models.MODELS)).unlink(missing_ok=True)


# --- The YAML.


def entity_of(table: str) -> str:
    """MetricFlow's name for the rows of a person's table: gold_orders."""
    return table.replace(".", "_")


def dimension_in(column: str) -> str:
    """MetricFlow's name for a column; without a prefix one named `month` fails."""
    return f"col_{column}"


class Project:
    """The dbt YAML of the project with people's meanings and metrics, in memory."""

    def __init__(self, base: metrics.Engine) -> None:
        import yaml  # in the pipeline image

        self.project = yaml.safe_load((saved_models.PROJECT / YAML).read_text(encoding="utf-8"))
        self.base, self.own = base, {}

    def key_of(self, table: str) -> tuple[str, str] | None:
        """The entity and the column by which others can link to the table."""
        if table in self.own:
            key = next((c["name"] for c in self.own[table]["columns"] if c.get("entity", {}).get("type") == "primary"), None)
            return key and (entity_of(table), key)
        found = metrics.key_of(self.base.tables[table]) if table in self.base.tables else None
        return found and (found["name"], found["expr"])

    def add_table(self, table: str, meaning: dict) -> None:
        """The table without its links: those are added when every table is there."""
        key, date = meaning["key"], meaning["date_column"]
        names = dict.fromkeys(
            [*key, *([date] if date else []), *meaning["group_by"], *(link["column"] for link in meaning["links"])]
        )
        columns = {name: {"name": name} for name in names}
        model = {
            "name": saved_models.dbt_name(table),
            "config": {"alias": table.partition(".")[2], "schema": table.partition(".")[0]},
            "columns": list(columns.values()),
            "semantic_model": {"enabled": True},
        }
        if date:
            columns[date] |= {"granularity": "day", "dimension": {"type": "time", "name": dimension_in(date)}}
            model["agg_time_dimension"] = dimension_in(date)
        for name in meaning["group_by"]:
            columns[name]["dimension"] = {"type": "categorical", "name": dimension_in(name)}
        if len(key) == 1:
            columns[key[0]]["entity"] = {"name": entity_of(table), "type": "primary"}
            if key[0] != date:
                # Whoever links to this table can group by its key.
                chosen = {"names_entity": True, "hidden": key[0] not in meaning["group_by"]}
                columns[key[0]]["dimension"] = {
                    "type": "categorical",
                    "name": dimension_in(key[0]),
                    "config": {"meta": chosen},
                }
        else:
            model["primary_entity"] = entity_of(table)
        self.own[table] = model

    def link(self, table: str, links: list[dict]) -> None:
        for link in links:
            column = next(c for c in self.own[table]["columns"] if c["name"] == link["column"])
            column["entity"] = {"name": self.key_of(link["table"])[0], "type": "foreign"}

    def model(self, table: str) -> dict:
        if table in self.own:
            return self.own[table]
        name = table.partition(".")[2]
        return next(m for m in self.project["models"] if table in self.base.tables and m["name"] == name)

    def currency(self, table: str, column: str) -> str:
        """MetricFlow's name for the column; it is made known if the table's meaning does not have it."""
        if table in self.own:
            entity = entity_of(table)
        else:
            key, _ = self.key_of(table)
            entity = key
            for dimension in self.base.tables[table]["dimensions"]:
                if dimension["expr"] == column and dimension["type"] == "categorical":
                    return f"{entity}__{dimension['name']}"
        columns = self.model(table)["columns"]
        entry = next((c for c in columns if c["name"] == column), None)
        if entry is None:
            columns.append(entry := {"name": column})
        entry.setdefault("dimension", {"type": "categorical", "name": dimension_in(column), "config": {"meta": {"hidden": True}}})
        return f"{entity}__{entry['dimension']['name']}"

    def add_metric(self, name: str, form: dict) -> None:
        unit = {"kind": "count"} if form["unit"] is None else {"kind": form["unit"]["kind"]}
        if unit["kind"] == "currency":
            unit["dimension"] = self.currency(form["table"], form["unit"]["column"])

        def made(prefix: str, aggregation: str, expression: str, of: dict) -> dict:
            config = {"meta": {"category": CATEGORY, "unit": of}}
            return {"name": prefix + name, "type": "simple", "agg": aggregation, "expr": expression, "config": config}

        listed = self.model(form["table"]).setdefault("metrics", [])
        listed.append(made("own_", AGGREGATIONS[form["calculation"]], form["column"] or "1", unit))
        if form["calculation"] == "average":
            listed.append(made("filled_", "count", form["column"], {"kind": "count"}))

    def manifest(self) -> str:
        """dbt's semantic manifest of it. A person's table is a stub here, so an error in its SQL does not matter."""
        import yaml

        with tempfile.TemporaryDirectory(prefix="metrics-") as directory:
            copy = Path(directory)
            custom = saved_models.copy_project(copy, [])
            (copy / YAML).write_text(yaml.safe_dump(self.project, sort_keys=False), encoding="utf-8")
            for model in self.own.values():
                (custom / f"{model['name']}.sql").write_text("select 1 as stub\n", encoding="utf-8")
                content = json.dumps({"version": self.project["version"], "models": [model]})
                (custom / f"{model['name']}.yml").write_text(content, encoding="utf-8")
            # Its exit status counts: dbt can write a manifest although it failed (tested).
            saved_models.dbt(copy, "parse")
            return (copy / "target/semantic_manifest.json").read_text(encoding="utf-8")


def composed(name: str, form: dict, known: dict[str, Metric], made: dict[str, Metric]) -> Metric:
    """A person's metric, from what MetricFlow has of it. `known` are all metrics so far, by their API names."""
    common = {
        "name": name,
        "label": form["label"],
        "description": form["description"],
        "category": CATEGORY,
        "own": {"form": form, "version": version_of(form)},
    }
    if form["calculation"] != "ratio":
        raw = made[f"own_{name}"]
        filters = tuple(metrics.filters_of(raw, form["filters"]))
        parts = (dataclasses.replace(raw.parts[0], filters=filters),)
        if form["calculation"] == "average":
            parts += (dataclasses.replace(made[f"filled_{name}"].parts[0], filters=filters),)
        sign = metrics.fingerprint(raw.fingerprint, form["calculation"], form["filters"])
        countable = raw.countable and form["calculation"] != "average"
        return dataclasses.replace(raw, **common, parts=parts, countable=countable, fingerprint=sign)
    dividend, divisor = (part_of(known, part) for part in form["parts"])
    alike = dividend.unit == divisor.unit
    if form["unit"] and not alike:
        raise Refused("invalid_definition", "A percentage needs two parts of the same kind: two amounts or two counts.")
    unit = "percentage" if form["unit"] else "currency" if dividend.unit == "currency" and not alike else "number"
    return Metric(
        **common,
        unit=unit,
        parts=(*dividend.parts, *divisor.parts),
        dimensions={key: d for key, d in dividend.dimensions.items() if divisor.dimensions.get(key) == d},
        fingerprint=metrics.fingerprint(dividend.fingerprint, divisor.fingerprint, unit),
    )


def part_of(known: dict[str, Metric], name: str) -> Metric:
    if name not in known:
        raise Refused("invalid_definition", f"Its part {name} does not exist or has a problem.")
    if not known[name].countable:
        raise Refused("invalid_definition", f"{name} cannot be a part of a ratio: only a sum or a count can.")
    return known[name]


# --- What is known, and the changes.


class Own:
    """People's definitions beside the project's. The engine is replaced only by a complete one."""

    def __init__(self) -> None:
        self.base: metrics.Engine | None = None
        self.engine: metrics.Engine | None = None
        self.meanings: dict[str, dict] = {}
        self.forms: dict[str, dict] = {}
        self.charts: dict[str, dict] = {}
        # (kind, name) -> why it cannot be used.
        self.problems: dict[tuple[str, str], str] = {}
        self.ready = False

    def start(self, manifest: str) -> None:
        """With the project's own metrics, at once; people's are checked beside the requests."""
        self.engine = self.base = metrics.Engine(manifest)
        self.meanings, self.forms = stored("meanings", meaning_in), stored("metrics", form_in)
        self.charts = stored("charts", chart_in)
        for table in [table for table in self.meanings if table in self.base.tables]:
            print(f"what a person said {table} means is left out: the project says it now", file=sys.stderr, flush=True)
            del self.meanings[table]
        self.problems = {(kind, name): CHECKING for kind, of in (("meaning", self.meanings), ("metric", self.forms)) for name in of}
        if not self.problems:
            self.ready = True
            return
        threading.Thread(target=self.check, daemon=True).start()

    def check(self) -> None:
        try:
            found = self.usable()
        except Exception:  # noqa: BLE001 - the project's metrics keep working
            print(f"people's metrics could not be checked:\n{traceback.format_exc()}", file=sys.stderr, flush=True)
            found = self.base, dict.fromkeys(self.problems, "It could not be checked. Save it again to use it.")
        self.engine, self.problems = found
        self.ready = True

    def usable(self, good: list[tuple[str, str]] | None = None) -> tuple[metrics.Engine, dict[tuple[str, str], str]]:
        """The engine with everything that works, and the reasons for the rest. All
        together first; only if that fails, the bad ones are searched by halves.
        What is known to be `good` is not tried again."""
        good = list(good or [])
        problems: dict[tuple[str, str], str] = {}
        there = {table: set(saved_models.declared_columns(table)) for table in saved_models.saved()}
        for table, meaning in self.meanings.items():
            needed = {*meaning["key"], *meaning["group_by"], *(link["column"] for link in meaning["links"])}
            needed |= {meaning["date_column"]} - {None}
            if table not in there or (gone := sorted(needed - there[table])):
                problems["meaning", table] = f"{table} is gone." if table not in there else f"{table} has no column {gone[0]}."
        for name, form in self.forms.items():
            needed = {form["column"], (form["unit"] or {}).get("column")} - {None}
            if form["table"] in there and (gone := sorted(needed - there[form["table"]])):
                problems["metric", name] = f"{form['table']} has no column {gone[0]}."
            if name in self.base.metrics:
                problems["metric", name] = f"The project has a metric named {name} now, so yours is not used. Delete yours."
            elif taken := [part for part in form["parts"] or [] if part in self.base.metrics and part in self.forms]:
                problems["metric", name] = f"The project has a metric named {taken[0]} now: change what this one divides."
        wanted = [("meaning", table) for table in self.meanings if ("meaning", table) not in problems]
        usable = [name for name in self.forms if ("metric", name) not in problems]
        wanted += [("metric", name) for name in sorted(usable, key=lambda n: self.forms[n]["calculation"] == "ratio")]
        wanted = [item for item in wanted if item not in good]
        engine = self.engine if good else self.base

        def attempt(more: list[tuple[str, str]]) -> None:
            nonlocal engine
            try:
                engine = self.built([*good, *more])
                good.extend(more)
            except Refused as error:
                if len(more) == 1:
                    problems[more[0]] = str(error)
                    return
                half = len(more) // 2  # of the ones to try
                attempt(more[:half])
                attempt(more[half:])

        if wanted:
            attempt(wanted)
        # One can have failed only because what it needs came after it: again, together with that.
        waiting, found = [item for item in wanted if item in problems], True
        while waiting and found:
            found = False
            for item in waiting:
                more = [other for other in waiting if other in problems and (other == item or other in self.needed(item))]
                if item not in problems or not any(self.needs(item, *other) for other in wanted):
                    continue
                try:
                    engine = self.built([*good, *sorted(more, key=wanted.index)])
                except Refused as error:
                    problems[item] = str(error)
                    continue
                good.extend(more)
                found = True
                for one in more:
                    del problems[one]
            waiting = [item for item in waiting if item in problems]
        return engine, problems

    def needed(self, item: tuple[str, str]) -> list[tuple[str, str]]:
        """What this meaning or metric needs, directly or not."""
        items = [("meaning", n) for n in self.meanings] + [("metric", n) for n in self.forms]
        found, todo = [], [item]
        while todo:
            user = todo.pop()
            more = [other for other in items if other not in found and self.needs(user, *other)]
            found += more
            todo += more
        return found

    def built(self, items: list[tuple[str, str]], changed: dict[tuple[str, str], dict] | None = None) -> metrics.Engine:
        """The engine with these of people's meanings and metrics, or the reason why one cannot be."""
        changed = changed or {}
        meanings = {name: changed.get((kind, name)) or self.meanings[name] for kind, name in items if kind == "meaning"}
        forms = {name: changed.get((kind, name)) or self.forms[name] for kind, name in items if kind == "metric"}
        project = Project(self.base)
        for table, meaning in meanings.items():
            project.add_table(table, meaning)
        for table, meaning in meanings.items():
            for link in meaning["links"]:
                if not project.key_of(link["table"]):
                    raise Refused("invalid_meaning", f"{table} links to {link['table']}, which has no key of one column.")
            project.link(table, meaning["links"])
        for name, form in forms.items():
            if form["calculation"] == "ratio":
                continue
            if form["table"] not in project.own and form["table"] not in self.base.tables:
                raise Refused("invalid_definition", f"{form['table']} has no meaning yet: say first what its columns are.")
            if "agg_time_dimension" not in project.model(form["table"]):
                raise Refused("invalid_definition", f"{form['table']} has no date column, so it can have no metrics.")
            project.add_metric(name, form)
        try:
            engine = metrics.Engine(project.manifest())
            for form_name in (n for n, f in forms.items() if f["calculation"] != "ratio"):
                engine.sql(f"own_{form_name}", ["metric_time__day"], [])
        except saved_models.DbtError as error:
            raise Refused("invalid_definition", str(error)) from None
        except Exception as error:  # noqa: BLE001 - MetricFlow raises many kinds; all mean that it refuses a definition
            print(traceback.format_exc(), file=sys.stderr, flush=True)
            raise Refused("invalid_definition", f"The metrics engine refuses it: {str(error).strip().splitlines()[0]}") from None
        made = {name: m for name, m in engine.metrics.items() if name not in self.base.metrics}
        engine.metrics = dict(self.base.metrics)
        for name, form in sorted(forms.items(), key=lambda entry: entry[1]["calculation"] == "ratio"):
            try:
                engine.metrics[name] = composed(name, form, engine.metrics, made)
            except Refused as error:
                raise Refused(error.code, f"{name}: {error}" if ("metric", name) not in changed else str(error)) from None
        return engine

    def change(self, kind: str, name: str, content: dict) -> metrics.Engine:
        """The engine after a save, tried with those that are known to
        be good: a change that breaks one of them is refused, and the reason names it."""
        self.wait_for_check()
        items = [("meaning", n) for n in self.meanings] + [("metric", n) for n in self.forms]
        items = [item for item in items if item not in self.problems and item != (kind, name)]
        try:
            return self.built([*items, (kind, name)], {(kind, name): content})
        except Refused as error:
            if (kind, name) not in self.problems and error.code in ("invalid_definition", "unknown_dimension", "invalid_meaning"):
                self.blame(kind, name, content, items, error)
            raise

    def wait_for_check(self) -> None:
        """Nothing changes while the check at start reads it."""
        if not self.ready:
            raise Refused("metrics_unavailable", CHECKING)

    def blame(self, kind: str, name: str, content: dict, items: list[tuple[str, str]], error: Refused) -> None:
        """Whether a change is bad itself, or another one needs what it takes away."""
        needing = [item for item in items if self.needs(item, kind, name)]
        if not needing:
            return
        alone = [item for item in items if item not in self.reached(needing, items)]
        self.built([*alone, (kind, name)], {(kind, name): content})
        users = ", ".join(user for _, user in needing)
        raise Refused("in_use", f"{name} is used by {users}, and after this change not all of it would work. {error}")

    def needs(self, item: tuple[str, str], kind: str, name: str) -> bool:
        of, user = item
        if of == "meaning":
            return kind == "meaning" and any(link["table"] == name for link in self.meanings[user]["links"])
        form = self.forms[user]
        if kind == "metric":
            return name in (form["parts"] or [])
        return form["table"] == name or any(f["dimension"].rpartition(".")[0] == name for f in form["filters"])

    def reached(self, needing: list[tuple[str, str]], items: list[tuple[str, str]]) -> list[tuple[str, str]]:
        found, todo = list(needing), list(needing)
        while todo:
            kind, name = todo.pop()
            for item in items:
                if item not in found and self.needs(item, kind, name):
                    found.append(item)
                    todo.append(item)
        return found

    def users(self, kind: str, name: str) -> list[str]:
        """What needs a meaning or a metric: the names of metrics and tables."""
        items = [("meaning", n) for n in sorted(self.meanings)] + [("metric", n) for n in sorted(self.forms)]
        return [n for k, n in items if (k, n) != (kind, name) and self.needs((k, n), kind, name)]

    def is_current(self, now: dict | None, version: object, body: dict) -> bool:
        """Whether the same is stored already. Refused when another tab saved meanwhile."""
        if now == body:
            return True
        if version != (now and version_of(now)):
            raise Refused(
                "changed_meanwhile",
                "This was changed or deleted since you opened it. Open it again to see how it is now."
                if version
                else "This name is in use. Choose another one, or open the existing one to change it.",
            )
        return False

    # --- Tables.

    def save_meaning(self, table: str, body: dict, columns: Columns, read: Read) -> None:
        body = dict(body)
        version = body.pop("version", None)
        meaning = meaning_in(body)
        if table in self.base.tables:
            raise Refused("table_declared", f"The project says what {table} means.")
        if self.is_current(self.meanings.get(table), version, meaning) and ("meaning", table) not in self.problems:
            return
        self.check_meaning(table, meaning, columns, read)
        engine = self.change("meaning", table, meaning)
        write("meanings", table, meaning)
        self.meanings[table] = meaning
        self.problems.pop(("meaning", table), None)
        self.engine = engine
        self.retry()

    def check_meaning(self, table: str, meaning: dict, columns: Columns, read: Read) -> None:
        def refused(detail: str) -> Refused:
            return Refused("invalid_meaning", detail)

        key, date, group_by, links = meaning.values()
        linked = [link["column"] for link in links]
        for name in (*key, *([date] if date else []), *group_by, *linked):
            if name not in columns:
                raise refused(f"{table} has no column {name}. Run its pipeline first if you have just added it.")
            if "__" in name or "__" in table:
                raise refused("The metrics engine cannot use a table or a column with two underscores in a row in its name.")
        for listed, what in ((key, "key"), (group_by, "columns to group by"), (linked, "links")):
            if len(set(listed)) != len(listed):
                raise refused(f"A column is there twice in the {what}.")
        if date and columns[date] != "DATE":
            raise refused(f"{date} is not a column of type DATE. Add one to the model, for example cast({date} as date).")
        if date in group_by:
            raise refused(f"{date} is the date column: the charts group by day, week and month themselves.")
        for name in group_by:
            if not GROUPABLE.fullmatch(columns[name]):
                raise refused(f"{name} has the type {columns[name]}; group by a text, a whole number or a yes/no.")
        if len({link["table"] for link in links}) != len(links):
            raise refused("Two links go to the same table. Only one can.")
        reads = {}
        for link in links:
            if link["table"] == table:
                raise refused("A table cannot be linked to itself.")
            target = self.link_targets().get(link["table"])
            if target is None:
                raise refused(f"{link['table']} cannot be linked to: say first which one column is its key.")
            if link["column"] in key and len(key) == 1:
                raise refused(f"{link['column']} is the key; it cannot be a link too.")
            reads[link["table"]] = f'SELECT typeof(any_value("{target}")) FROM {metrics.quoted(link["table"])}'
        if key:
            names = ", ".join(f'"{name}"' for name in key)
            empty = " OR ".join(f'"{name}" IS NULL' for name in key)
            of = metrics.quoted(table)
            reads["key"] = (
                f"SELECT count(*) FILTER (WHERE {empty}), "
                f"(SELECT count(*) FROM (SELECT 1 FROM {of} GROUP BY {names} HAVING count(*) > 1)) FROM {of}"
            )
        found = read({"reads": reads})["reads"] if reads else {}
        for link in links:
            kind = found[link["table"]][0][0]
            if kind not in ('"NULL"', "NULL", columns[link["column"]]):
                raise refused(f"{link['column']} has the type {columns[link['column']]}, the key of {link['table']} {kind}.")
        if key and (found["key"][0][0] or found["key"][0][1]):
            empty, repeated = found["key"][0]
            why = f"{empty} rows have no value" if empty else f"{repeated} keys are there more than once"
            raise refused(f"{', '.join(key)} does not identify a row: {why}.")

    def link_targets(self) -> dict[str, str]:
        """The tables that others can link to, and their key column."""
        found = {table: key["expr"] for table, model in self.base.tables.items() if (key := metrics.key_of(model))}
        own = {t: m["key"][0] for t, m in self.meanings.items() if len(m["key"]) == 1 and ("meaning", t) not in self.problems}
        return {**found, **own}

    def delete_meaning(self, table: str) -> None:
        if table in self.base.tables:
            raise Refused("table_declared", f"The project says what {table} means.")
        if table not in self.meanings:
            raise Refused("meaning_not_found", f"Nobody has said what {table} means.")
        self.wait_for_check()
        if users := self.users("meaning", table):
            raise Refused("in_use", f"{', '.join(users)} use what {table} means: change or delete them first.")
        remove("meanings", table)
        del self.meanings[table]
        self.problems.pop(("meaning", table), None)

    def propose(self, table: str, columns: Columns, read: Read) -> dict[str, object]:
        """What the data suggests. Chance makes columns unique too, so nothing of it is assumed."""
        of = metrics.quoted(table)
        keys = [name for name, kind in columns.items() if KEYS.fullmatch(kind)]
        counts = "".join(f', count("{name}"), count(DISTINCT "{name}")' for name in keys)
        targets = {other: key for other, key in self.link_targets().items() if other != table}
        types = {other: f'SELECT typeof(any_value("{key}")) FROM {metrics.quoted(other)}' for other, key in targets.items()}
        first = read({"reads": {"counts": f"SELECT count(*){counts} FROM {of}", **types}})["reads"]
        rows, *found = first["counts"][0]
        filled = dict(zip(keys, zip(found[::2], found[1::2], strict=True), strict=True))  # two counts for each
        pairs = [
            (name, other) for other in targets for name, kind in columns.items() if first[other][0][0] == kind and filled[name][0]
        ]
        matched = {
            f"{name} {other}": f'SELECT count(*) FROM {of} WHERE "{name}" IS NOT NULL AND "{name}" NOT IN '
            f'(SELECT "{targets[other]}" FROM {metrics.quoted(other)} WHERE "{targets[other]}" IS NOT NULL)'
            for name, other in pairs
        }
        missing = read({"reads": matched})["reads"] if matched else {}
        links = [
            {"column": name, "table": other, "unmatched": count}
            for name, other in pairs
            if (count := missing[f"{name} {other}"][0][0]) == 0 or name == targets[other]
        ]
        links.sort(key=lambda link: (link["unmatched"] > 0, link["column"] != targets[link["table"]], link["table"]))
        return {
            "rows": rows,
            "keys": [name for name in keys if rows and filled[name] == (rows, rows)],
            "dates": [name for name, kind in columns.items() if kind == "DATE"],
            "group_by": [name for name, kind in columns.items() if GROUPABLE.fullmatch(kind)],
            "links": links,
        }

    def tables(self, columns: dict[str, Columns]) -> list[dict[str, object]]:
        """The project's tables that have a meaning, and every saved model."""
        declared = {table: self.declared(model) for table, model in self.base.tables.items()}
        listed = []
        for table in sorted({*declared, *saved_models.saved()}):
            meaning = declared.get(table) or self.meanings.get(table)
            model = self.engine.tables.get(table) if meaning else None
            dimensions = metrics.dimensions_of(model, list(self.engine.tables.values())).values() if model else ()
            listed.append(
                {
                    "table": table,
                    "declared": table in declared,
                    "description": self.base.tables[table]["description"] if table in declared else None,
                    "built": table in columns,
                    "meaning": meaning,
                    "version": version_of(meaning) if meaning and table not in declared else None,
                    "problem": self.problems.get(("meaning", table)),
                    "columns": [{"name": name, "type": kind} for name, kind in columns.get(table, {}).items()],
                    "dimensions": [{"name": d.name, "label": d.label} for d in dimensions],
                    "filters": self.starting_filters(table) if table in declared else [],
                }
            )
        return listed

    def declared(self, model: dict) -> dict:
        """The meaning that the project's YAML gives a table."""
        primary = {key["name"]: table for table, other in self.base.tables.items() if (key := metrics.key_of(other))}
        table, key = metrics.table_of(model), metrics.key_of(model)
        dates = [m.parts[0].date_column for m in self.base.metrics.values() if m.tables == [table]]
        return {
            "key": [key["expr"]] if key else [],
            "date_column": dates[0] if dates else None,
            "group_by": [d["expr"] for d in model["dimensions"] if d["type"] == "categorical"],
            "links": [
                {"column": e["expr"], "table": primary[e["name"]]}
                for e in model["entities"]
                if e["type"] == "foreign" and e["name"] in primary
            ],
        }

    def starting_filters(self, table: str) -> list[dict[str, object]]:
        """The filters that a new metric starts with, from the project's YAML (`leave_out`)."""
        return [
            {"dimension": f"{table}.{d['expr']}", "operator": "none_of", "values": values}
            for d in self.base.tables[table]["dimensions"]
            if (values := metrics.meta(d).get("leave_out"))
        ]

    # --- Metrics.

    def save_metric(self, name: str, body: dict, columns: dict[str, Columns], read: Read) -> None:
        body = dict(body)
        version = body.pop("version", None)
        form = form_in(body)
        if name in self.base.metrics:
            raise Refused("metric_name_taken", f"{name} is a metric of the project: save under another name.")
        if self.is_current(self.forms.get(name), version, form) and ("metric", name) not in self.problems:
            return
        if name not in self.forms and len(self.forms) >= METRICS_MAX_COUNT:
            raise Refused("too_many", f"There are {METRICS_MAX_COUNT} metrics already: delete one first.")
        if form["calculation"] != "ratio":
            self.check_columns(form, columns.get(form["table"]))
        elif name in form["parts"]:
            raise Refused("invalid_definition", "A ratio cannot be a part of itself.")
        engine = self.change("metric", name, form)
        self.try_out(engine, engine.metrics[name], read)
        write("metrics", name, form)
        self.forms[name] = form
        self.problems.pop(("metric", name), None)
        self.engine = engine
        self.retry()

    def check_columns(self, form: dict, columns: Columns | None) -> None:
        def refused(detail: str) -> Refused:
            return Refused("invalid_definition", detail)

        if columns is None:
            raise Refused("table_not_built", f"{form['table']} is not built yet: run its pipeline first.")
        unit = form["unit"] or {}
        for name in (form["column"], unit.get("column")):
            if name is not None and name not in columns:
                raise refused(f"{form['table']} has no column {name}.")
        if form["calculation"] in OF_NUMBERS and not NUMBER.fullmatch(columns[form["column"]]):
            raise refused(
                f"{form['column']} has the type {columns[form['column']]}; this needs a whole number or a decimal, which stay exact."
            )
        if unit.get("column") and columns[unit["column"]] != "VARCHAR":
            raise refused(f"{unit['column']} is not a text, so it cannot hold a currency like USD.")

    def try_out(self, engine: metrics.Engine, metric: Metric, read: Read) -> None:
        """Plans the metric's query with each of its dimensions: wrong columns show only there."""
        day = datetime.date(2000, 1, 1)  # any day: nothing is run
        tried = []
        for dimension in (None, *metric.dimensions.values()):
            plan = engine.plan(metrics.Question(metric, dimension, "day", day, day, []))
            tried.append({"sql": plan["sql"], "values": plan["values"]})
        read({"tried": tried})

    def delete_metric(self, name: str) -> None:
        if name in self.base.metrics and name not in self.forms:
            raise Refused("metric_name_taken", f"{name} is a metric of the project.")
        self.wait_for_check()
        if name not in self.forms:
            raise Refused("metric_not_found", f"No metric of yours is named {name}.")
        if users := self.users("metric", name):
            raise Refused(
                "in_use", f"{name} is a part of {', '.join(users)}: change or delete {'it' if len(users) == 1 else 'them'} first."
            )
        remove("metrics", name)
        del self.forms[name]
        self.problems.pop(("metric", name), None)
        if name not in self.base.metrics:
            self.engine.metrics.pop(name, None)
        self.retry()

    def retry(self) -> None:
        """After a save, one with a problem may work again, such as the ratio of a metric that was repaired."""
        if self.problems:
            items = [("meaning", n) for n in self.meanings] + [("metric", n) for n in self.forms]
            self.engine, self.problems = self.usable([item for item in items if item not in self.problems])

    def broken(self) -> list[dict[str, object]]:
        """The definitions of the metrics that cannot be used, each with its problem."""
        return [
            {
                **metrics.definition(
                    Metric(name, form["label"], form["description"], CATEGORY, (form["unit"] or {"kind": "count"})["kind"], (),
                           own={"form": form, "version": version_of(form)}),
                    None, self.problems["metric", name],
                ),
                "table": form["table"],
                "stage": "in_development" if form["calculation"] in ("average", "ratio") else None,
            }
            for name, form in self.forms.items()
            if ("metric", name) in self.problems
        ]  # fmt: skip

    # --- Charts.

    def chart(self, chart_id: str) -> dict[str, object]:
        saved = dict(self.charts[chart_id])
        definition, problem = saved.pop("definition"), None
        metric = self.engine.metrics.get(saved["metric"])
        if metric is None:
            why = self.problems.get(("metric", saved["metric"]))
            problem = why or f"The metric {saved['metric']} was deleted."
        else:
            for name in (saved["dimension"], *(f["dimension"] for f in saved["filters"])):
                if name is not None and name not in metric.dimensions:
                    problem = f"{metric.label} can no longer be grouped or filtered by {name}."
        changed = metric is not None and metric.fingerprint != definition
        return {"id": chart_id, "version": version_of(saved), **saved, "problem": problem, "definition_changed": changed}

    def save_chart(self, chart_id: str | None, body: dict) -> dict[str, object]:
        body = dict(body)
        version = body.pop("version", None)
        try:
            settings = settings_in(body)
        except Refused as error:
            raise error if error.code == "invalid_body" else Refused("invalid_chart", str(error)) from None
        if chart_id is not None:
            if chart_id not in self.charts:
                raise Refused("chart_not_found", "This chart was deleted.")
            now = {k: v for k, v in self.charts[chart_id].items() if k != "definition"}
            self.is_current(now, version, settings)
        elif len(self.charts) >= CHARTS_MAX_COUNT:
            raise Refused("too_many", f"There are {CHARTS_MAX_COUNT} charts already: delete one first.")
        if any(c["name"].casefold() == settings["name"].casefold() for key, c in self.charts.items() if key != chart_id):
            raise Refused("chart_name_taken", f"There is a chart named {settings['name']} already.")
        metric = self.engine.metrics.get(settings["metric"])
        if metric is None:
            raise Refused("invalid_chart", f"The metric {settings['metric']} does not exist or has a problem.")
        try:
            metrics.filters_of(metric, settings["filters"])
            if settings["dimension"] is not None:
                metrics.dimension_of(metric, settings["dimension"])
        except Refused as error:
            raise Refused("invalid_chart", str(error)) from None
        chart_id = chart_id or secrets.token_hex(ID_BYTES)
        saved = {**settings, "definition": metric.fingerprint}
        write("charts", chart_id, saved)
        self.charts[chart_id] = saved
        return self.chart(chart_id)

    def delete_chart(self, chart_id: str) -> None:
        if chart_id not in self.charts:
            raise Refused("chart_not_found", "This chart was deleted.")
        remove("charts", chart_id)
        del self.charts[chart_id]
