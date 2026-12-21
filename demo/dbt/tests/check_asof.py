"""Check the as-of rules on Silver and Gold against the landing files.

ADR-0016, "As-of rules"; README.md, "As-of queries". The SQL uses the project's
macros (macros/as_of.sql) and runs as mg_reader through `dbt show --inline`. The
expected states are computed here from the landing files and the generator's
ground truth, independently of the models:

- every version's window [valid_from, valid_to) in the versions tables;
- the state of every key at every source time of its versions, and one second
  before each, in Silver's versions tables and in Gold's dim_customer_scd2;
- the state of every key at the end of every day of the period, in UTC and in
  Asia/Tokyo, whose day boundaries differ; and at the end of a period that ends
  exactly at one of its changes, which belongs to the next period;
- the state as known at the record time of each earlier build: from the final
  versions table, keeping only the versions recorded by then, it must equal the
  current state that Silver held after that build (an earlier dump);
- with change logs, the generator's fixtures: a delete then a re-insert, two
  changes in the same second, a late delete before and after its record time;
  and every product delete (at least one).

Usage (tests/integration.sh, after every batch is loaded):

    check_asof.py dump-sql --landing DIR [--past NAME=FILE ...]
    check_asof.py check --landing DIR --dump FILE [--past NAME=FILE ...]

--past names an earlier dump of tests/check_silver.py (its record times give the
cut-off of each "as known at" check).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_silver as cs  # noqa: E402

ZONES = ("UTC", "Asia/Tokyo")
CENTS = Decimal("0.01")
TIMESTAMP_FORMAT = cs.TIMESTAMP_FORMAT
# versions table: (entity table, key, attributes compared, timestamp attributes, money attributes)
SILVER: dict[str, tuple[str, str, list[str], set[str], set[str]]] = {
    "customer_versions": ("customers", "customer_id", ["segment", "city", "signup_date", "created_at"], {"created_at"}, set()),
    "product_versions": ("products", "product_id", ["product_name", "category", "unit_price", "currency"], set(), {"unit_price"}),
}
# Gold's SCD2 dimension: its key and tracked columns.
GOLD = ("dim_customer_scd2", "customer_id", ["segment", "city", "signup_date"])
Version = dict[str, Any]


def utc(text: str) -> datetime:
    return datetime.strptime(text, TIMESTAMP_FORMAT).replace(tzinfo=UTC)


def text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(TIMESTAMP_FORMAT)


def literal(moment: str) -> str:
    """A timestamptz literal for DuckDB from YYYY-MM-DDTHH:MM:SS[.fff]Z."""
    return "timestamptz '" + moment.replace("T", " ").replace("Z", "+00") + "'"


def batches(landing: Path) -> list[str]:
    return sorted(p.stem for p in (landing / "_manifests").glob("*.json"))


def ground_truth(landing: Path) -> dict[str, Any]:
    latest = batches(landing)[-1]
    truth: dict[str, Any] = json.loads((landing / "_manifests" / f"{latest}.json").read_text(encoding="utf-8"))
    return truth


# --------------------------------------------------------------------------------------
# Expected states, from the landing files
# --------------------------------------------------------------------------------------


def rank(version: Version) -> tuple[str, int, str, int]:
    """A key's one sequence (as tests/check_silver.py, change_rank): source time, then
    the sequence number (none first), then provenance."""
    seq = version["_mg_seq"]
    return (version["updated_at"], -1 if seq is None else seq, version["_mg_source_file"], version["_mg_source_line"])


def windows(table: str, rows: dict[str, list[dict[str, Any]]]) -> dict[str, list[Version]]:
    """Per key, its versions in sequence with valid_from, valid_to and is_tombstone."""
    entity, key = SILVER[table][0], SILVER[table][1]
    by_key: dict[str, list[Version]] = {}
    for version in cs.versions(table, rows[entity]).values():
        by_key.setdefault(version[key], []).append(version)
    for chain in by_key.values():
        chain.sort(key=rank)
        for i, version in enumerate(chain):
            version["valid_from"] = version["updated_at"]
            version["valid_to"] = chain[i + 1]["updated_at"] if i + 1 < len(chain) else None
            version["is_tombstone"] = version["_mg_op"] == "delete"
    return by_key


def valid_at(chain: list[Version], at: str) -> Version | None:
    """The live version at an instant, or None (not yet inserted, or deleted)."""
    for v in chain:
        if v["valid_from"] <= at and (v["valid_to"] is None or at < v["valid_to"]):
            return None if v["is_tombstone"] else v
    return None


def valid_at_period_end(chain: list[Version], end: str) -> Version | None:
    for v in chain:
        if v["valid_from"] < end and (v["valid_to"] is None or v["valid_to"] >= end):
            return None if v["is_tombstone"] else v
    return None


def day_end(day: str, zone: str) -> str:
    local = datetime.fromisoformat(day) + timedelta(days=1)
    return text(local.replace(tzinfo=ZoneInfo(zone)))


def attributes(table: str, version: Version | None, columns: list[str] | None = None) -> dict[str, Any] | None:
    """The compared attributes of a version, normalised as the SQL prints them."""
    if version is None:
        return None
    _, _, attrs, _timestamps, money = SILVER[table]
    out: dict[str, Any] = {}
    for column in columns or attrs:
        value = version.get(column)
        out[column] = str(Decimal(str(value)).quantize(CENTS)) if column in money and value is not None else value
    return out


def instants(chain: list[Version]) -> list[str]:
    """Every source time of a key's versions, and one second before each."""
    out = set()
    for v in chain:
        out.add(v["valid_from"])
        out.add(text(utc(v["valid_from"]) - timedelta(seconds=1)))
    return sorted(out)


