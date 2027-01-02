"""FE13 replay invariants, controlled local files only. Never starts a service."""

from collections import Counter
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe13_replay as replay
import fe13_replay_audit as review
from pair_evidence import ASSETS, Scenario, read_reports, resources

SHA = "b" * 40
PRIVATE = "internal-fixture-data"
SITE = "scripts/frontend_acceptance/fixture.mjs"


def save(path, obj):
    path.write_text(json.dumps(obj) + "\n")


def only(records, kind):
    return [r for r in records if r["record"] == kind]


class History(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = replay.catalog(replay.ROOT)

    def select(self, *args):
        return replay.choose(self.tasks, replay.parser().parse_args(args))

    def test_frozen_inputs_keep_all_sources_and_dimensions(self):
        self.assertEqual(len(self.tasks), 2556)
        self.assertEqual(len({task.case for task in self.tasks.values()}), 852)
        self.assertEqual(len({task.case.entry for task in self.tasks.values()}), 336)
        self.assertEqual(Counter(t.engine for t in self.tasks.values()), dict.fromkeys(replay.ENGINES, 852))
        self.assertEqual({t.case.backend for t in self.tasks.values()}, {"python"})
        self.assertEqual(sum(len(refs) for t in self.tasks.values() for refs, _ in t.groups), 3891)
        labels = {k for t in self.tasks.values() for k in t.labels()}
        active = {
            item["id"]
            for p in (replay.ROOT / "docs/product-inventory/interactions").glob("*.jsonl")
            for item in read_reports(p)
            if item.get("life", "生效") == "生效"
        }
        self.assertEqual(len(labels), 3688)
        self.assertLessEqual(labels, active)
        self.assertEqual(Counter(len(t.groups) for t in self.tasks.values()), {1: 2550, 2: 6})
        for t in self.tasks.values():
            if len(t.groups) > 1:
                self.assertEqual(t.case.entry, "connection_pair")
                versions = review.entry(t)["sources"]
                self.assertEqual([v["differences"][0]["label"] for v in versions], ["W06-021"] * 2)
                self.assertNotEqual(versions[0]["signatureSha256"], versions[1]["signatureSha256"])

    def test_explicit_filters_and_disjoint_shards(self):
        job = "connection_pair-python-firefox"
        self.assertEqual(
            self.select(
                "--prefix",
                "connection_pair-",
                "--entry",
                "connection_pair",
                "--case",
                "connection_pair-python",
                "--engine",
                "firefox",
                "--id",
                "W06-021",
            ),
            [job],
        )
        self.assertEqual(self.select("--job", job, "--job", job), [job])
        self.assertEqual(self.select("--start", "8", "--limit", "7"), list(self.tasks)[8:15])
        self.assertEqual(
            [name for i in range(1, 14) for name in self.select("--shard", f"{i}/13")], list(self.tasks)
        )
        for bad in (
            ("--job", "bad"),
            ("--entry", "account_pair", "--prefix", "connection_pair"),
            ("--prefix", ""),
            ("--job", job, "--engine", "chromium"),
            ("--limit", "0"),
            ("--start", "-1"),
            ("--shard", "0/5"),
            ("--shard", "5/4"),
            ("--shard", "1/2557"),
            ("--shard", "1/8", "--limit", "1"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.select(*bad)

    def test_empty_retry_file_never_expands_to_all_jobs(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "selection.txt"
            path.write_text(" \n\n")
            with self.assertRaises(ValueError):
                self.select("--jobs-file", str(path))
            with (
                patch.object(replay, "catalog", return_value=self.tasks),
                patch.object(replay, "run") as run,
                redirect_stderr(StringIO()),
            ):
                self.assertEqual(replay.main(["--list", "--jobs-file", str(path)]), 2)
                run.assert_not_called()
            job = "account_pair-python-webkit"
            path.write_text(job + "\n" + job + "\n")
            self.assertEqual(self.select("--jobs-file", str(path)), [job])

    def test_order_and_indirect_labels_remain_separate(self):
        task = self.tasks["pair_probe-python-chromium"]
        raw = [dict(r, engine=task.engine, browserVersion="80.0") for r in task.groups[0][1]]
        result, checks = replay.inspect(task, raw, {}, replay.ROOT)
        self.assertEqual((result["matched"], checks), ([0], []))
        self.assertEqual(sum(review.checks_by_origin(review.anchors(task, checks, raw)).values()), 0)
        self.assertEqual(
            Counter(link["kind"] for link in review.anchors(task, checks, raw)), {"order-trace": 7}
        )
        with self.assertRaises(ValueError):
            replay.inspect(task, raw[:-1], {}, replay.ROOT)
        parallel = self.tasks["receipt_parallel_pair-case-same-python-firefox"]
        reports = parallel.groups[0][1]
        checks = [dict(row=1, index=i, column="checks", **c) for i, c in enumerate(reports[0]["checks"], 1)]
        self.assertEqual(
            {(r["w"], r["kind"]) for r in review.anchors(parallel, checks, reports) if "w" in r},
            {("W21-102", "derived"), ("W21-159", "derived")},
        )

    def test_python_checks_inside_the_historical_browser_column(self):
        counts = Counter()
        origins = Counter()
        enrollment = set()
        for task in self.tasks.values():
            reports = task.groups[0][1]
            if task.case.entry not in ("enrollment_pair", "runtime_pair_targets"):
                continue
            checks = [
                dict(row=row, index=index, column=column, **check)
                for row, report in enumerate(reports, 1)
                for column in ("checks", "serviceChecks")
                for index, check in enumerate(report.get(column, ()), 1)
            ]
            links = list(review.anchors(task, checks, reports))
            counts.update(review.checks_by_origin(links))
            for item in links:
                if item["kind"] == "python-check":
                    enrollment.add(item["label"])
                    self.assertEqual(item["column"], "checks")
                    self.assertTrue(
                        item["source"].startswith("scripts/frontend_acceptance/enrollment_pair.py:")
                    )
                if item["kind"] == "native":
                    self.assertEqual(item["column"], "serviceChecks")
                    self.assertNotIn("w", item)
                origins[item["kind"]] += 1
        self.assertEqual(
            enrollment,
            {
                f"W05-{key}.{suffix}"
                for key in ("051", "103", "104", "105")
                for suffix in ("directory", "binding", "online", "ssh")
            },
        )
        self.assertEqual((origins["python-check"], counts["pythonChecks"]), (96, 96))
        self.assertEqual((origins["native"], counts["serviceChecks"]), (36, 36))
        self.assertEqual(sum(counts.values()), sum(origins.values()))

    def test_negative_triggers_and_controlled_text_are_flags_only(self):
        for label, kind in (
            ("W02-020.refused", "negative-label"),
            ("W22-092.gap", "negative-label"),
            ("W22-149.attempt", "dispatch-label"),
            ("W05-051.dispatch", "dispatch-label"),
            ("W10-150.request", "dispatch-label"),
            ("W19-105", "assertion"),
        ):
            item = dict(column="checks", id=label, scope="受控改写，仅触发拒绝")
            self.assertEqual(
                review.classification(item), (kind, ["negative-text", "controlled-text", "trigger-text"])
            )


class ReplayFiles(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.labels = ["W02-020.refused", "W22-149.attempt", "W05-012"]
        checks = [
            dict(
                id=key,
                scope=PRIVATE,
                input="mouse",
                viewport={"width": 1360, "height": 840},
                check=f"{SITE}:{n}",
            )
            for n, key in enumerate(self.labels, 1)
        ]
        self.new = dict(checks=checks, limits=[PRIVATE])
        self.old = dict(checks=checks[:-1], limits=[PRIVATE])
        self.case = Scenario("account_pair", "python")
        self.task = replay.Task(self.case, "chromium", [(["new:1"], [self.new]), (["old:1"], [self.old])])
        self.tasks = {self.task.name: self.task}
        self.info = {}
        self.serial = 0
        for group in "AB":
            root = self.home / group
            src = root / SITE
            src.parent.mkdir(parents=True)
            src.write_text("".join(f"check('{key}', true, 'fixture')\n" for key in self.labels))
            dist = root / "frontend/dist"
            dist.mkdir(parents=True)
            (dist / "index.html").write_text(group)
            (dist / "sw.js").write_text("worker")
            self.info[root] = dict(
                group=group,
                checkout=SHA,
                backend="e" * 40,
                backendTree="f" * 40,
                matrix="a" * 40,
                matrixSha256="c" * 64,
                tree=group,
                source="frontend",
                **resources(dist),
            )
        for mock in (
            patch.object(review, "catalog", return_value=self.tasks),
            patch.object(review, "archives"),
            patch.object(review, "verify", side_effect=self.info.__getitem__),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def record(self, group="A", *, output="current", version="123.0"):
        self.serial += 1
        root = self.home / group
        folder = root / ".local" / f"fe13-replay-{group}-{PRIVATE}-{self.serial}"
        folder.mkdir(parents=True)
        info = self.info[root]
        assets = {k: info[k] for k in ASSETS}
        snap = replay.snapshot(info, [self.task.name])
        save(folder / "snapshot.json", snap)

        def capture(case, engine, private, binary):
            self.assertEqual((case, engine, private, binary), (self.case, "chromium", folder, None))
            source = {"old": self.old, "different": dict(self.new, limits=["changed"])}.get(output, self.new)
            raw = dict(source, backend="python", browserVersion=version, engine=engine, **assets)
            target = folder / (self.task.name + ".jsonl")
            (folder / (self.task.name + ".log")).write_text(PRIVATE)
            if output == "empty":
                target.write_text("")
                raise ValueError(PRIVATE)
            if output == "timeout":
                raw.update(failed=self.labels[-1], kind="timeout")
            save(target, raw)
            if output == "timeout":
                raise ValueError(PRIVATE)
            return [raw]

        with patch.object(replay, "capture", side_effect=capture), patch.object(replay, "ROOT", root):
            result = replay.perform(self.task, folder, assets)
        self.finish(folder, result)
        return folder

    def finish(self, folder, result):
        save(folder / "results.jsonl", result)
        save(
            folder / "finished.json",
            dict(
                exit=int(result["status"] == "failed"),
                snapshotSha256=replay.digest(json.loads((folder / "snapshot.json").read_bytes())),
                resultsSha256=replay.file_hash(folder / "results.jsonl"),
            ),
        )

    def test_earlier_oracle_missing_checks_and_partial_failures_never_count(self):
        runs = [self.record(output=kind) for kind in ("old", "different", "timeout", "empty")]
        summary, rows, retry = review.audit(SHA, {"A": runs})
        attempts = only(rows, "attempt")
        self.assertEqual(
            [r["failure"] for r in attempts], ["earlier-oracle", "different-oracle", "timeout", "no-report"]
        )
        self.assertEqual(attempts[0]["matches"], [1])
        self.assertEqual(attempts[2]["stage"], self.labels[-1])
        self.assertEqual((summary["exit"], retry), (1, {"A": [self.task.name]}))
        self.assertFalse(only(rows, "check"))

    def test_ignored_gestures_are_diagnosed_without_promoting_a_partial_report(self):
        self.case = Scenario("enrollment_pair", "python", ("--gesture", "all"))
        self.task = replay.Task(self.case, "chromium", self.task.groups)
        self.tasks.clear()
        self.tasks[self.task.name] = self.task
        folder = self.record(output="timeout")
        path = folder / (self.task.name + ".jsonl")
        report = json.loads(path.read_bytes())
        report.pop("kind")
        report.pop("failed")
        reports = [dict(report, case="W05-" + key) for key in ("051", "103", "104", "105")]
        reports[1].update(failed="W05-103.local", kind="assertion")
        reports[2].update(failed="W05-104.local", kind="timeout")
        result = json.loads((folder / "results.jsonl").read_bytes())

        def write_reports():
            path.write_text("".join(json.dumps(r) + "\n" for r in reports))
            self.finish(folder, dict(result, rawSha256=replay.file_hash(path)))
            return review.audit(SHA, {"A": [folder]})

        summary, rows, retry = write_reports()
        self.assertEqual((summary["exit"], retry), (1, {"A": [self.task.name]}))
        (attempt,) = only(rows, "attempt")
        self.assertEqual(attempt["stage"], "W05-104.local")
        self.assertEqual(attempt["discarded"], {"checks": 12})
        self.assertEqual(
            attempt["failedReports"],
            [
                dict(row=2, failure="assertion", stage="W05-103.local"),
                dict(row=3, failure="timeout", stage="W05-104.local"),
            ],
        )
        self.assertFalse(only(rows, "check"))
        reports[1] = dict(case="W05-103", failed="service", error=PRIVATE)
        summary, rows, _ = write_reports()
        self.assertEqual(summary["exit"], 2)
        self.assertEqual(only(rows, "run")[0]["invalid"], "attempt-1/unverified-enrollment")
        self.assertFalse(only(rows, "attempt"))
        self.assertNotIn(PRIVATE, replay.encode(rows))

    def test_history_recovered_and_late_failure_have_distinct_states(self):
        batches = {
            "A": [self.record(output="timeout"), self.record()],
            "B": [self.record("B"), self.record("B", output="old")],
        }
        summary, rows, retry = review.audit(SHA, batches)
        self.assertEqual(summary["pairs"], {"observed/failed": 1})
        self.assertEqual(summary["groups"]["A"]["latest"]["counts"]["browserChecks"], 3)
        self.assertEqual(summary["groups"]["B"]["counts"]["browserChecks"], 3)
        self.assertEqual(summary["groups"]["B"]["latest"]["counts"]["browserChecks"], 0)
        self.assertEqual(summary["groups"]["B"]["latest"]["distinctW"], {})
        self.assertEqual(summary["groups"]["B"]["latest"]["failureKinds"], {"earlier-oracle": 1})
        self.assertEqual(summary["exit"], 1)
        self.assertEqual(summary["groups"]["A"]["counts"]["rerunAfterFailure"], 1)
        self.assertEqual(retry, {"A": [], "B": [self.task.name]})
        self.assertEqual(only(rows, "pair")[0]["A"]["attempts"], [[1, 1, "failed"], [2, 1, "observed"]])
        self.assertEqual(
            Counter(c["kind"] for c in only(rows, "check")),
            {"negative-label": 2, "dispatch-label": 2, "assertion": 2},
        )
        self.assertNotIn(PRIVATE, replay.encode(rows))
        self.assertNotIn(str(self.home), replay.encode(rows))

    def assertInvalid(self, folder):
        summary, rows, _ = review.audit(SHA, {"A": [folder]})
        self.assertEqual(summary["exit"], 2)
        self.assertEqual(summary["groups"]["A"]["counts"]["invalidRuns"], 1)
        self.assertFalse(only(rows, "attempt"))
        self.assertFalse(only(rows, "check"))

    def test_missing_and_truncated_files_exclude_entire_batch(self):
        for filename in (
            "snapshot.json",
            "results.jsonl",
            "finished.json",
            self.task.name + ".jsonl",
            self.task.name + ".log",
        ):
            with self.subTest(missing=filename):
                folder = self.record()
                (folder / filename).unlink()
                self.assertInvalid(folder)
        partial = self.record(output="timeout")
        with (partial / "results.jsonl").open("a") as out:
            out.write('{"name":"broken"')
        summary, rows, _ = review.audit(SHA, {"A": [partial, self.record()]})
        self.assertEqual(summary["exit"], 2)
        self.assertEqual(summary["groups"]["A"]["counts"]["quarantinedFailures"], 1)
        self.assertEqual(only(rows, "run")[0]["failedRows"], [[1, self.task.name]])
        self.assertEqual([row["run"] for row in only(rows, "attempt")], [2])

    def test_changed_selection_raw_log_and_static_digest(self):
        for filename, modify in (
            ("snapshot.json", lambda r: r.update(jobs=[self.task.name] * 2)),
            ("snapshot.json", lambda r: r.update(runner="0" * 64)),
            ("snapshot.json", lambda r: r.update(archives="0" * 64)),
            ("finished.json", lambda r: r.update(exit=1)),
            ("results.jsonl", lambda r: r.update(reason="capture")),
            (self.task.name + ".jsonl", lambda r: r.update(checks=[])),
        ):
            with self.subTest(file=filename):
                folder = self.record()
                path = folder / filename
                data = json.loads(path.read_bytes())
                modify(data)
                save(path, data)
                self.assertInvalid(folder)
        for filename in (self.task.name + ".log", "extra.log", "unknown.jsonl"):
            folder = self.record()
            (folder / filename).write_text("Traceback")
            self.assertInvalid(folder)

    def test_even_consistent_hashes_cannot_replace_source_or_older_oracle(self):
        earlier = self.record(output="old")
        original = json.loads((earlier / "results.jsonl").read_bytes())
        self.finish(earlier, dict(original, status="observed", reason=None))
        self.assertInvalid(earlier)
        for change in ("call", "engine", "backend", "static", "worker"):
            with self.subTest(change=change):
                folder = self.record()
                raw = folder / (self.task.name + ".jsonl")
                log = folder / (self.task.name + ".log")
                report = json.loads(raw.read_bytes())
                if change == "call":
                    # matches intentionally ignores line moves. The actual call must still be checked.
                    report["checks"][0]["check"] = SITE + ":2"
                elif change == "engine":
                    report["engine"] = "webkit"
                elif change == "backend":
                    report["backend"] = "rust"
                elif change == "worker":
                    log.write_text("unhandled error")
                else:
                    report["manifestSha256"] = "f" * 64
                save(raw, report)
                row = json.loads((folder / "results.jsonl").read_bytes())
                row.update(rawSha256=replay.file_hash(raw), logSha256=replay.file_hash(log))
                self.finish(folder, row)
                self.assertInvalid(folder)

    def test_candidates_groups_and_browsers_cannot_mix(self):
        a, b = self.record(), self.record("B")
        for batches in (
            {"A": [a, a]},
            {"A": [b]},
            {"A": [a, b]},
            {"C": [a]},
            {"A": [a], "B": [self.record("B", version="500.1")]},
        ):
            with self.assertRaises(ValueError):
                review.audit(SHA, batches)
        with self.assertRaises(ValueError):
            review.audit("f" * 40, {"A": [a]})
        with (
            patch.dict(self.info[self.home / "B"], {"backendTree": "changed"}),
            self.assertRaises(ValueError),
        ):
            review.audit(SHA, {"A": [a], "B": [b]})

    def test_required_coverage_and_exclusive_redacted_exports(self):
        unused = replay.Task(self.case, "firefox", self.task.groups)
        self.tasks[unused.name] = unused
        valid = self.record()
        self.assertEqual(review.audit(SHA, {"A": [valid]})[0]["exit"], 0)
        failed = self.record("B", output="old")
        summary = self.home / "summary.json"
        details = self.home / "details.jsonl"
        args = list(
            map(
                str,
                [
                    "--commit",
                    SHA,
                    "--require-all",
                    "--a",
                    valid,
                    "--b",
                    failed,
                    "--summary",
                    summary,
                    "--details",
                    details,
                    "--retry-dir",
                    self.home,
                ],
            )
        )
        self.assertEqual(review.main(args), 2)
        saved = json.loads(summary.read_bytes())
        self.assertEqual(saved["pairs"], {"observed/failed": 1, "absent/absent": 1})
        self.assertEqual(read_reports(details)[0], dict(record="summary", **saved))
        self.assertEqual((self.home / "retry-A.txt").read_text().splitlines(), [unused.name])
        self.assertEqual((self.home / "retry-B.txt").read_text().splitlines(), sorted(self.tasks))
        for path in (summary, details):
            self.assertNotIn(PRIVATE, path.read_text())
            self.assertNotIn(str(self.home), path.read_text())
        before = details.read_bytes()
        with redirect_stderr(StringIO()):
            self.assertEqual(review.main(args), 2)
        self.assertEqual(details.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
