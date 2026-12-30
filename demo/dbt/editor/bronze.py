"""Own Silver tables from Bronze (ADR-0026): what the editor knows about one
Bronze table, the SQL it proposes for it, and what it checks before a save.

    profile(con, table)         Profile: columns, the types that fit, key, version
    draft(profile, ...)         ordinary SQL that makes one row per key
    guard(sql, key)             the same SQL, which fails when a key is empty or repeated
    check_key(con, ...)         the reason why a key cannot be used
    compare(con, ...)           the result beside the newest version of every key

check_key() and compare() read the result of the person's SQL from the
temporary table MINE of the closed session (query.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from model_sql import Invalid

MINE = "temp.main.mg_mine"
NEWEST = "temp.main.mg_newest"
# Columns that describe the load or the change, not the row: those that the
# loader adds (demo/ingestion), and what a change log says about a change, which
# the loader repeats as _mg_op and _mg_seq (ADR-0016).
LOADER = ("_mg_", "_dlt_")
CHANGE = ("change_op", "change_seq")
PLAIN = re.compile(r"[a-z_][a-z0-9_]*")
# How a column of the result shows that a row is deleted at the source.
DELETED = {"is_deleted", "deleted_at", "_mg_op"}
TIME = "[T ]\\d{2}:\\d{2}.*(Z|[+-]\\d{2}:?\\d{2})"
DAY = "\\d{4}-\\d{2}-\\d{2}"
# The types a text column may get, in this order: the first one that fits all
# its values; COL stands for the column. At most 18 digits (19 characters with
# the point), so that a sum still fits a decimal of 38.
FITS = (
    ("date", f"regexp_full_match(COL, '{DAY}') AND try_cast(COL AS date) IS NOT NULL"),
    ("timestamptz", f"regexp_full_match(COL, '{DAY}{TIME}') AND try_cast(COL AS timestamptz) IS NOT NULL"),
    ("decimal", "regexp_full_match(COL, '-?(0|[1-9]\\d{0,15})\\.\\d+') AND length(replace(COL, '-', '')) <= 19"),
    ("bigint", "regexp_full_match(COL, '-?(0|[1-9]\\d{0,17})')"),
    ("boolean", "COL IN ('true', 'false')"),
)
DECIMAL_DIGITS_COUNT = 18
WHOLE = {"TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT"}
VERSIONS = {"timestamptz", "date", "bigint", "TIMESTAMP", "TIMESTAMP WITH TIME ZONE", "DATE", *WHOLE}


@dataclass
class Profile:
    table: str  # "bronze.raw_orders"
    rows: int
    stored: dict[str, str]  # every column -> its type in Bronze
    types: dict[str, str | None]  # the source's columns -> the type that fits; None: as it is stored
    distinct: dict[str, int]  # the source's columns -> different values
    row_column: str | None  # the column that tells the rows of the source apart best
    version: str | None  # the column that says which version of a row is the newest
    full_loads: bool

    @property
    def change_log(self) -> bool:
        return "_mg_op" in self.stored

    def type_of(self, column: str) -> str:
        return self.types[column] or self.stored[column].lower()


def quoted(column: str) -> str:
    return column if PLAIN.fullmatch(column) else '"' + column.replace('"', '""') + '"'


def number(value: int) -> str:
    return f"{value:,}"


def rows_of(value: int) -> str:
    return f"{value:,} row{'' if value == 1 else 's'}"


def profile(con, table: str) -> Profile:
    stored = {c[0]: str(c[1]) for c in con.execute(f"SELECT * FROM lake.{table} LIMIT 0").description}
    source = [name for name in stored if not name.startswith(LOADER) and not ("_mg_op" in stored and name in CHANGE)]
    text = [name for name in source if stored[name] == "VARCHAR"]
    ask = ["count(*)"]
    ask.append("count(*) FILTER (_mg_capture = 'full_load')" if "_mg_capture" in stored else "0")
    for name in source:
        ask += [f"count(DISTINCT {quoted(name)})", f"count({quoted(name)})"]
    for name in text:
        column = quoted(name)
        # The digits before and after the point.
        digits = f"split_part(replace({column}, '-', ''), '.', "
        ask += [f"max(length({digits}1)))", f"max(length({digits}2)))"]
        ask += [f"count(*) FILTER ({test.replace('COL', column)})" for _, test in FITS]
    values = iter(con.execute(f"SELECT {', '.join(ask)} FROM lake.{table}").fetchone())
    rows, full_loads = next(values), next(values)
    distinct, filled = {}, {}
    for name in source:
        distinct[name], filled[name] = next(values), next(values)
    types: dict[str, str | None] = dict.fromkeys(source)
    for name in text:
        whole, scale = next(values), next(values)
        fitting = [kind for (kind, _), count in zip(FITS, [next(values) for _ in FITS], strict=True) if count == filled[name]]
        if "decimal" in fitting and whole + scale > DECIMAL_DIGITS_COUNT:
            fitting.remove("decimal")  # one column of that type cannot hold all of them
        if filled[name] and fitting:
            types[name] = f"decimal({DECIMAL_DIGITS_COUNT}, {scale})" if fitting[0] == "decimal" else fitting[0]
    # The key is in every row, also in a delete of a change log, which has nothing else. A value that changes
    # (an e-mail address) can have more versions than there are keys, so a column that is named as one comes first.
    keys = [n for n in source if filled[n] == rows and (stored[n] in WHOLE or n in text and types[n] in (None, "bigint"))]
    keys = [n for n in keys if n == "id" or n.endswith("_id")] or keys
    versions = [n for n in source if (types[n] or stored[n]) in ("timestamptz", "TIMESTAMP WITH TIME ZONE")]
    return Profile(
        table,
        rows,
        stored,
        types,
        distinct,
        max(keys, key=distinct.__getitem__, default=None),  # the first of several that fit equally well
        next((n for n in versions if n == "updated_at"), versions[-1] if versions else None),
        bool(full_loads),
    )


def newest_first(of: Profile, key: list[str], version: str | None, indent: str) -> str:
    """The window that numbers the versions of a key, the newest one first: by
    the source's time, then in the order of a change log, then of arrival."""
    order = [f"{cast(of, version)} desc"] if version else []
    order += ["_mg_seq desc nulls last"] if "_mg_seq" in of.stored else []
    order += [f"{c} desc" for c in ("_dlt_load_id", "_mg_source_file", "_mg_source_line") if c in of.stored]
    by = f"\n{indent}order by {', '.join(order)}" if order else ""
    return f"partition by {', '.join(map(quoted, key))}{by}"