# --------------------------------------------------------------------------------------
# SQL
# --------------------------------------------------------------------------------------


def payload(table: str, prefix: str, columns: list[str] | None = None, matched: str | None = None) -> str:
    """The compared attributes as a JSON text; with matched (a column of a left join), null when nothing matched."""
    _, _, attrs, timestamps, money = SILVER[table]
    fields = []
    for column in columns or attrs:
        if column in timestamps:
            expr = f"strftime({prefix}{column}, '{TIMESTAMP_FORMAT}')"
        elif column in money or column == "signup_date":
            expr = f"cast({prefix}{column} as varchar)"
        else:
            expr = f"{prefix}{column}"
        fields.append(f"{column} := {expr}")
    json_text = f"to_json(struct_pack({', '.join(fields)}))::varchar"
    return f"case when {matched} is not null then {json_text} end" if matched else json_text


def windows_sql(table: str, recorded_by: str | None = None) -> str:
    key = SILVER[table][1]
    cut = f", recorded_by={json.dumps(recorded_by)}" if recorded_by else ""
    return f"{{{{ version_windows(ref('{table}'), '{key}'{cut}) }}}}"


def values(rows: list[tuple[str, str]]) -> str:
    return "(values " + ", ".join(f"('{k}', {literal(at)})" for k, at in rows) + ") as i(k, ts)"


def record_cutoff(dump: Path) -> str:
    """The latest record time among the versions of an earlier Silver dump."""
    times = [
        json.loads(row["j"])["_mg_committed_at"] for row in cs.read_json_rows(dump) if row["t"] in SILVER and row["j"] is not None
    ]
    return max(times)


