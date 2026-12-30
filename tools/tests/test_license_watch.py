"""Unit tests of the online comparison in tools/license_watch.py (no network)."""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import license_watch  # noqa: E402

COMPONENT = {
    "name": "example",
    "version": "1.0",
    "license": "LGPL-3.0-or-later",
    "license_checked": dt.date(2026, 12, 29),
    "watch": {"method": "pypi", "package": "example"},
}


def errors(component: dict, upstream: str) -> list[str]:
    report = license_watch.Report()
    answer = (upstream, component["version"], upstream)
    with mock.patch.object(license_watch, "upstream_licenses", return_value=answer):
        with contextlib.redirect_stdout(io.StringIO()):
            license_watch.license_watch([component], report)
    return report.errors


class UpstreamWords(unittest.TestCase):
    def test_the_license_is_compared_by_default(self) -> None:
        self.assertEqual(errors(COMPONENT, "LGPL-3.0-or-later"), [])
        self.assertEqual(len(errors(COMPONENT, "LGPL with exceptions")), 1)

    def test_recorded_words_are_accepted_and_others_still_fail(self) -> None:
        component = COMPONENT | {"upstream_license": "LGPL with exceptions"}
        self.assertEqual(errors(component, "LGPL with exceptions"), [])
        self.assertEqual(len(errors(component, "GPL-3.0-only")), 1)


if __name__ == "__main__":
    unittest.main()
