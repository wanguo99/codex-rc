"""Negative controls for the supplemental pagination verifier. No browser runs in this test."""

import json
from pathlib import Path
import tempfile
from unittest import TestCase

from fe11_paging import CHECKS, TITLES, verify_header, verify_log


def sample():
    lines = sorted({n for checks in CHECKS.values() for n in checks})
    calls = {str(n): "test digest" for n in lines}
    parts = ["TAP version 13"]
    for i, (title, sites, times) in enumerate(
        zip(
            TITLES,
            (lines[:12], lines[12:]),
            ({"single": 12000}, {"single": 12000, "elapsed": 21800, "notice": 250}),
            strict=True,
        ),
        1,
    ):
        parts.extend(
            (
                f"# Subtest: {title}",
                f"ok {i} - {title}",
                "# paging " + json.dumps(dict(lines=sites, timing=times)),
            )
        )
    parts.append("1..2\n# tests 2\n# suites 0\n# pass 2\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n")
    return "\n".join(parts), calls


class PagingChecks(TestCase):
    def test_require_two_complete_unique_results(self):
        text, calls = sample()
        self.assertEqual(len(verify_log(text, calls)), 2)
        for before, after in (
            ("ok 1 -", "not ok 1 -"),
            ("# skipped 0", "# skipped 1"),
            (TITLES[1], TITLES[0]),
            ("# paging ", "# missing "),
            ("133, 134", "133, 133"),
            ("12000", "NaN"),
        ):
            with self.subTest(before=before), self.assertRaises(ValueError):
                verify_log(text.replace(before, after), calls)

    def test_assertions_have_unambiguous_observed_lines(self):
        text, calls = sample()
        for changed in (dict(calls, extra="unused"), {**calls, "133": None}):
            with self.assertRaises(ValueError):
                verify_log(text, changed)
        del calls["133"]
        with self.assertRaises(ValueError):
            verify_log(text, calls)

    def test_optional_browser_binding_requires_the_same_snapshot(self):
        source = dict(commit="a", inventory="b", engine="chromium", source="c", assets="d", snapshot="e")
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "browser.jsonl"
            lines = [json.dumps(dict(record="snapshot", **source)), *(json.dumps(dict(id=k)) for k in CHECKS)]
            file.write_text("\n".join(lines))
            verify_header(file, source)
            for field in source:
                with self.subTest(field=field), self.assertRaises(ValueError):
                    verify_header(file, {**source, field: "other"})
            file.write_text("\n".join(lines[:-1]))
            with self.assertRaises(ValueError):
                verify_header(file, source)