def dump_sql(landing: Path, past: dict[str, Path]) -> str:
    rows = cs.landing_rows(landing, batches(landing))
    parts: list[str] = []
    for table, (_, key, _a, _t, _m) in SILVER.items():
        chains = windows(table, rows)
        version_id = cs.VERSIONS[table][1]
        parts.append(
            f"select 'windows' as c, '{table}' as t, {version_id} as k, null as ts, "
            f"to_json(struct_pack(valid_from := strftime(valid_from, '{TIMESTAMP_FORMAT}'), "
            f"valid_to := strftime(valid_to, '{TIMESTAMP_FORMAT}'), is_tombstone := is_tombstone))::varchar as j "
            f"from ({windows_sql(table)})"
        )
        points = [(k, at) for k, chain in chains.items() for at in instants(chain)]
        if points:
            parts.append(
                f"select 'instant' as c, '{table}' as t, i.k, strftime(i.ts, '{TIMESTAMP_FORMAT}') as ts, "
                f"{payload(table, 'w.', matched=f'w.{key}')} as j from {values(points)} "
                f"left join ({windows_sql(table)}) as w on w.{key} = i.k and {{{{ valid_at('i.ts', 'w.') }}}} "
                "and not w.is_tombstone"
            )
            changes = [(k, v["valid_from"]) for k, chain in chains.items() for v in chain]
            parts.append(
                f"select 'period_end_at_change' as c, '{table}' as t, i.k, strftime(i.ts, '{TIMESTAMP_FORMAT}') as ts, "
                f"{payload(table, 'w.', matched=f'w.{key}')} as j from {values(sorted(set(changes)))} "
                f"left join ({windows_sql(table)}) as w on w.{key} = i.k and {{{{ valid_at_period_end('i.ts', 'w.') }}}} "
                "and not w.is_tombstone"
            )
            if table == "customer_versions":
                gold, gkey, tracked = GOLD
                parts.append(
                    f"select 'gold_instant' as c, '{gold}' as t, i.k, strftime(i.ts, '{TIMESTAMP_FORMAT}') as ts, "
                    f"{payload(table, 'g.', tracked, matched=f'g.{gkey}')} as j from {values(points)} "
                    f"left join {{{{ ref('{gold}') }}}} as g on g.{gkey} = i.k and {{{{ valid_at('i.ts', 'g.') }}}}"
                )
        keys = ", ".join(f"('{k}')" for k in sorted(chains))
        days = ", ".join(f"('{d}')" for d in batches(landing))
        for zone in ZONES:
            if keys:
                parts.append(
                    f"select 'day_end:{zone}' as c, '{table}' as t, ks.k, d.day as ts, "
                    f"{payload(table, 'w.', matched=f'w.{key}')} as j "
                    f"from (values {keys}) as ks(k) cross join (values {days}) as d(day) "
                    f"left join ({windows_sql(table)}) as w on w.{key} = ks.k "
                    f"and {{{{ valid_at_period_end(day_end('d.day', '{zone}'), 'w.') }}}} and not w.is_tombstone"
                )
        for name, path in past.items():
            cutoff = literal(record_cutoff(path))
            parts.append(
                f"select 'known_at:{name}' as c, '{table}' as t, {key} as k, null as ts, "
                f"to_json(struct_pack(is_deleted := is_tombstone, "
                f"deleted_at := case when is_tombstone then strftime(valid_from, '{TIMESTAMP_FORMAT}') end, "
                f"attributes := case when not is_tombstone then {payload(table, '')}::json end))::varchar as j "
                f"from ({windows_sql(table, cutoff)}) where valid_to is null"
            )
    truth = ground_truth(landing)
    late = (truth.get("truth_through_batch", {}).get("cdc") or {}).get("fixtures", {}).get("late_delete")
    if late:
        at = text(utc(late["deleted_at"]) + timedelta(hours=1))
        for name, path in {"now": None, **past}.items():
            cut = literal(record_cutoff(path)) if path else None
            parts.append(
                f"select 'late_delete:{name}' as c, 'customer_versions' as t, i.k, strftime(i.ts, '{TIMESTAMP_FORMAT}') as ts, "
                f"{payload('customer_versions', 'w.', matched='w.customer_id')} as j from {values([(late['customer_id'], at)])} "
                f"left join ({windows_sql('customer_versions', cut)}) as w on w.customer_id = i.k "
                "and {{ valid_at('i.ts', 'w.') }} and not w.is_tombstone"
            )
    return " union all ".join(parts) + " order by c, t, k, ts"


# --------------------------------------------------------------------------------------
# Check
# --------------------------------------------------------------------------------------


