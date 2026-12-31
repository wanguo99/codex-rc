"""The public upload report must never promote a rejected or truncated run."""

from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import ROOT
from paired import CLIENTS, summarize
from rollup import identity
from upload_recheck import CASES, ENGINES, GROUPS, VIEWS, safe_trace
from upload_recheck_results import OLD_RUNNERS, ledger, observations


class PublishedReceipts(unittest.TestCase):
    def test_pilot_sources_and_final_verdicts_are_preserved(self):
        matrix = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_bytes())
        report = ROOT / "docs/issues/recheck-upload.jsonl"
        inputs = set()
        seen = set()
        rejected = 0
        for item in report.read_bytes().splitlines():
            row = json.loads(item)
            group, case, engine, view = key = identity(row)
            self.assertEqual(row["batch"], matrix["batch"])
            self.assertEqual(row["run"], matrix["groups"][group]["run"])
            attempt = row["attempt"]
            self.assertNotIn((attempt, key), seen)
            seen.add((attempt, key))
            inputs.add(key)
            if case != "clients":
                self.assertIn((attempt, (group, "clients", engine, view)), seen)
                self.assertTrue(safe_trace(row["trace"]))
            self.assertIs(row["passed"], row["state"] == "passed")
            self.assertIs(row["basePassed"], row["state"] in ("passed", "extra-check-failed"))
            rejected += row["state"] == "extra-check-failed"
        self.assertGreater(rejected, 0)
        full = {case for case in CASES if not case.startswith("ready-")}
        self.assertTrue(set(product(GROUPS, full, ENGINES, VIEWS)) <= inputs)


class UploadLedger(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.base = self.folder / "base-results.jsonl"
        self.regular = self.folder / "results.jsonl"
        self.tools = {"replay.py": "a" * 64, "upload_recheck.py": "b" * 64}
        self.run = dict(phase="complete", state="failed", runner="a" * 64, tools=self.tools)

    def test_failed_observations_are_not_legacy_pass_ledgers(self):
        self.regular.write_text("{}\n")
        legacy = dict(self.run, runner=next(iter(OLD_RUNNERS)))
        self.assertEqual(ledger(self.folder, legacy), [{}])
        self.assertEqual(ledger(self.folder, dict(self.run, state="finished")), [{}])
        with self.assertRaises(ValueError):
            ledger(self.folder, self.run)
        self.base.write_text("{}\n")
        with self.assertRaises(ValueError):
            ledger(self.folder, self.run)
        self.regular.unlink()
        self.assertEqual(ledger(self.folder, self.run), [{}])
        for bad in (
            legacy,
            dict(self.run, tools={}),
            dict(self.run, phase="probe"),
            dict(self.run, state="finished"),
            dict(self.run, state="interrupted"),
        ):
            with self.assertRaises(ValueError):
                ledger(self.folder, bad)
        self.regular.symlink_to(self.base)
        with self.assertRaises(ValueError):
            ledger(self.folder, self.run)

    def test_missing_service_proof_fails_even_when_the_browser_succeeded(self):
        private = self.folder / "private"
        private.mkdir()
        proof = dict(run="test", frontendSha256="1" * 64, binarySha256="2" * 64, frontendFiles=2)
        run = dict(self.run, attempt="c" * 32, groups={"B": proof}, inputs=[], batch="test", pins={})
        events = []
        base = []
        for scenario in ("clients", "live-enter"):
            key = ["B", scenario, "chromium", "desktop"]
            run["inputs"].append(key)
            names = sorted(CLIENTS) if scenario == "clients" else ["INT.upload.control"]
            report = dict(
                engine="chromium",
                backend="python",
                browserVersion="123",
                publicFiles=2,
                trace=[],
                checks=[
                    dict(id=name, viewport=dict(width=1360, height=840), input="mouse") for name in names
                ],
            )
            (private / ("-".join(key) + ".out")).write_text(json.dumps(report))
            summary = summarize(report, 0, "chromium", "B", scenario, 2, "desktop")
            self.assertTrue(summary["passed"])
            label = dict(group="B", case=scenario, engine="chromium", view="desktop")
            base.append(dict(label, run="test", batch="test", **summary))
            event = dict(label, attempt=run["attempt"], phase="probe")
            events.append(dict(event, state="started"))
            events.append(
                dict(
                    event,
                    state="passed" if scenario == "clients" else "extra-check-failed",
                    elapsedMs=10,
                    checks=names,
                    exit=0,
                    browser="123",
                )
            )
        (self.folder / "run.json").write_text(json.dumps(run))
        self.base.write_text("\n".join(map(json.dumps, base)))

        def validate(lines):
            (self.folder / "attempts.jsonl").write_text("\n".join(map(json.dumps, lines)))
            return list(observations(self.folder, {}, "test", {"B": (proof, {"publicFiles": 2})}))

        pilot, rejected = validate(events)
        self.assertTrue(pilot["passed"])
        self.assertTrue(rejected["basePassed"])
        self.assertFalse(rejected["passed"])
        for changed in (
            events[:-1],
            events + events[-2:],
            events[:-1] + [dict(events[-1], state="passed")],
            events[:-1] + [dict(events[-1], failure="unknown")],
            events[:-1] + [dict(events[-1], attempt="d" * 32)],
        ):
            with self.assertRaises(ValueError):
                validate(changed)
