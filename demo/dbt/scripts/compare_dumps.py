"""Compare two dumps of the same tables (tests/check_silver.py or check_gold.py dump-sql).

Used by scripts/rebuild.sh. Standard library only.

  compare_dumps.py LIVE REBUILT
      Each file is the output of `dbt show --output json` of a dump query: rows
      with t (table), k (key) and j (the row as JSON). Prints, per table, the row
      counts and the keys that are missing, extra or different in REBUILT, and
      exits 1 if any table differs.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

# Exit status for a usage error or a run that could not start (as Rust's EXIT_USAGE).
EXIT_USAGE = 2

def rows(path: Path) -> dict[str, dict[str, Any]]:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            tables: dict[str, dict[str, Any]] = defaultdict(dict)
            for record in json.loads(line):
                value = record["j"]
                tables[record["t"]][record["k"]] = json.loads(value) if isinstance(value, str) else value
            return tables
    raise SystemExit(f"error: no JSON result in {path}")


def main() -> int:
    match sys.argv[1:]:
        case [live_dump, rebuilt_dump]:
            live, rebuilt = rows(Path(live_dump)), rows(Path(rebuilt_dump))
        case _:
            print(__doc__, file=sys.stderr)
            return EXIT_USAGE
    differ = 0
    for table in sorted(set(live) | set(rebuilt)):
        a, b = live.get(table, {}), rebuilt.get(table, {})
        missing = sorted(set(a) - set(b))
        extra = sorted(set(b) - set(a))
        changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
        if missing or extra or changed:
            differ += 1
            print(f"differs   {table}: live {len(a)} rows, rebuilt {len(b)}")
            print(f"          missing {missing[:3]}, extra {extra[:3]}, changed {changed[:3]}")
            for k in changed[:1]:
                print(f"          {k}: live    {json.dumps(a[k], sort_keys=True)}")
                print(f"          {k}: rebuilt {json.dumps(b[k], sort_keys=True)}")
        else:
            print(f"same      {table}: {len(a)} rows")
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