def check(args: argparse.Namespace) -> int:
    report = cs.Report()
    past: dict[str, Path] = dict(args.past)
    rows = cs.landing_rows(args.landing, batches(args.landing))
    got: dict[str, dict[tuple[str, str, str | None], Any]] = {}
    duplicates: list[str] = []
    for row in cs.read_json_rows(args.dump):
        bucket = got.setdefault(row["c"], {})
        ident = (row["t"], row["k"], row["ts"])
        if ident in bucket:
            duplicates.append(f"{row['c']} {ident}")
        bucket[ident] = None if row["j"] is None else json.loads(row["j"])
    report.check(not duplicates, "at most one version per key and instant", "\n".join(duplicates))

    zone_differences = 0
    for table, (_, _key, _a, _t, _m) in SILVER.items():
        chains = windows(table, rows)
        want = {
            (table, v[cs.VERSIONS[table][1]], None): {
                "valid_from": v["valid_from"],
                "valid_to": v["valid_to"],
                "is_tombstone": v["is_tombstone"],
            }
            for chain in chains.values()
            for v in chain
        }
        compare(report, f"{table}: every version's window [valid_from, valid_to)", want, got.get("windows", {}), table)

        want = {(table, k, at): attributes(table, valid_at(chain, at)) for k, chain in chains.items() for at in instants(chain)}
        compare(
            report, f"{table}: the state of every key at every source time and 1 s before", want, got.get("instant", {}), table
        )
        want = {
            (table, k, v["valid_from"]): attributes(table, valid_at_period_end(chain, v["valid_from"]))
            for k, chain in chains.items()
            for v in chain
        }
        compare(
            report,
            f"{table}: a period that ends exactly at a change shows the state before it (the change belongs to the next period)",
            want,
            got.get("period_end_at_change", {}),
            table,
        )
        if table == "customer_versions":
            gold, _gkey, tracked = GOLD
            want = {
                (gold, k, at): attributes(table, valid_at(chain, at), tracked)
                for k, chain in chains.items()
                for at in instants(chain)
            }
            compare(report, f"{gold}: the same instants in the tracked columns", want, got.get("gold_instant", {}), gold)

        by_zone: dict[str, dict[tuple[str, str, str | None], Any]] = {}
        for zone in ZONES:
            want = {
                (table, k, day): attributes(table, valid_at_period_end(chain, day_end(day, zone)))
                for k, chain in chains.items()
                for day in batches(args.landing)
            }
            by_zone[zone] = want
            compare(
                report,
                f"{table}: the state of every key at the end of every day in {zone}",
                want,
                got.get(f"day_end:{zone}", {}),
                table,
            )
        zone_differences += sum(1 for ident, value in by_zone[ZONES[0]].items() if by_zone[ZONES[1]][ident] != value)

        for name, path in past.items():
            want = earlier_state(table, path)
            compare(
                report,
                f"{table}: as known at the record time of '{name}' = Silver's current state then",
                want,
                got.get(f"known_at:{name}", {}),
                table,
            )
    report.check(
        zone_differences > 0,
        f"end-of-day states differ between {ZONES[0]} and {ZONES[1]} for {zone_differences} key-days (the check is not empty)",
    )

    fixtures = (ground_truth(args.landing).get("truth_through_batch", {}).get("cdc") or {}).get("fixtures", {})
    if fixtures:
        check_fixtures(report, fixtures, got, past)
    if any("change_op" in row for row in rows["products"]):
        check_product_deletes(report, windows("product_versions", rows), got.get("instant", {}))
    print(f"# check_asof: {report.failures} failure(s)")
    return 1 if report.failures else 0


def earlier_state(table: str, dump: Path) -> dict[tuple[str, str, None], Any]:
    """Silver's current state in an earlier dump, as the known_at query prints it."""
    entity = SILVER[table][0]
    out: dict[tuple[str, str, None], Any] = {}
    for row in cs.read_json_rows(dump):
        if row["t"] != entity:
            continue
        state = json.loads(row["j"])
        deleted = bool(state["is_deleted"])
        out[(table, row["k"], None)] = {
            "is_deleted": deleted,
            "deleted_at": state["deleted_at"],
            "attributes": None if deleted else attributes(table, state),
        }
    return out


def compare(
    report: cs.Report,
    title: str,
    want: dict[tuple[str, str, str | None], Any],
    got_all: dict[tuple[str, str, str | None], Any],
    table: str,
) -> None:
    got = {ident: value for ident, value in got_all.items() if ident[0] == table}
    problems = [f"missing {ident}" for ident in sorted(want.keys() - got.keys(), key=str)]
    problems += [f"unexpected {ident}" for ident in sorted(got.keys() - want.keys(), key=str)]
    problems += [
        f"{ident}: {got[ident]} != {want[ident]}"
        for ident in sorted(want.keys() & got.keys(), key=str)
        if got[ident] != want[ident]
    ]
    report.check(not problems and bool(want), f"{title} ({len(want)} rows)", "\n".join(problems))


