"""Capture-mode scenario: hand-written batches that the generator never writes.

Used by tests/integration.sh after the generator's nine days (README.md,
"Capture modes"). Standard library only. All rows are synthetic: customer IDs
C9001xx are not in the generator's data, names and e-mail addresses are made up.

The scenario switches the capture mode of customers in the middle, in the
direction that fits the generator configuration:
  timestamp_to_change_log (small)      customers are a timestamp source, then a change log;
  change_log_to_timestamp (small-cdc)  customers are a change log, then a timestamp source.
Phase 1 is a batch in the first mode. Then bronze.toml is switched, and the
switch starts with a full load (README.md, "Capture modes"): phase 2 is a full
load of customers as of 2026-04-07T00:00:00Z, phase 3 a batch in the second
mode. Before phase 2, phase 3's batch alone must be refused (a switch without a
full load); phase 4 is a batch that does not match the declaration, which the
ingestion must refuse too. The cases:
  - two rows with the same key and updated_at and different contents (a tie);
  - an exact duplicate row;
  - a row with an older updated_at that arrives after a newer one;
  - two change events in the same second, the later one on the earlier line;
  - a delete, and a key that a later timestamp extract shows again;
  - a key that the full load does not have (C900107): deleted at the full
    load's time; and one that it does not have because it was deleted before
    (C900102 with change_log_to_timestamp): its delete stays;
  - a change across the mode switch whose source time is earlier than the
    last row of the previous mode (it arrives late: history, not the current
    state);
  - an overlap at the switch: the change log starts before the last extract
    and replays its change (C900106).
The expected rows follow the rules of Databricks AUTO CDC (README.md,
"Capture modes" and "Gold"): one sequence per key whatever the mode (source
time, then the change sequence, then arrival); SCD Type 1 for silver.customers,
SCD Type 2 for gold.dim_customer_scd2; a key missing from a full load is
deleted at its time (AUTO CDC FROM SNAPSHOT).

  capture_scenario.py write --landing DIR --direction D --phase N
      Write the batch of phase N (its customers file and manifest; phase 2 is a
      full load).
  capture_scenario.py config --base FILE --direction D --phase N --out FILE
      Write the ingestion configuration of phase N: the base configuration with
      customers declared in the mode of that phase.
  capture_scenario.py dump-sql
      Print the SQL that dumps the scenario's rows of bronze.raw_customers,
      silver.customers, silver.customer_versions and gold.dim_customer_scd2.
  capture_scenario.py check --direction D --phase N --dump FILE [--report FILE]
      Compare the dump after phase N with the expected rows of Silver and Gold
      written below (not computed from the models' rules), print TAP-style
      lines, and write a readable report in Markdown. Exits 1 if any check
      fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

DIRECTIONS = ("timestamp_to_change_log", "change_log_to_timestamp")
DATES = {1: "2026-04-06", 2: "2026-04-07", 3: "2026-04-08", 4: "2026-04-09"}
FULL_LOAD_PHASE, FULL_LOAD_AS_OF = 2, "2026-04-07T00:00:00Z"
CHECKED_PHASES = (1, 2, 3)
KEYS = ("C900101", "C900102", "C900103", "C900104", "C900105", "C900106", "C900107")
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def customer(cid: str, segment: str, city: str, updated_at: str, op: str | None = None, seq: int | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "customer_id": cid,
        "first_name": "Scenario",
        "last_name": cid.capitalize(),
        "email": f"{cid.lower()}@example.com",
        "segment": segment,
        "city": city,
        "signup_date": "2026-04-01",
        "created_at": "2026-04-01T00:00:00Z",
        "updated_at": updated_at,
    }
    if op is not None:
        row |= {"change_op": op, "change_seq": seq}
    return row


def delete(cid: str, updated_at: str, seq: int) -> dict[str, Any]:
    row = {c: None for c in customer(cid, "", "", "")}
    return row | {"customer_id": cid, "updated_at": updated_at, "change_op": "delete", "change_seq": seq}


# The batches, line by line. Change events carry change_op and change_seq.
BATCHES: dict[str, dict[int, list[dict[str, Any]]]] = {
    "timestamp_to_change_log": {
        1: [
            customer("C900101", "standard", "Arkton", "2026-04-06T09:00:00Z"),
            customer("C900101", "standard", "Brimley", "2026-04-06T09:00:00Z"),  # tie: same updated_at, other city
            customer("C900102", "plus", "Arkton", "2026-04-06T09:30:00Z"),
            customer("C900102", "plus", "Arkton", "2026-04-06T09:30:00Z"),  # exact duplicate
            customer("C900103", "gold", "Arkton", "2026-04-06T10:00:00Z"),
            customer("C900103", "standard", "Arkton", "2026-04-01T10:00:00Z"),  # older, arrives later
            customer("C900106", "standard", "Dunmore", "2026-04-01T10:00:00Z"),  # extract of 04-01
            customer("C900106", "gold", "Dunmore", "2026-04-06T10:00:00Z"),  # extract of 04-06
            customer("C900107", "standard", "Corvale", "2026-04-06T11:00:00Z"),  # deleted at the source before the full load
        ],
        # The full load as of 2026-04-07T00:00:00Z: every customer the source has then.
        2: [
            customer("C900101", "standard", "Brimley", "2026-04-06T09:00:00Z"),
            customer("C900102", "plus", "Arkton", "2026-04-06T09:30:00Z"),
            customer("C900103", "gold", "Arkton", "2026-04-06T10:00:00Z"),
            customer("C900106", "gold", "Dunmore", "2026-04-06T10:00:00Z"),
        ],
        3: [
            customer("C900104", "plus", "Brimley", "2026-04-07T10:00:00Z", "update", 1005),  # later seq, earlier line
            customer("C900104", "standard", "Brimley", "2026-04-07T10:00:00Z", "insert", 1004),
            customer("C900101", "standard", "Corvale", "2026-04-07T08:00:00Z", "update", 1001),
            customer("C900103", "plus", "Arkton", "2026-04-05T00:00:00Z", "update", 1002),  # earlier than its 04-06 row
            delete("C900102", "2026-04-07T09:00:00Z", 1003),
            # the log starts before the last extract: it replays 04-05, then the 04-06 change
            customer("C900106", "plus", "Dunmore", "2026-04-05T00:00:00Z", "update", 1006),
            customer("C900106", "gold", "Dunmore", "2026-04-06T10:00:00Z", "update", 1007),
        ],
        4: [customer("C900105", "standard", "Arkton", "2026-04-09T09:00:00Z")],  # no change events: refused
    },
    "change_log_to_timestamp": {
        1: [
            customer("C900101", "standard", "Arkton", "2026-04-06T09:00:00Z", "insert", 1001),
            customer("C900102", "plus", "Arkton", "2026-04-06T09:30:00Z", "insert", 1002),
            delete("C900102", "2026-04-06T09:45:00Z", 1003),
            customer("C900103", "gold", "Arkton", "2026-04-06T10:00:00Z", "insert", 1004),
            customer("C900106", "standard", "Dunmore", "2026-04-01T10:00:00Z", "insert", 1005),
            customer("C900106", "plus", "Dunmore", "2026-04-05T00:00:00Z", "update", 1007),
            customer("C900106", "gold", "Dunmore", "2026-04-06T10:00:00Z", "update", 1008),
            customer("C900107", "standard", "Corvale", "2026-04-06T11:00:00Z", "insert", 1009),  # its delete never logged
        ],
        # The full load as of 2026-04-07T00:00:00Z: C900102 (deleted at 09:45) and C900107 are not in it.
        2: [
            customer("C900101", "standard", "Arkton", "2026-04-06T09:00:00Z"),
            customer("C900103", "gold", "Arkton", "2026-04-06T10:00:00Z"),
            customer("C900106", "gold", "Dunmore", "2026-04-06T10:00:00Z"),
        ],
        3: [
            customer("C900101", "standard", "Brimley", "2026-04-07T09:00:00Z"),
            customer("C900101", "standard", "Corvale", "2026-04-07T09:00:00Z"),  # tie: same updated_at, other city
            customer("C900102", "plus", "Arkton", "2026-04-06T09:30:00Z"),  # deleted in the log, in the extract again
            customer("C900103", "plus", "Arkton", "2026-04-05T00:00:00Z"),  # earlier than its log version
            customer("C900104", "standard", "Brimley", "2026-04-07T11:00:00Z"),
            customer("C900104", "standard", "Brimley", "2026-04-07T11:00:00Z"),  # exact duplicate
            customer("C900106", "gold", "Dunmore", "2026-04-06T10:00:00Z"),  # the extract shows the log's last change
        ],
        4: [customer("C900105", "standard", "Arkton", "2026-04-09T09:00:00Z", "insert", 1006)],  # change events: refused
    },
}

# The capture mode that bronze.toml declares for customers in each phase.
MODES = {
    "timestamp_to_change_log": {1: "timestamp", 2: "change_log", 3: "change_log", 4: "change_log"},
    "change_log_to_timestamp": {1: "change_log", 2: "timestamp", 3: "timestamp", 4: "timestamp"},
}

# Expected silver.customers after each phase: (segment, city, is_deleted, updated_at, _mg_capture, _mg_seq).
# Written by hand from the rules in README.md, "Capture modes": the latest change in the key's sequence
# decides; a change that arrives late with an earlier source time does not change the current state; a key
# that the full load does not have is deleted at its time.
State = tuple[str | None, str | None, bool, str, str, int | None]
C900107_LIVE_T: State = ("standard", "Corvale", False, "2026-04-06T11:00:00Z", "timestamp", None)
C900107_LIVE_L: State = ("standard", "Corvale", False, "2026-04-06T11:00:00Z", "change_log", 1009)
C900107_DELETED: State = ("standard", "Corvale", True, FULL_LOAD_AS_OF, "full_load", None)
EXPECTED_STATE: dict[str, dict[int, dict[str, State]]] = {
    "timestamp_to_change_log": {
        1: {
            # the tie: the later arrival (line 2, Brimley)
            "C900101": ("standard", "Brimley", False, "2026-04-06T09:00:00Z", "timestamp", None),
            "C900102": ("plus", "Arkton", False, "2026-04-06T09:30:00Z", "timestamp", None),
            # the newer source time wins over the later arrival
            "C900103": ("gold", "Arkton", False, "2026-04-06T10:00:00Z", "timestamp", None),
            "C900106": ("gold", "Dunmore", False, "2026-04-06T10:00:00Z", "timestamp", None),
            "C900107": C900107_LIVE_T,
        },
        2: {
            # the full load's rows: the same source times as the extract's, arrived later
            "C900101": ("standard", "Brimley", False, "2026-04-06T09:00:00Z", "full_load", None),
            "C900102": ("plus", "Arkton", False, "2026-04-06T09:30:00Z", "full_load", None),
            "C900103": ("gold", "Arkton", False, "2026-04-06T10:00:00Z", "full_load", None),
            "C900106": ("gold", "Dunmore", False, "2026-04-06T10:00:00Z", "full_load", None),
            # not in the full load: deleted at its time, with its last known attributes
            "C900107": C900107_DELETED,
        },
        3: {
            "C900101": ("standard", "Corvale", False, "2026-04-07T08:00:00Z", "change_log", 1001),
            # deleted: keeps its last known attributes
            "C900102": ("plus", "Arkton", True, "2026-04-07T09:00:00Z", "change_log", 1003),
            # the log's change of 04-05 arrives late: the full load's 04-06 row stays the current state
            "C900103": ("gold", "Arkton", False, "2026-04-06T10:00:00Z", "full_load", None),
            # same second: the higher sequence number
            "C900104": ("plus", "Brimley", False, "2026-04-07T10:00:00Z", "change_log", 1005),
            # same instant as the extract's and the full load's rows: the change event (with a sequence number) comes after them
            "C900106": ("gold", "Dunmore", False, "2026-04-06T10:00:00Z", "change_log", 1007),
            "C900107": C900107_DELETED,
        },
    },
    "change_log_to_timestamp": {
        1: {
            "C900101": ("standard", "Arkton", False, "2026-04-06T09:00:00Z", "change_log", 1001),
            "C900102": ("plus", "Arkton", True, "2026-04-06T09:45:00Z", "change_log", 1003),
            "C900103": ("gold", "Arkton", False, "2026-04-06T10:00:00Z", "change_log", 1004),
            "C900106": ("gold", "Dunmore", False, "2026-04-06T10:00:00Z", "change_log", 1008),
            "C900107": C900107_LIVE_L,
        },
        2: {
            # same instant as the full load's row: the change event (with a sequence number) comes after it
            "C900101": ("standard", "Arkton", False, "2026-04-06T09:00:00Z", "change_log", 1001),
            # not in the full load, deleted before it: the delete stays, at its own time
            "C900102": ("plus", "Arkton", True, "2026-04-06T09:45:00Z", "change_log", 1003),
            "C900103": ("gold", "Arkton", False, "2026-04-06T10:00:00Z", "change_log", 1004),
            "C900106": ("gold", "Dunmore", False, "2026-04-06T10:00:00Z", "change_log", 1008),
            # not in the full load and live before it: deleted at its time
            "C900107": C900107_DELETED,
        },
        3: {
            # the tie: the later arrival (Corvale)
            "C900101": ("standard", "Corvale", False, "2026-04-07T09:00:00Z", "timestamp", None),
            # the extract's row (09:30) is older than the log's delete (09:45): still deleted
            "C900102": ("plus", "Arkton", True, "2026-04-06T09:45:00Z", "change_log", 1003),
            # the extract's 04-05 row arrives late: the log's 04-06 insert stays the current state
            "C900103": ("gold", "Arkton", False, "2026-04-06T10:00:00Z", "change_log", 1004),
            "C900104": ("standard", "Brimley", False, "2026-04-07T11:00:00Z", "timestamp", None),
            # same instant as the log's change: the change event (with a sequence number) comes after the rows
            "C900106": ("gold", "Dunmore", False, "2026-04-06T10:00:00Z", "change_log", 1008),
            "C900107": C900107_DELETED,
        },
    },
}

# Expected silver.customer_versions after each phase, per key: sorted (updated_at, city or "-" for a tombstone, op or "-").
# A full load's row with the same updated_at and attributes as an extract's row is the same version.
Version = tuple[str, str, str]
FULL_LOAD_DELETE: Version = (FULL_LOAD_AS_OF, "-", "delete")
EXPECTED_VERSIONS: dict[str, dict[int, dict[str, list[Version]]]] = {
    "timestamp_to_change_log": {
        1: {
            "C900101": [("2026-04-06T09:00:00Z", "Arkton", "-"), ("2026-04-06T09:00:00Z", "Brimley", "-")],
            "C900102": [("2026-04-06T09:30:00Z", "Arkton", "-")],
            "C900103": [("2026-04-01T10:00:00Z", "Arkton", "-"), ("2026-04-06T10:00:00Z", "Arkton", "-")],
            "C900106": [("2026-04-01T10:00:00Z", "Dunmore", "-"), ("2026-04-06T10:00:00Z", "Dunmore", "-")],
            "C900107": [("2026-04-06T11:00:00Z", "Corvale", "-")],
        },
        2: {
            "C900101": [("2026-04-06T09:00:00Z", "Arkton", "-"), ("2026-04-06T09:00:00Z", "Brimley", "-")],
            "C900102": [("2026-04-06T09:30:00Z", "Arkton", "-")],
            "C900103": [("2026-04-01T10:00:00Z", "Arkton", "-"), ("2026-04-06T10:00:00Z", "Arkton", "-")],
            "C900106": [("2026-04-01T10:00:00Z", "Dunmore", "-"), ("2026-04-06T10:00:00Z", "Dunmore", "-")],
            "C900107": [("2026-04-06T11:00:00Z", "Corvale", "-"), FULL_LOAD_DELETE],
        },
        3: {
            "C900101": [
                ("2026-04-06T09:00:00Z", "Arkton", "-"),
                ("2026-04-06T09:00:00Z", "Brimley", "-"),
                ("2026-04-07T08:00:00Z", "Corvale", "update"),
            ],
            "C900102": [("2026-04-06T09:30:00Z", "Arkton", "-"), ("2026-04-07T09:00:00Z", "-", "delete")],
            "C900103": [
                ("2026-04-01T10:00:00Z", "Arkton", "-"),
                ("2026-04-05T00:00:00Z", "Arkton", "update"),
                ("2026-04-06T10:00:00Z", "Arkton", "-"),
            ],
            "C900104": [("2026-04-07T10:00:00Z", "Brimley", "insert"), ("2026-04-07T10:00:00Z", "Brimley", "update")],
            "C900106": [
                ("2026-04-01T10:00:00Z", "Dunmore", "-"),
                ("2026-04-05T00:00:00Z", "Dunmore", "update"),
                ("2026-04-06T10:00:00Z", "Dunmore", "-"),
                ("2026-04-06T10:00:00Z", "Dunmore", "update"),
            ],
            "C900107": [("2026-04-06T11:00:00Z", "Corvale", "-"), FULL_LOAD_DELETE],
        },
    },
    "change_log_to_timestamp": {
        1: {
            "C900101": [("2026-04-06T09:00:00Z", "Arkton", "insert")],
            "C900102": [("2026-04-06T09:30:00Z", "Arkton", "insert"), ("2026-04-06T09:45:00Z", "-", "delete")],
            "C900103": [("2026-04-06T10:00:00Z", "Arkton", "insert")],
            "C900106": [
                ("2026-04-01T10:00:00Z", "Dunmore", "insert"),
                ("2026-04-05T00:00:00Z", "Dunmore", "update"),
                ("2026-04-06T10:00:00Z", "Dunmore", "update"),
            ],
            "C900107": [("2026-04-06T11:00:00Z", "Corvale", "insert")],
        },
        2: {
            "C900101": [("2026-04-06T09:00:00Z", "Arkton", "-"), ("2026-04-06T09:00:00Z", "Arkton", "insert")],
            "C900102": [("2026-04-06T09:30:00Z", "Arkton", "insert"), ("2026-04-06T09:45:00Z", "-", "delete")],
            "C900103": [("2026-04-06T10:00:00Z", "Arkton", "-"), ("2026-04-06T10:00:00Z", "Arkton", "insert")],
            "C900106": [
                ("2026-04-01T10:00:00Z", "Dunmore", "insert"),
                ("2026-04-05T00:00:00Z", "Dunmore", "update"),
                ("2026-04-06T10:00:00Z", "Dunmore", "-"),
                ("2026-04-06T10:00:00Z", "Dunmore", "update"),
            ],
            "C900107": [("2026-04-06T11:00:00Z", "Corvale", "insert"), FULL_LOAD_DELETE],
        },
        3: {
            "C900101": [
                ("2026-04-06T09:00:00Z", "Arkton", "-"),
                ("2026-04-06T09:00:00Z", "Arkton", "insert"),
                ("2026-04-07T09:00:00Z", "Brimley", "-"),
                ("2026-04-07T09:00:00Z", "Corvale", "-"),
            ],
            "C900102": [
                ("2026-04-06T09:30:00Z", "Arkton", "-"),
                ("2026-04-06T09:30:00Z", "Arkton", "insert"),
                ("2026-04-06T09:45:00Z", "-", "delete"),
            ],
            "C900103": [
                ("2026-04-05T00:00:00Z", "Arkton", "-"),
                ("2026-04-06T10:00:00Z", "Arkton", "-"),
                ("2026-04-06T10:00:00Z", "Arkton", "insert"),
            ],
            "C900104": [("2026-04-07T11:00:00Z", "Brimley", "-")],
            # the extract's 04-06 row is the same version as the full load's
            "C900106": [
                ("2026-04-01T10:00:00Z", "Dunmore", "insert"),
                ("2026-04-05T00:00:00Z", "Dunmore", "update"),
                ("2026-04-06T10:00:00Z", "Dunmore", "-"),
                ("2026-04-06T10:00:00Z", "Dunmore", "update"),
            ],
            "C900107": [("2026-04-06T11:00:00Z", "Corvale", "insert"), FULL_LOAD_DELETE],
        },
    },
}

# Expected gold.dim_customer_scd2 after each phase, per key in version order:
# (segment, city, valid_from, valid_to, is_current). Written by hand from the
# rules of Databricks AUTO CDC, SCD Type 2 (README.md, "Gold"): the key's
# changes in sequence; a change opens a version when it is the first, follows a
# delete or changes segment, city or signup_date; a version ends at the next
# one or at a delete (also the one a full load implies); a late change is
# inserted into the history. Two changes in the same instant leave the earlier
# one with an empty window.
Window = tuple[str, str, str, str | None, bool]
T0401, T0405, T0406 = "2026-04-01T10:00:00Z", "2026-04-05T00:00:00Z", "2026-04-06T10:00:00Z"
C900107_OPEN: list[Window] = [("standard", "Corvale", "2026-04-06T11:00:00Z", None, True)]
C900107_CLOSED: list[Window] = [("standard", "Corvale", "2026-04-06T11:00:00Z", FULL_LOAD_AS_OF, False)]
DUNMORE: list[Window] = [
    ("standard", "Dunmore", T0401, T0405, False),
    ("plus", "Dunmore", T0405, T0406, False),
    ("gold", "Dunmore", T0406, None, True),
]
EXPECTED_SCD2: dict[str, dict[int, dict[str, list[Window]]]] = {
    "timestamp_to_change_log": {
        1: {
            # the tie: the earlier line has an empty window in the same second
            "C900101": [
                ("standard", "Arkton", "2026-04-06T09:00:00Z", "2026-04-06T09:00:00Z", False),
                ("standard", "Brimley", "2026-04-06T09:00:00Z", None, True),
            ],
            # the exact duplicate is one version
            "C900102": [("plus", "Arkton", "2026-04-06T09:30:00Z", None, True)],
            # by source time: the late arrival is the older version
            "C900103": [("standard", "Arkton", T0401, T0406, False), ("gold", "Arkton", T0406, None, True)],
            "C900106": [("standard", "Dunmore", T0401, T0406, False), ("gold", "Dunmore", T0406, None, True)],
            "C900107": C900107_OPEN,
        },
        2: {
            # the full load's rows repeat the versions; only C900107 changes: its window ends at the full load
            "C900101": [
                ("standard", "Arkton", "2026-04-06T09:00:00Z", "2026-04-06T09:00:00Z", False),
                ("standard", "Brimley", "2026-04-06T09:00:00Z", None, True),
            ],
            "C900102": [("plus", "Arkton", "2026-04-06T09:30:00Z", None, True)],
            "C900103": [("standard", "Arkton", T0401, T0406, False), ("gold", "Arkton", T0406, None, True)],
            "C900106": [("standard", "Dunmore", T0401, T0406, False), ("gold", "Dunmore", T0406, None, True)],
            "C900107": C900107_CLOSED,
        },
        3: {
            "C900101": [
                ("standard", "Arkton", "2026-04-06T09:00:00Z", "2026-04-06T09:00:00Z", False),
                ("standard", "Brimley", "2026-04-06T09:00:00Z", "2026-04-07T08:00:00Z", False),
                ("standard", "Corvale", "2026-04-07T08:00:00Z", None, True),
            ],
            # the delete closes the window; no current version
            "C900102": [("plus", "Arkton", "2026-04-06T09:30:00Z", "2026-04-07T09:00:00Z", False)],
            # the log's late 04-05 change is inserted into the history between 04-01 and 04-06
            "C900103": [
                ("standard", "Arkton", T0401, T0405, False),
                ("plus", "Arkton", T0405, T0406, False),
                ("gold", "Arkton", T0406, None, True),
            ],
            "C900104": [
                ("standard", "Brimley", "2026-04-07T10:00:00Z", "2026-04-07T10:00:00Z", False),
                ("plus", "Brimley", "2026-04-07T10:00:00Z", None, True),
            ],
            # the overlap: the log's 04-05 change is inserted; its 04-06 change repeats the extract's, no version
            "C900106": DUNMORE,
            "C900107": C900107_CLOSED,
        },
    },
    "change_log_to_timestamp": {
        1: {
            "C900101": [("standard", "Arkton", "2026-04-06T09:00:00Z", None, True)],
            # the delete closes the window; no current version
            "C900102": [("plus", "Arkton", "2026-04-06T09:30:00Z", "2026-04-06T09:45:00Z", False)],
            "C900103": [("gold", "Arkton", T0406, None, True)],
            "C900106": DUNMORE,
            "C900107": C900107_OPEN,
        },
        2: {
            # the full load's rows repeat the versions (same windows); C900107's window ends at the full load
            "C900101": [("standard", "Arkton", "2026-04-06T09:00:00Z", None, True)],
            "C900102": [("plus", "Arkton", "2026-04-06T09:30:00Z", "2026-04-06T09:45:00Z", False)],
            "C900103": [("gold", "Arkton", T0406, None, True)],
            "C900106": DUNMORE,
            "C900107": C900107_CLOSED,
        },
        3: {
            "C900101": [
                ("standard", "Arkton", "2026-04-06T09:00:00Z", "2026-04-07T09:00:00Z", False),
                ("standard", "Brimley", "2026-04-07T09:00:00Z", "2026-04-07T09:00:00Z", False),
                ("standard", "Corvale", "2026-04-07T09:00:00Z", None, True),
            ],
            # the extract's 09:30 row and the log's 09:30 insert are the same version; the delete closes it
            "C900102": [("plus", "Arkton", "2026-04-06T09:30:00Z", "2026-04-06T09:45:00Z", False)],
            # the extract's late 04-05 row is inserted into the history before the 04-06 version
            "C900103": [("plus", "Arkton", T0405, T0406, False), ("gold", "Arkton", T0406, None, True)],
            "C900104": [("standard", "Brimley", "2026-04-07T11:00:00Z", None, True)],
            # the overlap: the extract shows the log's last change, no version
            "C900106": DUNMORE,
            "C900107": C900107_CLOSED,
        },
    },
}


def write(landing: Path, direction: str, phase: int) -> None:
    date = DATES[phase]
    rows = BATCHES[direction][phase]
    content = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows).encode("utf-8")
    rel = f"customers/{date}.jsonl"
    (landing / "customers").mkdir(parents=True, exist_ok=True)
    (landing / rel).write_bytes(content)
    manifest: dict[str, Any] = {
        "generator": "morrow-glow capture scenario (demo/dbt/tests/capture_scenario.py)",
        "synthetic": True,
        "data_license": "CC0-1.0",
        "batch_date": date,
        "scenario": {"direction": direction, "phase": phase},
        "files": [{"table": "customers", "path": rel, "rows": len(rows), "sha256": hashlib.sha256(content).hexdigest()}],
    }
    if phase == FULL_LOAD_PHASE:
        manifest["full_load"] = {"tables": ["customers"], "as_of": FULL_LOAD_AS_OF}
    elif "change_op" in rows[0]:
        manifest["cdc"] = {"tables": ["customers"], "op_column": "change_op", "seq_column": "change_seq"}
    (landing / "_manifests" / f"{date}.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def config(base: Path, direction: str, phase: int, out: Path) -> None:
    text = base.read_text(encoding="utf-8")
    line = re.compile(r'^customers = \{ mode = "(timestamp|change_log)", key = "customer_id" \}$', re.M)
    if len(line.findall(text)) != 1:
        raise SystemExit(f"error: {base} has no single [capture] line for customers")
    mode = MODES[direction][phase]
    out.write_text(line.sub(f'customers = {{ mode = "{mode}", key = "customer_id" }}', text), encoding="utf-8")


def dump_sql() -> str:
    keys = ", ".join(f"'{k}'" for k in KEYS)
    ts = f"'{TIMESTAMP_FORMAT}'"
    parts = [
        "select 'bronze' as t, "
        "customer_id || ' ' || _mg_source_file || ':' || lpad(cast(_mg_source_line as varchar), 3, '0') as k, "
        "to_json(struct_pack(customer_id := customer_id, segment := segment, city := city, updated_at := updated_at, "
        "_mg_op := _mg_op, _mg_seq := _mg_seq, _mg_capture := _mg_capture, _mg_full_load_at := _mg_full_load_at, "
        "_mg_batch_date := _mg_batch_date, _dlt_load_id := _dlt_load_id))::varchar as j "
        # By name: raw_customers has no change-event columns until a change log is loaded, no
        # full-load column until a full load.
        "from (select * from lake.bronze.raw_customers union all by name "
        "select cast(null as varchar) as _mg_op, cast(null as bigint) as _mg_seq, "
        "cast(null as varchar) as _mg_full_load_at where false) "
        f"where customer_id in ({keys})",
        "select 'customers' as t, customer_id as k, to_json(struct_pack(segment := segment, city := city, "
        f"is_deleted := is_deleted, deleted_at := strftime(deleted_at, {ts}), updated_at := strftime(updated_at, {ts}), "
        "_mg_capture := _mg_capture, _mg_seq := _mg_seq, "
        f"_mg_source_file := _mg_source_file, _mg_source_line := _mg_source_line))::varchar as j "
        f"from lake.silver.customers where customer_id in ({keys})",
        "select 'versions' as t, customer_version_id as k, to_json(struct_pack(customer_id := customer_id, "
        f"segment := segment, city := city, updated_at := strftime(updated_at, {ts}), _mg_op := _mg_op, _mg_seq := _mg_seq, "
        "_mg_capture := _mg_capture))::varchar as j "
        f"from lake.silver.customer_versions where customer_id in ({keys})",
        "select 'scd2' as t, customer_version_id as k, to_json(struct_pack(customer_id := customer_id, "
        f"version_number := version_number, segment := segment, city := city, valid_from := strftime(valid_from, {ts}), "
        f"valid_to := strftime(valid_to, {ts}), is_current := is_current))::varchar as j "
        f"from lake.gold.dim_customer_scd2 where customer_id in ({keys})",
    ]
    return " union all ".join(parts) + " order by t, k"


def read_dump(path: Path) -> dict[str, dict[str, dict[str, Any]]]:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            out: dict[str, dict[str, dict[str, Any]]] = {"bronze": {}, "customers": {}, "versions": {}, "scd2": {}}
            for record in json.loads(line):
                value = record["j"]
                out[record["t"]][record["k"]] = json.loads(value) if isinstance(value, str) else value
            return out
    raise SystemExit(f"error: no JSON result in {path}")


def ties(bronze: dict[str, dict[str, Any]]) -> list[tuple[str, str]]:
    """Ties among whole rows (timestamp rows and full loads): same key and updated_at, different contents.
    Computed from the Bronze rows, independently of the data test silver_timestamp_ties."""
    seen: dict[tuple[str, str], set[tuple[Any, ...]]] = {}
    for row in bronze.values():
        if row["_mg_capture"] in ("timestamp", "full_load"):
            seen.setdefault((row["customer_id"], row["updated_at"]), set()).add((row["segment"], row["city"]))
    return sorted(k for k, contents in seen.items() if len(contents) > 1)


def table(header: list[str], rows: list[list[Any]]) -> str:
    def cell(v: Any) -> str:
        return "" if v is None else str(v).replace("|", "\\|")

    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows]
    return "\n".join(lines)


def check(args: argparse.Namespace) -> int:
    direction, phase = args.direction, args.phase
    dump = read_dump(Path(args.dump))
    failures = 0

    def report(passed: bool, text: str, detail: str = "") -> None:
        nonlocal failures
        print(("ok - " if passed else "not ok - ") + text)
        if not passed:
            failures += 1
            for line in detail.splitlines()[:6]:
                print(f"#   {line}")

    label = f"capture scenario {direction}, phase {phase}"
    expected_state = EXPECTED_STATE[direction][phase]
    got_state = {
        k: (
            r["segment"],
            r["city"],
            r["is_deleted"],
            r["updated_at"],
            r["_mg_capture"],
            r["_mg_seq"],
        )
        for k, r in dump["customers"].items()
    }
    for key, want in expected_state.items():
        report(got_state.get(key) == want, f"{label}: silver.customers {key} is {want}", f"got {got_state.get(key)}")
    report(
        set(got_state) == set(expected_state),
        f"{label}: silver.customers holds exactly {sorted(expected_state)} of the scenario's keys",
        f"got {sorted(got_state)}",
    )
    expected_versions = EXPECTED_VERSIONS[direction][phase]
    got_versions: dict[str, list[Version]] = {}
    for v in dump["versions"].values():
        got_versions.setdefault(v["customer_id"], []).append((v["updated_at"], v["city"] or "-", v["_mg_op"] or "-"))
    for key, versions in expected_versions.items():
        got = sorted(got_versions.get(key, []))
        report(
            got == sorted(versions), f"{label}: silver.customer_versions {key} has the versions {sorted(versions)}", f"got {got}"
        )
    expected_scd2 = EXPECTED_SCD2[direction][phase]
    got_scd2: dict[str, list[tuple[int, Window]]] = {}
    for r in dump["scd2"].values():
        window = (r["segment"], r["city"], r["valid_from"], r["valid_to"], r["is_current"])
        got_scd2.setdefault(r["customer_id"], []).append((r["version_number"], window))
    for key, windows in expected_scd2.items():
        got_windows = [w for _n, w in sorted(got_scd2.get(key, []))]
        report(
            got_windows == windows,
            f"{label}: gold.dim_customer_scd2 {key} has the windows {windows}",
            f"got {got_windows}",
        )
    report(
        set(got_scd2) == set(expected_scd2),
        f"{label}: gold.dim_customer_scd2 holds exactly {sorted(expected_scd2)} of the scenario's keys",
        f"got {sorted(got_scd2)}",
    )
    found_ties = ties(dump["bronze"])
    print(f"# ties among whole rows in Bronze (same key and updated_at, different contents): {found_ties or 'none'}")

    if args.report:
        write_report(Path(args.report), direction, phase, dump, found_ties)
    return 1 if failures else 0


def write_report(
    path: Path, direction: str, phase: int, dump: dict[str, dict[str, dict[str, Any]]], found_ties: list[Any]
) -> None:
    modes = MODES[direction]
    loads = sorted({r["_dlt_load_id"] for r in dump["bronze"].values()}, key=lambda x: tuple(int(p) for p in x.split(".")))
    load_number = {load: n for n, load in enumerate(loads, start=1)}
    out = [
        f"## Phase {phase}: customers declared `{modes[phase]}`"
        + (f" (switched from `{modes[phase - 1]}`)" if phase > 1 and modes[phase] != modes[phase - 1] else "")
        + (f"; a full load as of {FULL_LOAD_AS_OF}" if phase == FULL_LOAD_PHASE else ""),
        "",
        "Bronze rows of the scenario's customers (raw_customers), in arrival order. `load` numbers the scenario's loads.",
        "",
        table(
            ["file:line", "customer", "segment", "city", "updated_at", "op", "seq", "_mg_capture", "full load as of", "load"],
            [
                [
                    k.split(" ", 1)[1],
                    r["customer_id"],
                    r["segment"],
                    r["city"],
                    r["updated_at"],
                    r["_mg_op"],
                    r["_mg_seq"],
                    r["_mg_capture"],
                    r.get("_mg_full_load_at"),
                    load_number[r["_dlt_load_id"]],
                ]
                for k, r in sorted(
                    dump["bronze"].items(), key=lambda kv: (load_number[kv[1]["_dlt_load_id"]], kv[0].split(" ", 1)[1])
                )
            ],
        ),
        "",
        "silver.customers (current state):",
        "",
        table(
            ["customer", "segment", "city", "is_deleted", "updated_at", "_mg_capture", "_mg_seq", "from"],
            [
                [
                    k,
                    r["segment"],
                    r["city"],
                    r["is_deleted"],
                    r["updated_at"],
                    r["_mg_capture"],
                    r["_mg_seq"],
                    f"{r['_mg_source_file']}:{r['_mg_source_line']}",
                ]
                for k, r in sorted(dump["customers"].items())
            ],
        ),
        "",
        "silver.customer_versions:",
        "",
        table(
            ["customer_version_id", "segment", "city", "updated_at", "op", "_mg_capture"],
            [
                [
                    k if len(k) < 40 else k[:36] + "…",
                    r["segment"],
                    r["city"],
                    r["updated_at"],
                    r["_mg_op"],
                    r["_mg_capture"],
                ]
                for k, r in sorted(dump["versions"].items(), key=lambda kv: (kv[1]["customer_id"], kv[1]["updated_at"], kv[0]))
            ],
        ),
        "",
        "gold.dim_customer_scd2, in version order (Databricks AUTO CDC, SCD Type 2: the key's changes in sequence; "
        "a late change is inserted into the history; a delete closes the window, also one that a full load implies "
        "(capture mode full_load in the versions table); an empty window is a version superseded in the same instant).",
        "",
        table(
            ["customer", "version", "segment", "city", "valid_from", "valid_to", "is_current", "window"],
            [
                [
                    r["customer_id"],
                    r["version_number"],
                    r["segment"],
                    r["city"],
                    r["valid_from"],
                    r["valid_to"],
                    r["is_current"],
                    "empty (same instant)" if r["valid_to"] == r["valid_from"] else "in effect",
                ]
                for _k, r in sorted(dump["scd2"].items(), key=lambda kv: (kv[1]["customer_id"], kv[1]["version_number"]))
            ],
        ),
        "",
        f"Ties among whole rows (same key and updated_at, different contents): {found_ties or 'none'}",
        "",
    ]
    with path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    w = sub.add_parser("write")
    w.add_argument("--landing", required=True, type=Path)
    c = sub.add_parser("config")
    c.add_argument("--base", required=True, type=Path)
    c.add_argument("--out", required=True, type=Path)
    k = sub.add_parser("check")
    k.add_argument("--dump", required=True)
    k.add_argument("--report")
    for p in (w, c, k):
        p.add_argument("--direction", required=True, choices=DIRECTIONS)
        p.add_argument("--phase", required=True, type=int, choices=(1, 2, 3, 4))
    sub.add_parser("dump-sql")
    args = parser.parse_args()
    if args.command == "write":
        write(args.landing, args.direction, args.phase)
        return 0
    if args.command == "config":
        config(args.base, args.direction, args.phase, args.out)
        return 0
    if args.command == "dump-sql":
        print(dump_sql())
        return 0
    if args.phase not in CHECKED_PHASES:
        raise SystemExit(f"error: phase {args.phase} is refused by the ingestion; there is nothing to check in Silver")
    return check(args)


if __name__ == "__main__":
    sys.exit(main())
