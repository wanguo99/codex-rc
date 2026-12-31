"""Explicitly bound refresh and quota checks, leaving 017 and earlier scripts unmodified."""

import unittest
from explain import BLANK_NATIVE, BLANK_PAGE
from replay_refresh import BLANK_REFRESH, blank_result, blank_events, identifier, BATCHES
from rollup import BLANK_FIELDS
import rollup
import navigation_019 as nav


class Refresh(unittest.TestCase):
    def test_identifier_scope(self):
        for batch in BATCHES:
            self.assertTrue(identifier(batch, "nav-disconnect").fullmatch("W20-057/066"))
            for invalid in ("W20-057/067", "a/b", "W20-057/066?secret"):
                self.assertFalse(identifier(batch, "nav-disconnect").fullmatch(invalid))
            self.assertFalse(identifier(batch, "clients").fullmatch("W20-057/066"))
        self.assertFalse(identifier("017", "nav-disconnect").fullmatch("W20-057/066"))

    def test_fresh_pending_is_separate_from_prior_requests(self):
        counts = dict.fromkeys(BLANK_FIELDS | BLANK_REFRESH, 0)
        counts.update(
            installed=2,
            confirmedSend=1,
            reloadStarted=1,
            reloadHistoryRequests=1,
            reloadHistoryReceived=1,
            priorPendingRequests=2,
            freshPendingRequests=1,
        )
        row = dict(
            case="immediate",
            events=counts,
            checks=[dict(id=k) for k in BLANK_PAGE | {"INT-035.pending"}],
            serviceChecks=[dict(id=k) for k in BLANK_NATIVE],
        )
        self.assertTrue(blank_result("blank-immediate", row))
        partial = counts.copy()
        del partial["freshPendingRequests"], partial["priorPendingRequests"]
        partial["reload_pending_errors"] = 1
        self.assertEqual(blank_events(partial, passed=False), partial)
        self.assertFalse(blank_result("blank-immediate", dict(row, events=counts | partial)))
        with self.assertRaises(ValueError):
            blank_events(partial | {"reload_private_errors": 1}, passed=False)
        with self.assertRaises(ValueError):
            blank_events(partial | {"reload_pending_errors": True}, passed=False)
        self.assertEqual(blank_events(counts), counts)
        for field in BLANK_REFRESH:
            partial = counts.copy()
            del partial[field]
            self.assertFalse(blank_result("blank-immediate", dict(row, events=partial)))
            with self.assertRaises(ValueError):
                blank_events(partial)
        for delta in (dict(freshPendingRequests=0), dict(confirmedSend=2), dict(priorPendingRequests=False)):
            self.assertFalse(blank_result("blank-immediate", dict(row, events=counts | delta)))
        with self.assertRaises(ValueError):
            rollup.blank_events(counts)
        with self.assertRaises(ValueError):
            blank_events(counts | dict(extra=1))

        timed = dict(
            row,
            timing=dict(held=1, delayMs=950, cancelled=1, reloads=2, truncated=1, entryReads=1),
            events=counts
            | dict(
                limitsHeaders=200,
                limitsInterrupted=1,
                connections=2,
                disconnected=1,
                quotaReads=2,
                quotaInterval=30000,
                quotaAt1=500,
                quotaAt2=30500,
            ),
            checks=row["checks"] + [dict(id="F16-011.cancel"), dict(id="W20-057/066")],
        )
        probe = dict(case="nav-disconnect", checks=["INT-035.pending"])
        self.assertTrue(nav.assess(probe, timed))
        for n in (0, 2, True):
            self.assertFalse(nav.assess(probe, dict(timed, timing=timed["timing"] | {"entryReads": n})))
        for key, val in (
            ("quotaInterval", 29999),
            ("limitsInterrupted", 0),
            ("connections", 1),
            ("quotaReads", 3),
            ("quotaAt1", 499),
        ):
            self.assertFalse(nav.assess(probe, dict(timed, events=timed["events"] | {key: val})))

    def test_public_counters_and_labels(self):
        from replay_evidence import safe
        from replay_refresh import counters

        case = dict(failure="W20-057/066", case="nav-disconnect")
        b = next(iter(BATCHES))
        self.assertEqual(safe(case, b), {"failure": case["failure"]})
        for obj, version in [
            (case, "017"),
            (dict(case, case="nav-cut"), b),
            (dict(case, failure="W20-057/067"), b),
        ]:
            with self.assertRaises(ValueError):
                safe(obj, version)
        self.assertEqual(
            counters(dict(events={"text": "secret", "confirmedSend": 1})),
            dict(events={"confirmedSend": 1}, timing={}),
        )
        for obj in (
            dict(events={"quotaInterval": True}),
            dict(timing={"extra": 1}),
            dict(timing={"cancelled": -1}),
        ):
            with self.assertRaises(ValueError):
                counters(obj)

    def test_preflight_cannot_swallow_a_started_input(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from replay_evidence import collect

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            run = dict(
                attempt="a" * 32,
                batch="b" * 32,
                pins={},
                groups={},
                phase="source",
                state="failed",
                exception="ValueError",
                inputs=[["C", "ranks-confirm", "firefox", "touch"]],
                runner="f" * 64,
            )
            (folder / "run.json").write_text(json.dumps(run))
            row = dict(
                attempt=run["attempt"],
                group="C",
                case="ranks-confirm",
                engine="firefox",
                view="touch",
                phase="source",
                state="not-run",
            )

            def extract(record):
                (folder / "attempts.jsonl").write_text(json.dumps(record))
                return collect(folder, {}, [run], {"C": None})[1]

            self.assertEqual(extract(row)[0]["state"], "not-run")
            for record in (
                dict(row, state="started"),
                dict(row, state="passed"),
                dict(row, exit=0),
                dict(row, phase="probe"),
            ):
                with self.assertRaises(ValueError):
                    extract(record)
            (folder / "run.json").write_text(json.dumps(dict(run, state="finished")))
            with self.assertRaises(ValueError):
                extract(row)

    def test_no_trace_or_device_downgrade(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from replay_evidence import verify_report
        from scripts.build.common import digest

        with TemporaryDirectory() as tmp:
            trace = Path(tmp) / "test.trace"
            trace.write_text('[[0,1,"request",1,"H086"],[1,1,"response",1,200]]')
            group = {"trace": True}
            result = dict(browser="1.2", passed=True)
            row = dict(browser="1.2", traceSha256=digest(trace), events=2)
            self.assertEqual(verify_report(row, result, group, trace), dict(trace=digest(trace), errors={}))
            for change in (
                dict(events=True),
                dict(traceSha256="a" * 64),
                dict(browser="0.0"),
                dict(reason="timeout"),
                dict(failure="OK"),
                dict(line=1),
            ):
                with self.assertRaises(ValueError):
                    verify_report(row | change, result, group, trace)
            for wrong in (None, {}, {"trace": False}):
                with self.assertRaises(ValueError):
                    verify_report(row, result, wrong, trace)
            for target in [trace, trace.with_suffix(".missing")]:
                with self.assertRaises(ValueError):
                    verify_report(dict(browser="1.2"), result, group, target)
            failed = dict(passed=False, failure="missing", reason="timeout")
            self.assertEqual(
                verify_report(
                    dict(failure="missing", reason="timeout"), failed, group, trace.with_suffix(".missing")
                ),
                {},
            )

    def test_no_unregistered_pre_recorder_bypass(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from replay_evidence import ROOT, original_attempt

        published = ROOT / "docs/acceptance/recheck/inputs/runs.json"
        entries = json.loads(published.read_bytes())["attempts"]
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            raw = dict(
                runner=entries["order-confirm"]["tools"]["replay.py"],
                attempt=entries["order-confirm"]["attempt"],
            )
            (folder / "run.json").write_text(json.dumps(raw))
            (folder / "attempts.jsonl").write_text("")
            with self.assertRaisesRegex(ValueError, "Unknown pre-recorder"):
                original_attempt(folder, raw)
            self.assertIsNone(original_attempt(folder, dict(runner="0" * 64)))