def check_fixtures(
    report: cs.Report,
    fixtures: dict[str, Any],
    got: dict[str, dict[tuple[str, str, str | None], Any]],
    past: dict[str, Path],
) -> None:
    """The fixtures of the generator's ground truth (README of the generator, "Change data capture")."""
    silver = got.get("instant", {})
    gold = got.get("gold_instant", {})

    def at(bucket: dict[tuple[str, str, str | None], Any], table: str, key: str, moment: str) -> Any:
        return bucket.get((table, key, moment), "absent")

    def before(moment: str) -> str:
        return text(utc(moment) - timedelta(seconds=1))

    if "reinsert" in fixtures:
        f = fixtures["reinsert"]
        k = f["customer_id"]
        for name, bucket, table in (("Silver", silver, "customer_versions"), ("Gold", gold, GOLD[0])):
            seen = [
                at(bucket, table, k, m)
                for m in (before(f["deleted_at"]), f["deleted_at"], before(f["reinserted_at"]), f["reinserted_at"])
            ]
            report.check(
                isinstance(seen[0], dict)
                and seen[0]["segment"] == f["old_segment"]
                and seen[1] is None
                and seen[2] is None
                and isinstance(seen[3], dict)
                and seen[3]["segment"] == f["new_segment"],
                f"{name}: {k} 1 s before its delete is {f['old_segment']}, at the delete and during the deletion has no version, "
                f"at the re-insert is {f['new_segment']}",
                str(seen),
            )
    if "same_second" in fixtures:
        f = fixtures["same_second"]
        k = f["customer_id"]
        for name, bucket, table in (("Silver", silver, "customer_versions"), ("Gold", gold, GOLD[0])):
            now, earlier = at(bucket, table, k, f["changed_at"]), at(bucket, table, k, before(f["changed_at"]))
            report.check(
                isinstance(now, dict)
                and (now["segment"], now["city"]) == (f["segment"], f["city"])
                and isinstance(earlier, dict)
                and (earlier["segment"], earlier["city"]) != (f["segment"], f["city"]),
                f"{name}: {k} at {f['changed_at']} shows both changes of that second; 1 s before, neither",
                f"{earlier} -> {now}",
            )
        first = f"{k}#{f['change_seqs'][0]}"
        window = got.get("windows", {}).get(("customer_versions", first, None))
        report.check(
            isinstance(window, dict) and window["valid_from"] == window["valid_to"] == f["changed_at"],
            f"{first}, superseded within the same second, has an empty window",
            str(window),
        )
    if "late_delete" in fixtures:
        f = fixtures["late_delete"]
        k = f["customer_id"]
        moment = text(utc(f["deleted_at"]) + timedelta(hours=1))
        now = got.get("late_delete:now", {}).get(("customer_versions", k, moment), "absent")
        report.check(now is None, f"{k} an hour after its delete has no version as known now", str(now))
        before_arrival = []
        for name, path in past.items():
            seen = got.get(f"late_delete:{name}", {}).get(("customer_versions", k, moment), "absent")
            tombstone_known = any(
                row["t"] == "customer_versions" and row["k"] == f"{k}#{f['change_seq']}" for row in cs.read_json_rows(path)
            )
            expected_live = not tombstone_known
            if expected_live:
                before_arrival.append(name)
            report.check(
                (isinstance(seen, dict)) == expected_live,
                f"{k} an hour after its delete, as known at the record time of '{name}': "
                + ("still a live version (its delete had not arrived)" if expected_live else "no version"),
                str(seen),
            )
        report.check(
            bool(before_arrival), f"at least one earlier build ran before {k}'s delete arrived ({', '.join(before_arrival)})"
        )


def check_product_deletes(
    report: cs.Report, chains: dict[str, list[Version]], silver: dict[tuple[str, str, str | None], Any]
) -> None:
    """Deleted products (the generator's product lifecycle): a version 1 s before each delete, none at it."""
    deletes = sorted((k, v["valid_from"]) for k, chain in chains.items() for v in chain if v["is_tombstone"])
    wrong = []
    for k, moment in deletes:
        seen = [silver.get(("product_versions", k, m), "absent") for m in (text(utc(moment) - timedelta(seconds=1)), moment)]
        if not (isinstance(seen[0], dict) and seen[1] is None):
            wrong.append(f"{k} at {moment}: {seen}")
    report.check(
        bool(deletes) and not wrong,
        f"Silver: each of the {len(deletes)} deleted products has a version 1 s before its delete and none at it",
        "\n".join(wrong) or "no product delete in the landing files",
    )


def past_arg(value: str) -> tuple[str, Path]:
    name, sep, path = value.partition("=")
    if not sep or not name.replace("-", "").isalnum():
        raise argparse.ArgumentTypeError(f"expected NAME=FILE, not {value!r}")
    return name, Path(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("dump-sql", "check"):
        p = sub.add_parser(command)
        p.add_argument("--landing", type=Path, required=True)
        p.add_argument("--past", type=past_arg, action="append", default=[])
        if command == "check":
            p.add_argument("--dump", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "dump-sql":
        print(dump_sql(args.landing, dict(args.past)))
        return 0
    return check(args)


if __name__ == "__main__":
    raise SystemExit(main())
