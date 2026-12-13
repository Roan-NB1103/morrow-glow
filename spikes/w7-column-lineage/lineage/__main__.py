"""Command line of the lineage spike (README.md, "Running it").

    python -m lineage check-fixtures
    python -m lineage run [ANALYZER ...]
"""

from __future__ import annotations

import sys


def main(argv: list[str]) -> int:
    if argv[:1] == ["check-fixtures"]:
        from .check_fixtures import main as check

        return check()
    if argv[:1] == ["run"]:
        from .run import main as run

        return run(argv[1:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
