"""Prove service results came from complete runs with the recorded inputs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe11_service_review import combine, inputs, review, summary
from fe11_services import Probe
from pair_evidence import ENGINES, resources


class ServiceReview(unittest.TestCase):
    def setUp(self):
        lab = TemporaryDirectory()
        self.addCleanup(lab.cleanup)
        self.root = Path(lab.name)
        self.folder = self.root / ".local" / "run"
        self.folder.mkdir(parents=True)
        dist = self.root / "frontend/dist"
        dist.mkdir(parents=True)
        (dist / "index.html").write_text("index")
        (dist / "sw.js").write_text("worker")
        self.assets = resources(dist)
        case = Probe("python", "clients", "", False)
        sample = {(case.name, engine): case for engine in ENGINES}
        single = patch("fe11_service_review.inputs", return_value=sample)
        self.addCleanup(single.stop)
        self.expected = single.start()
        self.build = dict(group="B", selected=3, **self.assets)
        (self.folder / "snapshot.json").write_text(json.dumps(self.build))
        self.source = "scripts/frontend_acceptance/isolated.mjs"
        p = self.root / self.source
        p.parent.mkdir(parents=True)
        lines = ["W18-701", "W18-702.empty.gap", "W19-701"]
        p.write_text("".join(f"check('{name}', true, 'fixture')\n" for name in lines))
        first, second, third = [
            dict(id=name, scope="fixture", check=self.source + ":" + str(n))
            for n, name in enumerate(lines, 1)
        ]
        self.records = []
        self.output = self.folder / "results.jsonl"
        for engine in ENGINES:
            raw = dict(
                self.assets,
                engine=engine,
                browserVersion="1.2",
                backend="python",
                limits=["synthetic"],
                checks=[first, second],
                serviceChecks=[third],
            )
            item = dict(
                name=case.name, engine=engine, args=[], status="observed", version="1.2", limits=raw["limits"]
            )
            item["checks"] = [
                dict(row=1, column=key, index=n, **check)
                for key in ("checks", "serviceChecks")
                for n, check in enumerate(raw[key], 1)
            ]
            self.records.append(item)
            self.path(engine).write_text(json.dumps(raw) + "\n")
            self.path(engine, "log").write_text("")
        self.write(self.records)

    def write(self, records):
        self.output.write_text("".join(json.dumps(a) + "\n" for a in records))

    def path(self, engine="chromium", extension="jsonl"):
        return self.folder / f"clients-default-{engine}.{extension}"

    def test_inputs_same_except_independent_diagnostic(self):
        sizes = {k: len(inputs(k)) for k in "ABCD"}
        self.assertEqual(sizes, dict(A=234, B=228, C=228, D=228))
        self.assertEqual(len(set(inputs("A")) - set(inputs("B"))), 6)
        self.assertEqual(inputs("A", True), inputs("B", True))
        fixed = inputs("D", True)
        self.assertEqual(len(fixed), 306)
        self.assertFalse(fixed.keys() & inputs("D").keys())
        for group in "ABC":
            info = inputs(group, True)
            self.assertEqual({k: p.args for k, p in info.items()}, {k: p.args for k, p in fixed.items()})
            for key, case in info.items():
                self.assertEqual(case.backend, "rust" if group == "C" else "python")
                self.assertEqual("--narrow" in case.args, case.narrow)

    def test_separate_service_checks_and_negative_observations(self):
        runs = {"B": review("B", self.folder)}
        rows = combine(runs)
        self.assertEqual(len(rows), 3)
        b = rows[0]["B"]
        self.assertEqual(b["directW"], ["W18-701"])
        self.assertEqual(b["negative"], ["W18-702.empty.gap"])
        self.assertEqual(b["serviceChecks"][0][0], "W19-701")
        s = summary(runs, rows)["B"]
        self.assertEqual(s["gapRuns"], 3)
        self.assertEqual(s["checks"], 9)
        self.assertEqual(s["directW"], 1)

    def test_wrong_build_duplicate_arguments_and_scope_rejected(self):
        for key, bad in (
            ("args", ["--narrow"]),
            ("version", "2"),
            ("engine", "other"),
            ("name", "plan-default"),
            ("limits", ["changed"]),
            ("checks", []),
            ("status", "success"),
            ("reason", "timeout"),
        ):
            self.write([{**self.records[0], key: bad}, *self.records[1:]])
            with self.subTest(field=key), self.assertRaises(ValueError):
                review("B", self.folder)
        self.write(self.records + self.records[:1])
        with self.assertRaises(ValueError):
            review("B", self.folder)
        self.write(self.records)
        with self.assertRaises(ValueError):
            review("B", self.folder, supplement=True)
        with self.assertRaises(ValueError):
            review("D", self.folder)
        with self.assertRaises(ValueError):
            review("B", self.folder, binary=self.output)
        (self.root / "frontend/dist/index.html").write_text("changed")
        with self.assertRaises(ValueError):
            review("B", self.folder)

    def test_faulty_browser_or_fixture_rejected(self):
        self.path(extension="log").write_text("handler failed")
        with self.assertRaises(ValueError):
            review("B", self.folder)
        self.path(extension="log").write_text("")
        original = json.loads(self.path().read_text())
        for key, bad in (
            ("engine", "webkit"),
            ("backend", "rust"),
            ("failed", "W18-701"),
            ("boundary", {}),
            ("publicFiles", 20),
            ("checks", original["checks"][:1]),
        ):
            self.path().write_text(json.dumps({**original, key: bad}) + "\n")
            with self.subTest(field=key), self.assertRaises(ValueError):
                review("B", self.folder)

    def test_truncated_or_failed_runs_cannot_retain_checks(self):
        self.write(self.records[:1])
        self.output.write_text(self.output.read_text() + '{"unfinished"')
        with self.assertRaises(ValueError):
            review("B", self.folder)
        _, result = review("B", self.folder, partial=True)
        self.assertEqual(sum(r["status"] == "pending" for r in result.values()), 2)
        self.records[0]["status"] = "failed"
        self.write(self.records)
        with self.assertRaises(ValueError):
            review("B", self.folder)
        self.records[0].pop("checks")
        self.write(self.records)
        self.path().write_text(json.dumps(dict(failed="unpublishable details", kind="timeout")) + "\n")
        _, result = review("B", self.folder)
        self.assertEqual(result["clients-default", "chromium"], {"status": "failed", "failure": "timeout"})

    def test_compare_rejects_mixed_sets_engines_and_published_assets(self):
        snapshot, rows = review("B", self.folder)
        for extra in (dict(supplement=True), dict(publicFiles=100)):
            with self.assertRaises(ValueError):
                combine({"B": (snapshot, rows), "D": ({**snapshot, **extra}, rows)})
        newer = {k: {**r, "version": "1.3"} for k, r in rows.items()}
        with self.assertRaises(ValueError):
            combine({"A": (snapshot, rows), "B": (snapshot, newer)})
        runs = {k: (snapshot, rows) for k in "BCD"}
        runs["A"] = (snapshot, {**rows, ("gap", "chromium"): {"status": "failed", "failure": "assertion"}})
        result = summary(runs, combine(runs))
        self.assertEqual(result["AB"]["failed/-"], 1)
        self.assertEqual(result["CD"], {"observed/observed": 3})

    def test_retention_snapshot_cannot_substitute_for_regular_or_supplemental_runs(self):
        with self.assertRaises(ValueError):
            review("B", self.folder, retention=True)
        (self.folder / "snapshot.json").write_text(json.dumps(dict(self.build, retention=True)))
        for supplement in (False, True):
            with self.assertRaises(ValueError):
                review("B", self.folder, supplement=supplement)
        snapshot, rows = review("B", self.folder, retention=True)
        with self.assertRaises(ValueError):
            combine({"A": (snapshot, rows), "B": (self.build, rows)})


class ServiceSets(unittest.TestCase):
    def test_python_shutdown_control_is_separate(self):
        from fe11_service_review import inputs

        for group in ("A", "B"):
            jobs = inputs(group, drained=True)
            self.assertEqual(len(jobs), 6)
            self.assertTrue(jobs.keys().isdisjoint(inputs(group, retention=True)))
            for probe in jobs.values():
                self.assertEqual(probe.args[:2], ("--case", "drained"))
            with self.assertRaises(ValueError):
                inputs(group, retention=True, drained=True)
        for group in ("C", "D"):
            with self.assertRaises(ValueError):
                inputs(group, drained=True)

    def test_stage_sizes_and_distinct_inputs(self):
        keys = {
            (f"{suite}-{width}", engine)
            for suite in ("retention", "selection")
            for width in ("default", "narrow")
            for engine in ENGINES
        }
        for group in "ABCD":
            original = inputs(group)
            extra = inputs(group, supplement=True)
            added = inputs(group, retention=True)
            self.assertEqual((len(original), len(extra)), (234 if group == "A" else 228, 306))
            self.assertEqual(set(added), keys)
            self.assertFalse((original.keys() | extra.keys()) & added.keys())
            for probe in added.values():
                self.assertEqual(probe.backend, "python" if group in "AB" else "rust")
                self.assertEqual(probe.args, ("--narrow",) if probe.narrow else ())
            with self.assertRaises(ValueError):
                inputs(group, supplement=True, retention=True)


if __name__ == "__main__":
    unittest.main()