def cast(of: Profile, column: str, prefix: str = "", typed: bool = True) -> str:
    name = prefix + quoted(column)
    return f"cast({name} as {of.types[column]})" if typed and of.types[column] else name


def select(of: Profile, key: list[str], version: str | None, typed: bool = True) -> str:
    """One row per key, the newest. typed: with the types that fit, else as Bronze holds the values."""

    def column(name: str, prefix: str = "") -> str:
        value = cast(of, name, prefix, typed)
        return f"{value} as {quoted(name)}" if value != prefix + quoted(name) else value

    def ranked(indent: str) -> str:
        return (
            f"{indent}qualify row_number() over (\n"
            f"{indent}    {newest_first(of, key, version, indent + '    ')}\n{indent}) = 1"
        )

    if not of.change_log:
        columns = ",\n".join(f"    {column(name)}" for name in of.types)
        return (
            f"select\n{columns}\nfrom {of.table}\n"
            f"-- Bronze keeps every version of a row: keep the newest one per key.\n{ranked('')}\n"
        )
    columns = [column(name, "latest.") for name in key]
    columns += [column(name, "known.") for name in of.types if name not in key and name != version]
    columns += [column(version, "latest.")] if version and version not in key else []
    columns += ["latest._mg_op is not distinct from 'delete' as is_deleted"]
    if version:
        columns += [f"case when latest._mg_op = 'delete' then {cast(of, version, 'latest.', typed)} end as deleted_at"]
    listed = ",\n".join(f"    {c}" for c in columns)
    return f"""with latest as (
    -- The newest change of every key. It can be a delete, which has the key only.
    select * from {of.table}
{ranked("    ")}
),
known as (
    -- The newest change that is not a delete: the last known values.
    select * from {of.table}
    where _mg_op is distinct from 'delete'
{ranked("    ")}
)
select
{listed}
from latest
left join known using ({", ".join(map(quoted, key))})
"""


