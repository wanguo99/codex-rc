"""Reject backend-only success, misplaced setup assertions and truncated performance reports."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from fe11_browser import bases
from fe11_non_tap import RECEIPTS, child_checks, driver_source, login, receipts, timeline


class NonTapEvidenceTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.lab = Path(directory.name)

    def test_https_requires_the_same_engine_and_both_successes(self):
        log = """webkit PASS HTTPS simultaneous login, reload and logout [ 200, 409 ]
webkit terminal click to ready (ms) 123
webkit PASS HTTPS WSS SSH PTY echo, reopen and server logout
"""
        login(log, "webkit")
        login(log.replace("200, 409", "409, 200"), "webkit")
        for wrong in (
            log.replace("409", "200"),
            log.replace("webkit", "chromium", 1),
            log.splitlines()[0] + "\n",
        ):
            with self.assertRaises(ValueError):
                login(wrong, "webkit")

    def test_receipts_must_finish_all_cases(self):
        output = "".join(f"{name} (__main__.BrowserProbe.{name}) ... ok\n" for name in RECEIPTS)
        output += "\n" + "-" * 70 + "\nRan 6 tests in 10.20s\n\nOK\n"
        receipts(output)
        receipts(output.replace("... ok", "... Executing <Task pending> took 0.500 seconds\nok"))
        for wrong in (
            output.replace("... ok", "... skipped", 1),
            output.replace("6 tests", "5 tests"),
            output.replace("OK", "OK (skipped=1)"),
            output.replace("test_plan", "test_other"),
        ):
            with self.assertRaises(ValueError):
                receipts(wrong)

    def test_control_rows_are_per_child(self):
        directory = self.lab / "run/frontend/tests"
        directory.mkdir(parents=True)
        name = "frontend/tests/browser-receipts.mjs"
        lines = []
        rows = []
        for call in RECEIPTS.values():
            hits = {}
            for expr in (call,) if isinstance(call, str) else call:
                lines.append(expr)
                hits[f"{name}:{len(lines)}"] = 1
            rows.append(hits)
        (self.lab / "run" / name).write_text("\n".join(lines))

        def verify(data):
            (self.lab / "assertions.jsonl").write_text("\n".join(map(json.dumps, data)))
            child_checks(self.lab, "receipts")

        verify(rows)
        for bad in (rows[:-1], rows[::-1], rows[:-1] + [rows[0]]):
            with self.assertRaises(ValueError):
                verify(bad)

    def test_modified_or_missing_python_inputs_are_rejected(self):
        path = self.lab / "run/scripts/test-shared-login.py"
        path.parent.mkdir(parents=True)
        with patch("fe11_non_tap.archive", return_value={"scripts/test-shared-login.py": b"same"}):
            path.write_bytes(b"same")
            self.assertEqual(len(driver_source(self.lab, "revision", "login")), 64)
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                driver_source(self.lab, "revision", "login")

    def test_timeline_both_viewports_all_thresholds(self):
        rows = []
        for device in ("desktop", "mobile"):
            label = {"engine": "firefox", "device": device}
            rows.extend(
                (
                    dict(
                        label,
                        switching=dict(
                            switches=20,
                            subscribed=20,
                            growth=0,
                            sockets=1,
                            reopened=None if device == "desktop" else False,
                        ),
                    ),
                    dict(
                        label,
                        reading=dict(
                            drift=3,
                            jumped=False,
                            followed=True,
                            ordered=True,
                            cursor=True,
                            beforeJump=2,
                            getCount=3,
                            gaps=0,
                            duplicates=0,
                        ),
                    ),
                    dict(
                        label,
                        count=100,
                        writes=101,
                        paintP95=100,
                        echoP95=110,
                        missing=0,
                        blank=0,
                        unread=0,
                        replaced=0,
                        duplicates=0,
                        gets={"transcript": 0, "catalog": 0},
                    ),
                )
            )

        def verify(records):
            text = "\n> codex-rc-web test:timeline\n> node tests/timeline-performance.mjs\n\n"
            timeline(text + "\n".join(map(json.dumps, records)), "firefox")

        verify(rows)
        with self.assertRaises(ValueError):
            verify(rows[:-1])
        for index, field, key, value in (
            (0, "switching", "subscribed", 19),
            (3, "switching", "reopened", True),
            (1, "reading", "drift", 3.1),
            (4, "reading", "gaps", 1),
            (2, None, "count", 99),
            (2, None, "writes", 100),
            (2, None, "paintP95", 100.01),
            (2, None, "echoP95", float("nan")),
            (5, None, "device", "desktop"),
            (5, None, "engine", "webkit"),
            (5, "gets", "catalog", 1),
            (5, None, "blank", False),
        ):
            altered = deepcopy(rows)
            target = altered[index][field] if field else altered[index]
            target[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(altered)

    def test_setup_cannot_become_direct_by_changing_suite(self):
        key = "W08-058"
        source = "frontend/tests/workspace/fixture.mjs:1398"
        items = [dict(id=key, baseline={"references": {"V6068": ("断言", source)}})]
        found = {"V6068": {("timeline", source), ("workspace", source)}}
        sample = next(bases(items, found, set(), {}, {}, {}, {}, {}))
        self.assertEqual(sample["support"], ["V6068"])
        self.assertEqual(sample["direct"], [])
        self.assertEqual(sample["review"], ["support"])
        self.assertEqual(len(sample["hits"]["V6068"]), 2)
        case = "scripts/frontend_acceptance/case_groups/example.mjs:12"
        observed = next(bases(items, found, set(), {key: {("history", case)}}, {}, {}, {key: {case}}, {}))
        self.assertEqual(observed["direct"], ["case"])
        self.assertEqual(observed["support"], ["V6068"])
