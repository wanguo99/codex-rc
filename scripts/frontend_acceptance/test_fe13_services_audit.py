"""Exercise FE13 service auditing offline. Only Git projection and fixture templates are stubbed."""

from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe13_services_audit as review
from pair_evidence import resources

SHA = "a" * 40
SCRIPTS = "scripts/frontend_acceptance"
VERSION = "145.7"
PRIVATE = "private-data-stays-in-the-lab"
LABELS = ("W19-105.current", "W19-356.earlyEnd.gap", "W11-093.unavailable", "FE3.account.scope")


def write(path, value):
    path.write_text(json.dumps(value) + "\n")


def records(rows, kind):
    return [item for item in rows if item["record"] == kind]


class Templates(unittest.TestCase):
    def test_expected_assertions_cover_current_sets(self):
        spec, moved, active = review.references(Path(__file__).resolve().parents[2])
        a = review.catalog("A", "standard")
        b = review.catalog("B", "standard")
        self.assertEqual((len(a), len(b)), (234, 228))
        self.assertTrue(all(a[key].variant == "early-end" for key in a.keys() - b.keys()))
        self.assertEqual(
            set(spec), set(a) | set(review.catalog("A", "supplement")) | set(review.catalog("A", "retention"))
        )
        self.assertTrue(set(b) <= set(a))
        self.assertEqual((len(spec), len(moved)), (552, 12))
        self.assertIn("W19-356", active)
        self.assertTrue(set(moved) <= set(spec))
        self.assertTrue(all(labels[-1].endswith(".native") for labels in moved.values()))


