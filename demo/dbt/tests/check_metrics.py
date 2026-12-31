"""The golden result of the revenue metrics: compute, verify and compare it.

golden/revenue_metrics.sql is the golden query (README.md, "Metric golden
query"). Its expected result for a generator configuration is recorded in
golden/<name>.json, computed here from a plain reading of the landing files
(the Gold order lines as tests/check_gold.py computes them), not from the SQL.
Standard library only.

  check_metrics.py golden --config FILE --landing DIR
      Print the golden result for the landing files of that configuration
      (every batch). To record it: ... > demo/dbt/golden/<name>.json
  check_metrics.py verify
      Generate the data of each configuration recorded in golden/ into a
      temporary directory and check that its golden file is current. Offline;
      run by pre-commit.
  check_metrics.py check --landing DIR --golden FILE --dump FILE
      Compare the golden query's result (`dbt show --output json` of
      `select to_json(...)` over it, see tests/integration.sh) with the golden
      file, the golden file with the landing files, and the totals with the
      generator's ground truth. Prints TAP-style lines; exits 1 if any check
      fails.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from check_gold import expected_tables, money
from check_silver import Report, landing_rows, read_json_rows

HERE = Path(__file__).resolve().parent
DBT_DIR = HERE.parent
REPO = DBT_DIR.parent.parent
GOLDEN_DIR = DBT_DIR / "golden"
GENERATOR = REPO / "demo" / "generator" / "generate.py"
METRICS = ["gross_revenue", "returned_amount", "total_revenue", "order_count", "average_order_value"]
COLUMNS = ["currency", "grain", "order_date_local", *METRICS]

Row = dict[str, Any]


def dump_sql(query: str) -> str:
    """The golden query on one line, without its comments, wrapped so that each row is one JSON object.

    Decimals stay exact: to_json writes them as JSON numbers, read back with parse_float=Decimal.
    """
    body = " ".join(line.strip() for line in query.splitlines() if line.strip() and not line.lstrip().startswith("--"))
    return f"select to_json(golden)::varchar as j from ({body}) as golden"


def manifests(landing: Path) -> list[Path]:
    return sorted((landing / "_manifests").glob("*.json"))


def metrics_from_landing(landing: Path) -> list[Row]:
    """The golden query's result, computed from the landing files of every batch."""
    batches = [p.stem for p in manifests(landing)]
    facts = expected_tables(landing_rows(landing, batches))["fct_order_items"]
    sums: dict[tuple[str, str], dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    orders: dict[tuple[str, str], set[str]] = defaultdict(set)
    for line in facts.values():
        day = line["payment_completed_date_local"]
        if line["order_status"] is None or line["order_status"] == "cancelled" or day is None:
            continue
        for key in ((line["currency"], day), (line["currency"], "")):
            sums[key]["gross_revenue"] += Decimal(line["line_amount"])
            sums[key]["returned_amount"] += Decimal(line["refund_amount"])
            orders[key].add(line["order_id"])
    rows = []
    for (currency, day), amounts in sums.items():
        total = amounts["gross_revenue"] - amounts["returned_amount"]
        count = len(orders[(currency, day)])
        rows.append(
            {
                "currency": currency,
                "grain": "day" if day else "total",
                "order_date_local": day or None,
                "gross_revenue": money(amounts["gross_revenue"]),
                "returned_amount": money(amounts["returned_amount"]),
                "total_revenue": money(total),
                "order_count": count,
                "average_order_value": money((total / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            }
        )
    return sorted(rows, key=lambda r: (r["currency"], r["grain"], r["order_date_local"] or ""))


def configuration_hash(config: Path) -> str:
    """The configuration's hash as the generator computes it (of its values, not of the file)."""
    out = subprocess.run(
        [sys.executable, str(GENERATOR), "check-config", "--config", str(config)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    match = re.search(r"config_sha256 ([0-9a-f]{64})", out)
    if not match:
        raise SystemExit(f"error: no config_sha256 in the generator's output: {out!r}")
    return match.group(1)


def golden(config: Path, landing: Path) -> Row:
    found = manifests(landing)
    if not found:
        raise SystemExit(f"error: no manifest in {landing / '_manifests'}")
    manifest = json.loads(found[-1].read_text(encoding="utf-8"))
    config_sha256 = configuration_hash(config)
    if manifest["config_sha256"] != config_sha256:
        raise SystemExit(f"error: {landing} was not generated from {config}")
    return {
        "description": (
            "Golden result of demo/dbt/golden/revenue_metrics.sql for the synthetic data of this configuration "
            "(every batch). Computed by demo/dbt/tests/check_metrics.py from the landing files. Synthetic data, CC0-1.0."
        ),
        "configuration": config.resolve().relative_to(REPO).as_posix(),
        "config_sha256": config_sha256,
        "generator_version": manifest["generator_version"],
        "through_batch": manifest["batch_date"],
        "rows": metrics_from_landing(landing),
    }


def render(result: Row) -> str:
    return json.dumps(result, indent=2, ensure_ascii=False) + "\n"


def verify() -> int:
    status = 0
    for path in sorted(GOLDEN_DIR.glob("*.json")):
        recorded = json.loads(path.read_text(encoding="utf-8"))
        config = REPO / recorded["configuration"]
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [sys.executable, str(GENERATOR), "generate", "--config", str(config), "--out", tmp],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            current = golden(config, Path(tmp))
        if render(current) == path.read_text(encoding="utf-8"):
            print(f"ok - {path.relative_to(REPO)} is current for {recorded['configuration']}")
        else:
            status = 1
            print(f"not ok - {path.relative_to(REPO)} is not current for {recorded['configuration']}")
            config_arg = f"--config {recorded['configuration']}"
            print(f"#   regenerate: python3 {GENERATOR.relative_to(REPO)} generate {config_arg} --out DIR")
            tool = Path(__file__).resolve().relative_to(REPO)
            print(f"#   then: python3 {tool} golden {config_arg} --landing DIR > {path.relative_to(REPO)}")
    return status


def normalize(row: Row) -> Row:
    """A row of the golden query's JSON output, with values written as in the golden file."""
    out: Row = {}
    for column in COLUMNS:
        value = row.get(column)
        if isinstance(value, Decimal):
            value = money(value)
        elif isinstance(value, float):
            raise SystemExit(f"error: {column} came back as a float, not an exact decimal")
        out[column] = value
    return out


def check(args: argparse.Namespace) -> int:
    landing = Path(args.landing)
    recorded = json.loads(Path(args.golden).read_text(encoding="utf-8"))
    report = Report()
    want: list[Row] = recorded["rows"]
    total = next(r for r in want if r["grain"] == "total")

    # 1. The golden file belongs to these landing files and is current for them.
    manifest = json.loads(manifests(landing)[-1].read_text(encoding="utf-8"))
    same_data = (manifest["config_sha256"], manifest["generator_version"], manifest["batch_date"]) == (
        recorded["config_sha256"],
        recorded["generator_version"],
        recorded["through_batch"],
    )
    name = Path(args.golden).name
    report.check(same_data, f"golden/{name} is the golden result for these landing files ({recorded['configuration']})")
    computed = metrics_from_landing(landing)
    report.check(
        computed == want,
        f"the golden file equals the metrics computed from the landing files ({len(want)} rows)",
        f"first difference: {next(((c, w) for c, w in zip(computed, want, strict=False) if c != w), (len(computed), len(want)))}",
    )

    # 2. The golden query on Gold returns the golden result.
    got = sorted(
        (normalize(json.loads(r["j"], parse_float=Decimal)) for r in read_json_rows(Path(args.dump))),
        key=lambda r: (r["currency"], r["grain"], r["order_date_local"] or ""),
    )
    report.check(
        got == want,
        f"the golden query on Gold returns the golden result: {len(got)} rows, total_revenue {total['total_revenue']}, "
        f"order_count {total['order_count']}, average_order_value {total['average_order_value']}",
        f"first difference: {next(((g, w) for g, w in zip(got, want, strict=False) if g != w), (len(got), len(want)))}",
    )

    # 3. The generator's ground truth: net revenue equals the net amount received
    # (each order is paid in full at checkout, a cancellation refunds it in full,
    # a return refunds the returned quantity at the order's price), and the
    # counted orders are those whose latest status is not cancelled.
    truth = manifest["truth_through_batch"]
    counted = sum(n for status, n in truth["orders"]["latest_status"].items() if status != "cancelled")
    report.check(
        total["total_revenue"] == truth["payments"]["net_total"],
        f"total_revenue equals the net amount received in the ground truth ({truth['payments']['net_total']})",
        f"golden {total['total_revenue']}",
    )
    report.check(
        total["order_count"] == counted,
        f"order_count equals the orders not cancelled in the ground truth ({counted})",
        f"golden {total['order_count']}",
    )
    return 1 if report.failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("golden")
    p.add_argument("--config", required=True)
    p.add_argument("--landing", required=True)
    sub.add_parser("verify")
    sub.add_parser("dump-sql")
    p = sub.add_parser("check")
    p.add_argument("--landing", required=True)
    p.add_argument("--golden", required=True)
    p.add_argument("--dump", required=True)
    args = parser.parse_args()
    if args.command == "golden":
        sys.stdout.write(render(golden(Path(args.config), Path(args.landing))))
        return 0
    if args.command == "verify":
        return verify()
    if args.command == "dump-sql":
        print(dump_sql((GOLDEN_DIR / "revenue_metrics.sql").read_text(encoding="utf-8")))
        return 0
    return check(args)


if __name__ == "__main__":
    sys.exit(main())