def draft(of: Profile, name: str, key: list[str], version: str | None) -> str:
    return f"create table silver.{name} as\n{select(of, key, version)}"


def checked_choice(of: Profile, key: list[str] | None, version: str | None) -> tuple[list[str], str | None]:
    """The key and the version column of a draft: what was asked for, else the proposal."""
    if key is None:
        if of.row_column is None:
            raise Invalid(f"No column of {of.table} tells its rows apart: choose the key columns.", "invalid_draft")
        key = [of.row_column]
    if wrong := [name for name in (*key, *([version] if version else [])) if name not in of.types]:
        raise Invalid(f"{of.table} has no column {wrong[0]} of the source.", "invalid_draft")
    if version and (of.types[version] or of.stored[version]) not in VERSIONS:
        raise Invalid(f"{version} is no time and no number, so it does not say which row is the newest.", "invalid_draft")
    return key, version or of.version


def no_version_warnings(of: Profile, version: str | None) -> list[dict[str, object]]:
    if version or "_mg_seq" in of.stored:
        return []
    message = (
        f"No column of {of.table} is a time with its zone, so the row that was loaded last counts as the newest. "
        "If another column says which row is newer, order by that one."
    )
    return [{"code": "no_version", "message": message, "count": None}]


def full_load_warnings(of: Profile) -> list[dict[str, object]]:
    if not of.full_loads:
        return []
    message = (
        f"{of.table} holds a full load. A row that a newer full load no longer has is deleted at the source; "
        "this SQL does not see that and keeps it."
    )
    return [{"code": "full_load", "message": message, "count": None}]


def guard(sql: str, key: list[str]) -> str:
    """The SQL with the check of its key, as the dbt model has it. The query
    fails before the table is touched (macros/saved_models.sql)."""
    empty = " or ".join(f"{name} is null" for name in key)
    shown = " || ', ' || ".join(f"cast({name} as varchar)" for name in key)
    return (
        f"select * from (\n{sql}\n) as mg_model\nqualify case\n"
        f"    when {empty} then error('mg_key_null')\n"
        f"    when count(*) over (partition by {', '.join(key)}) > 1 then error('mg_key_twice: ' || {shown})\n"
        "    else true\nend"
    )


def on(key: list[str], types: dict[str, str]) -> str:
    """The join of the result (m) with Bronze's text (b): by the type that the result gave the key."""
    return " AND ".join(f"m.{name} = try_cast(b.{name} AS {types[name]})" for name in key)


def check_key(con, key: list[str], types: dict[str, str], of: Profile | None) -> None:
    """types: the columns of the result, in the table MINE. of: the Bronze table that the SQL reads, if it does."""
    named = ", ".join(key)
    for name in key:
        if name not in types or not PLAIN.fullmatch(name):
            raise Invalid(f"The key column {name} is not a column of the result.", "invalid_key")
        if of and name not in of.types:
            raise Invalid(
                f"The key column {name} is not a column of the source in {of.table}. A key that the SQL makes up "
                "is different in every row, so it would not show a repeated row.",
                "invalid_key",
            )
    empty = " OR ".join(f"{name} IS NULL" for name in key)
    if of:
        made_up = con.execute(
            f"SELECT count(*) FROM (SELECT * FROM {MINE} WHERE NOT ({empty})) AS m ANTI JOIN lake.{of.table} AS b ON {on(key, types)}"
        ).fetchone()[0]
        if made_up:
            raise Invalid(
                f"{rows_of(made_up)} have a value of {named} that {of.table} does not have: keep the key as it is in Bronze.",
                "invalid_key",
            )
    rows, without = con.execute(f"SELECT count(*), count(*) FILTER ({empty}) FROM {MINE}").fetchone()
    if without:
        raise Invalid(f"{number(without)} of {rows_of(rows)} have no {named}: a key is never empty.", "key_not_unique")
    different = con.execute(f"SELECT count(*) FROM (SELECT DISTINCT {named} FROM {MINE})").fetchone()[0]
    if different == rows:
        return
    *example, times = con.execute(
        f"SELECT {', '.join(f'CAST({name} AS varchar)' for name in key)}, count(*) FROM {MINE} "
        f"GROUP BY {named} ORDER BY count(*) DESC, {named} LIMIT 1"
    ).fetchone()
    advice = "Keep one row for each, or name the columns that identify a row."
    if of and of.row_column in types and of.row_column not in key:
        advice = f"Choose {of.row_column} as the key if it identifies a row."
    elif of:
        advice = (
            f"{of.table} keeps every version of a row. Keep the newest one, for example with\n"
            f"qualify row_number() over (\n    {newest_first(of, key, of.version, '    ')}\n) = 1"
        )
    raise Invalid(
        f"{named} does not identify one row: {', '.join(example)} has {rows_of(times)}. "
        f"The result has {rows_of(rows)} for {number(different)} different {named}. {advice}",
        "key_not_unique",
    )