class Audit(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.home = Path(sandbox.name).resolve()
        self.info = {}
        self.spec, self.moved = {}, {}
        self.active = {label[:7] for label in LABELS if label.startswith("W")}
        for group in "AB":
            root = self.home / group
            dist = root / "frontend/dist"
            dist.mkdir(parents=True)
            (dist / "index.html").write_text(group)
            (dist / "sw.js").write_text("worker")
            self.info[root] = dict(
                checkout=SHA,
                group=group,
                frontend=SHA if group == "B" else "b" * 40,
                tree=group,
                backend="b" * 40,
                backendTree="c" * 40,
                matrix="d" * 40,
                matrixSha256="f" * 64,
                **resources(dist),
            )
            sources = root / SCRIPTS
            sources.mkdir(parents=True)
            for filename in ("fixture.mjs", "registry_fixture.mjs", "catalog_batch_recovery_pair.mjs"):
                (sources / filename).write_text("".join(f"check('{key}', true, 'test')\n" for key in LABELS))
            for suite in ("uploads", "catalog"):
                (sources / f"fe11_{suite}_pair.py").write_text(
                    f"check('FE11.{suite}.native', True, 'test')\n"
                )
        for mock in (
            patch.object(review, "verify", side_effect=self.info.__getitem__),
            patch.object(review, "references", return_value=(self.spec, self.moved, self.active)),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.serial = 0

    def run_dir(
        self,
        group="A",
        name="plan-default",
        *,
        mode="standard",
        engine="chromium",
        version=VERSION,
        ids=(0,),
        failed=False,
        native=False,
        moved=False,
    ):
        self.serial += 1
        key = name, engine
        probe = review.catalog(group, mode)[key]
        root = self.home / group
        folder = root / ".local" / f"fe11-{group}-{PRIVATE}-{self.serial}"
        folder.mkdir(parents=True)
        assets = {k: self.info[root][k] for k in review.ASSETS}
        flags = {mode: True} if mode != "standard" else {}
        write(folder / "snapshot.json", dict(group=group, selected=1, **assets, **flags))
        device = "touch" if probe.narrow else "mouse"
        checks = []
        for n in ids:
            file = "fixture"
            if moved:
                file = "registry_fixture" if n == 3 else "catalog_batch_recovery_pair"
            checks.append(
                dict(
                    id=LABELS[n],
                    scope=PRIVATE,
                    check=f"{SCRIPTS}/{file}.mjs:{n + 1}",
                    input=device,
                    viewport=review.DEVICES[device],
                )
            )
        raw = dict(
            engine=engine, browserVersion=version, backend="python", limits=[PRIVATE], checks=checks, **assets
        )
        if native:
            raw["serviceChecks"] = [
                dict(id=f"FE11.{probe.suite}.native", check=f"{probe.script}:1", scope=PRIVATE)
            ]
        flat = [
            dict(row=1, column=c, index=i, **v)
            for c in ("checks", "serviceChecks")
            for i, v in enumerate(raw.get(c, ()), 1)
        ]
        signature = [(c["column"], c["id"], c["check"]) for c in flat]
        canon = (name.replace("retention-drained-", "retention-"), engine)
        self.spec[canon] = review.checksum(review.encode(signature).encode())
        if moved:
            self.spec[canon] = "0" * 64
            self.moved[canon] = [c["id"] for c in flat]
        result = dict(name=name, engine=engine, args=list(probe.args), elapsed=1.0)
        if failed:
            result.update(status="failed", reason="ValueError")
            raw.update(failed=LABELS[0], kind="assertion", boundary={"categories": ["resize"]})
        else:
            result.update(status="observed", checks=flat, limits=[PRIVATE], version=version)
        write(folder / "results.jsonl", result)
        write(folder / f"{name}-{engine}.jsonl", raw)
        (folder / f"{name}-{engine}.log").write_text(PRIVATE)
        return folder

    def test_multiple_labs_keep_all_attempts_and_latest_state(self):
        batches = {
            "A": [self.run_dir(failed=True), self.run_dir()],
            "B": [self.run_dir("B"), self.run_dir("B", failed=True)],
        }
        summary, details = review.audit(SHA, batches)
        self.assertEqual(summary["exit"], 1)
        self.assertEqual(summary["pairs"], {"assertions/failed": 1})
        self.assertEqual(summary["groups"]["A"]["latest"]["counts"]["browserChecks"], 1)
        self.assertEqual(summary["groups"]["B"]["counts"]["browserChecks"], 1)
        self.assertEqual(summary["groups"]["B"]["latest"]["counts"]["browserChecks"], 0)
        self.assertEqual(summary["groups"]["B"]["latest"]["distinctW"], {})
        self.assertEqual(summary["groups"]["B"]["latest"]["failureKinds"], {"assertion": 1})
        self.assertEqual(summary["groups"]["A"]["counts"]["rerunAfterFailure"], 1)
        self.assertEqual(summary["groups"]["B"]["counts"]["failedLatest"], 1)
        self.assertEqual(
            records(details, "pair")[0]["A"]["attempts"], [[1, 1, "failed"], [2, 1, "assertions"]]
        )
        self.assertEqual([r["resizeErrors"] for r in records(details, "attempt") if "failure" in r], [1, 1])
        self.assertEqual([(r["group"], r["run"]) for r in records(details, "W")], [("A", 2), ("B", 1)])
        self.assertNotIn("pass", review.encode(details))

    def test_counterexample_negative_and_shutdown_control_are_separate(self):
        runs = [
            self.run_dir(name="report-early-end-default", ids=(0, 1)),
            self.run_dir(name="plan-narrow", ids=(2,)),
            self.run_dir(name="retention-drained-narrow", mode="drained"),
        ]
        summary, details = review.audit(SHA, {"A": runs}, ["retention"])
        self.assertEqual(summary["exit"], 2)
        self.assertEqual(summary["groups"]["A"]["counts"]["missingRequired"], 12)
        self.assertEqual(len(records(details, "missing")), 12)
        links = records(details, "W")
        self.assertEqual(
            [r["kind"] for r in links], ["counterexample", "counterexample", "negative", "shutdown-control"]
        )
        self.assertEqual(links[2]["viewport"], review.DEVICES["touch"])
        self.assertNotIn("browser", summary["groups"]["A"]["distinctW"])
        missing_gap = self.run_dir(name="report-early-end-default")
        self.assertQuarantined(missing_gap)

    def test_native_check_required_and_moved_sites_rechecked(self):
        upload = self.run_dir(name="uploads-default", mode="supplement", native=True)
        moved = self.run_dir(
            name="catalog-recovery-default", mode="supplement", native=True, ids=(0, 3), moved=True
        )
        summary, details = review.audit(SHA, {"A": [upload, moved]})
        self.assertEqual(summary["exit"], 0)
        self.assertEqual(summary["groups"]["A"]["counts"]["serviceChecks"], 2)
        self.assertEqual(len(records(details, "W")), 2)
        for path in (moved / "results.jsonl", moved / "catalog-recovery-default-chromium.jsonl"):
            path.write_text(path.read_text().replace("catalog_batch_recovery_pair", "fixture"))
        self.assertQuarantined(moved)
        self.assertQuarantined(self.run_dir(name="uploads-default", mode="supplement"))

    def assertQuarantined(self, folder):
        summary, rows = review.audit(SHA, {"A": [folder]})
        self.assertEqual(summary["exit"], 2)
        self.assertEqual(summary["groups"]["A"]["counts"]["invalidRuns"], 1)
        self.assertEqual(records(rows, "attempt"), [])
        self.assertEqual(records(rows, "W"), [])

    def test_native_or_worker_failures_never_promote_browser_checks(self):
        folder = self.run_dir(name="uploads-default", mode="supplement", failed=True)
        path = folder / "uploads-default-chromium.jsonl"
        report = json.loads(path.read_bytes())
        report.pop("boundary")
        report.pop("kind")
        report["failed"] = "native"
        write(path, report)
        summary, rows = review.audit(SHA, {"A": [folder]})
        self.assertEqual(summary["exit"], 1)
        (attempt,) = records(rows, "attempt")
        self.assertEqual(attempt["failedReports"], [dict(row=1, failure="fixture", stage="native")])
        self.assertEqual(attempt["discarded"], {"checks": 1})
        self.assertEqual(summary["groups"]["A"]["latest"]["counts"]["browserChecks"], 0)
        self.assertFalse(records(rows, "W"))
        report.pop("failed")
        write(path, report)
        _, rows = review.audit(SHA, {"A": [folder]})
        (attempt,) = records(rows, "attempt")
        self.assertNotIn("stage", attempt)
        self.assertEqual(attempt["discarded"], {"checks": 1})
        self.assertFalse(records(rows, "W"))

    def test_incomplete_run_preserves_failures_and_continues_later_batches(self):
        broken = self.run_dir(failed=True)
        snapshot = broken / "snapshot.json"
        write(snapshot, dict(json.loads(snapshot.read_text()), selected=2))
        with (broken / "results.jsonl").open("a") as output:
            output.write('{"status":"observed"')
        summary, rows = review.audit(SHA, {"A": [broken, self.run_dir()]})
        self.assertEqual(summary["exit"], 2)
        self.assertEqual(summary["groups"]["A"]["counts"]["quarantinedFailures"], 1)
        self.assertEqual(summary["groups"]["A"]["invalid"][0]["received"], 1)
        self.assertEqual(records(rows, "run")[0]["failedRows"], [[1, "plan-default", "chromium"]])
        self.assertEqual([r["run"] for r in records(rows, "W")], [2])

    def test_worker_without_report_and_falsely_claimed_checks(self):
        failed = self.run_dir(failed=True)
        (failed / "plan-default-chromium.jsonl").write_text("")
        summary, rows = review.audit(SHA, {"A": [failed]})
        self.assertEqual(summary["exit"], 1)
        self.assertEqual(records(rows, "attempt")[0]["failure"], "no-report")
        self.assertFalse(records(rows, "W"))
        path = failed / "results.jsonl"
        write(path, dict(json.loads(path.read_text()), checks=[]))
        self.assertQuarantined(failed)

    def test_missing_truncated_or_extra_files_invalidate_entire_run(self):
        for name in (
            "snapshot.json",
            "results.jsonl",
            "plan-default-chromium.jsonl",
            "plan-default-chromium.log",
        ):
            with self.subTest(missing=name):
                folder = self.run_dir()
                (folder / name).unlink()
                self.assertQuarantined(folder)
        for name, data in (
            ("plan-default-chromium.jsonl", '{"engine":"chromium"'),
            ("plan-default-chromium.log", "unhandled exception"),
            ("extra.jsonl", "{}\n"),
            ("extra.log", "unrelated"),
        ):
            with self.subTest(bad=name):
                folder = self.run_dir()
                (folder / name).write_text(data)
                self.assertQuarantined(folder)
        duplicate = self.run_dir()
        snap, results = duplicate / "snapshot.json", duplicate / "results.jsonl"
        write(snap, dict(json.loads(snap.read_text()), selected=2))
        results.write_text(results.read_text() * 2)
        self.assertQuarantined(duplicate)

    def test_changed_snapshot_arguments_browser_or_service_input(self):
        for name, change in (
            ("snapshot.json", {"group": "B"}),
            ("snapshot.json", {"selected": 2}),
            ("snapshot.json", {"supplement": True, "retention": True}),
            ("snapshot.json", {"compressedSha256": "0" * 64}),
            ("results.jsonl", {"args": ["--narrow"]}),
            ("results.jsonl", {"engine": "unrecognized"}),
            ("results.jsonl", {"name": "unknown"}),
            ("results.jsonl", {"version": "0.0"}),
            ("results.jsonl", {"limits": ["different"]}),
            ("results.jsonl", {"elapsed": -1}),
            ("plan-default-chromium.jsonl", {"manifestSha256": "0" * 64}),
            ("plan-default-chromium.jsonl", {"backend": "rust"}),
            ("plan-default-chromium.jsonl", {"boundary": {}}),
        ):
            with self.subTest(file=name, change=change):
                folder = self.run_dir()
                path = folder / name
                write(path, dict(json.loads(path.read_text()), **change))
                self.assertQuarantined(folder)

    def test_indexed_checks_must_match_source_template_and_device(self):
        for change, both in (
            ({"scope": "different"}, False),
            ({"index": 2}, False),
            ({"check": f"{SCRIPTS}/fixture.mjs:2"}, True),
            ({"check": f"{SCRIPTS}/fixture.mjs:2", "id": LABELS[1]}, True),
            ({"input": "touch", "viewport": review.DEVICES["touch"]}, True),
            ({"viewport": {"width": 800, "height": 800}}, True),
        ):
            with self.subTest(change=change):
                folder = self.run_dir()
                paths = [folder / "results.jsonl"]
                if both:
                    paths.append(folder / "plan-default-chromium.jsonl")
                for path in paths:
                    row = json.loads(path.read_text())
                    row["checks"][0].update(change)
                    write(path, row)
                self.assertQuarantined(folder)
        missing_check = self.run_dir(ids=(0, 3))
        for path in (missing_check / "results.jsonl", missing_check / "plan-default-chromium.jsonl"):
            row = json.loads(path.read_text())
            row["checks"].pop()
            write(path, row)
        self.assertQuarantined(missing_check)
        # Without changing either report, an absent assertion in the actual source is rejected.
        source = self.home / "A" / SCRIPTS / "fixture.mjs"
        source.write_text("check('W11-009', true, 'wrong')\n")
        from fe11_replay_review import source_lines

        source_lines.cache_clear()
        self.assertQuarantined(self.run_dir())

    def test_candidate_contract_browser_and_lab_boundaries(self):
        a, b = self.run_dir(), self.run_dir("B")
        for batches in (
            {"A": [a, a]},
            {"A": [b]},
            {"A": [a, b]},
            {"C": [a]},
            {"A": [a], "B": [self.run_dir("B", version="99.0")]},
        ):
            with self.subTest(batches=batches), self.assertRaises(ValueError):
                review.audit(SHA, batches)
        with self.assertRaises(ValueError):
            review.audit("c" * 40, {"A": [a]})
        info = self.info[self.home / "B"]
        for field in ("backendTree", "matrixSha256", "checkout", "group"):
            with (
                self.subTest(field=field),
                patch.dict(info, {field: "changed"}),
                self.assertRaises(ValueError),
            ):
                review.audit(SHA, {"A": [a], "B": [b]})

    def test_multiple_paths_cli_keeps_raw_fields_private_and_never_overwrites(self):
        a1, a2, b = self.run_dir(failed=True), self.run_dir(), self.run_dir("B")
        summary, details = self.home / "summary.json", self.home / "details.jsonl"
        args = list(
            map(str, ["--commit", SHA, "--a", a1, a2, "--b", b, "--summary", summary, "--details", details])
        )
        self.assertEqual(review.main(args), 1)
        for path in (summary, details):
            self.assertNotIn(str(self.home), path.read_text())
            self.assertNotIn(PRIVATE, path.read_text())
        result = json.loads(summary.read_text())
        self.assertEqual(result["groups"]["A"]["runs"], 2)
        self.assertEqual(result["pairs"], {"assertions/assertions": 1})
        rows = review.read_reports(details)
        self.assertEqual(rows[0], dict(record="summary", **result))
        self.assertEqual(len(records(rows, "attempt")), 3)
        before = details.read_bytes()
        with redirect_stderr(StringIO()):
            self.assertEqual(review.main(args), 2)
            self.assertEqual(review.main(["--commit", SHA, "--a", str(a1), str(a1)]), 2)
        self.assertEqual(before, details.read_bytes())


if __name__ == "__main__":
    unittest.main()