def compare(con, key: list[str], types: dict[str, str], of: Profile) -> dict[str, object]:
    """What a check of the key cannot see: an old version, a key that is too
    fine or too coarse, deleted rows. Each can be meant, so it is a warning."""
    con.execute(f"CREATE TEMP TABLE mg_newest AS {select(of, key, of.version, typed=False)}")
    rows = con.execute(f"SELECT count(*) FROM {MINE}").fetchone()[0]
    warnings = []

    def warn(code: str, count: int, message: str) -> None:
        if count:
            warnings.append({"code": code, "message": message, "count": count})

    named, row = ", ".join(key), of.row_column
    if row and row not in key or len(key) > 1:
        filled = " AND ".join(f"{name} IS NOT NULL" for name in key)
        keys = con.execute(f"SELECT count(*) FROM (SELECT DISTINCT {named} FROM lake.{of.table} WHERE {filled})").fetchone()[0]
        several = of.distinct.get(row, keys) if row else keys
        warn(
            "key_finer",
            max(0, keys - several),
            f"The key {named} has {number(keys)} values, but Bronze has {number(several)} different {row}. "
            f"One {row} can have several rows, and a sum counts it several times.",
        )
        warn(
            "key_coarser",
            max(0, several - keys),
            f"The key {named} has {number(keys)} values, but Bronze has {number(several)} different {row}. "
            f"Only one {row} is kept for each {named}.",
        )
    compared, not_compared = [], []
    for name, kind in types.items():
        if name in key:
            continue
        same = f"m.{quoted(name)} IS NOT DISTINCT FROM try_cast(b.{quoted(name)} AS {kind})"
        if of.change_log and name in ("is_deleted", "deleted_at") and name not in of.types:
            other = con.execute(f"SELECT count(*) FROM {MINE} AS m JOIN {NEWEST} AS b ON {on(key, types)} WHERE NOT ({same})")
            if other.fetchone()[0]:
                not_compared.append(name)
            continue
        if name not in of.types:
            not_compared.append(name)
            continue
        # A value that no version of the row has was changed by the SQL: it says nothing about the version.
        changed = con.execute(
            f"SELECT count(*) FROM {MINE} AS m ANTI JOIN lake.{of.table} AS b ON {on(key, types)} "
            f"AND {same}"
        ).fetchone()[0]
        (not_compared if changed else compared).append(name if changed else same)
    if compared:
        live = "NOT b.is_deleted AND " if of.change_log else ""
        old = con.execute(
            f"SELECT count(*) FROM {MINE} AS m JOIN {NEWEST} AS b ON {on(key, types)} WHERE {live}NOT ({' AND '.join(compared)})"
        ).fetchone()[0]
        warn(
            "not_newest",
            old,
            f"{rows_of(old)} {'does' if old == 1 else 'do'} not have the newest values of {'its' if old == 1 else 'their'} "
            f"{named}. Look at the order of the versions, and at a filter that runs before the newest row is chosen.",
        )
    if of.change_log and not DELETED & set(types):
        gone = con.execute(
            f"SELECT count(*) FROM {MINE} AS m JOIN {NEWEST} AS b ON {on(key, types)} WHERE b.is_deleted"
        ).fetchone()[0]
        warn(
            "deleted_rows",
            gone,
            f"{rows_of(gone)} {'is' if gone == 1 else 'are'} deleted at the source, and no column says so. "
            "Leave them out, or keep a column is_deleted.",
        )
    return {
        "rows": rows,
        "bronze_rows": of.rows,
        "row_column": row,
        "row_column_distinct": of.distinct[row] if row else None,
        "not_compared": not_compared,
        "warnings": [*warnings, *no_version_warnings(of, of.version), *full_load_warnings(of)],
    }
