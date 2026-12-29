"""A/B replay diagnostics use only synthetic rows. No browser, product or lab is started."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import web_triage as w
from archive_results import publish

TASK = "catalog_paging_pair-python-"
NAME = TASK + "chromium"
FF = TASK + "firefox"


def ck(label, place):
    return dict(id=label, check=w.PREFIX + place)


PREVIOUS = ck("W08-060", "catalog_paging_pair.mjs:122")
CHECK = ck("W08-121", "catalog_paging_pair.mjs:143")
JOB = w.Oracle(
    "catalog_paging_pair", "f.jsonl:4", ("W08-060", "W08-121"), (PREVIOUS, CHECK), ("history",), "desktop"
)
REPORT = dict(
    engine="chromium",
    browserVersion="123",
    backend="python",
    checks=[PREVIOUS],
    failed="W08-121",
    kind="assertion",
    line=35,
)
EMPTY = {}, {}, {}


def failure(name=NAME, **extra):
    return (
        dict(
            job=name,
            run=1,
            line=1,
            engine=name.rsplit("-", 1)[1],
            version="123",
            status="failed",
            affected=list(JOB.expected),
            reason="capture",
            failure="assertion",
            stage="W08-121",
        )
        | extra
    )


def match(name=NAME):
    return dict(status="observed", job=name, engine=name.rsplit("-", 1)[1])


class WebTriage(unittest.TestCase):
    def test_controls_require_matching_case_and_profile(self):
        row = dict(entry="delivery_preflight_pair", args=["--case", "controlled", "--narrow"])
        self.assertEqual(w.controls_for(row), ("detached",))
        self.assertFalse(w.controls_for(dict(row, args=["--case", "current"])))
        self.assertEqual(
            w.controls_for(dict(entry="interaction_availability_pair", args=["--case", "hidden"])),
            ("availability-hidden",),
        )
        self.assertFalse(w.controls_for(dict(entry="goal_limits_pair", args=["--case", "permission"])))
        pairs = [
            ["first.jsonl", "17", "history", "chromium", "desktop", "未通过"],
            ["again.jsonl", "3", "history", "chromium", "desktop", "通过"],
            ["other.jsonl", "6", "history", "chromium", "touch", "通过"],
            ["other.jsonl", "7", "history", "webkit", "desktop", "通过"],
        ]
        index = w.defaultdict(lambda: w.defaultdict(set))
        index["W08-060"].update(stop={2}, browser={3, 4, 5})
        with patch.object(w, "browser", return_value=(index, pairs, {})):
            adjacent, same = w.links(JOB, "chromium", w.controls(None, "A", {}, set()))
        self.assertEqual(adjacent, ["history/first.jsonl:17/未通过", "history/again.jsonl:3/通过"])
        self.assertEqual(same, ["W08-060/" + s for s in adjacent])

    def test_public_summary_does_not_imply_a_failure_at_the_last_label(self):
        (m,) = w.diagnose(JOB, failure(), None)
        self.assertEqual((m.line, m.stage, m.candidate, m.category), ("", "", "", "仅归档摘要"))
        row = failure(failure="no-report")
        row.pop("stage")
        self.assertEqual(w.diagnose(JOB, row, [])[0].category, "证据不足")
        row.update(reason="different-oracle", failure="different-oracle")
        self.assertEqual(w.diagnose(JOB, row, [])[0].category, "历史记录差异")

    def test_permission_timeout_keeps_preceding_success_and_the_wait_separate(self):
        old = ck("FE8.limits.enabled", "goal_limits_pair.mjs:45")
        checks = (old, ck("W19-274.permission", "goal_limits_pair.mjs:117"))
        job = w.Oracle("goal_limits_pair", "f:9", ("W19-274",), checks, (), "touch")
        report = dict(failed=old["id"], line=116, kind="timeout", checks=[old])
        m = w.marker(job, 1, report)
        self.assertEqual((m.previous, m.stage), (old["id"], old["id"]))
        self.assertEqual(
            (m.previous_at, m.candidate), ("goal_limits_pair.mjs:45", "goal_limits_pair.mjs:116")
        )
        self.assertEqual(m.category, "撤权范围差异")
        self.assertEqual(w.marker(job, 1, dict(report, checks=[])).category, "等待超时")
        self.assertEqual(w.marker(job, 1, dict(report, line=45)).category, "等待超时")
        self.assertEqual(w.marker(job, 1, dict(report, line=True)).line, "")

    def test_keep_each_bad_report_even_if_the_last_gesture_has_no_failure(self):
        later = dict(REPORT, kind="timeout", failed=PREVIOUS["id"], line=77)
        row = failure(failure="timeout")
        raw = [{}, REPORT, later, {}]
        marks = w.diagnose(JOB, row, raw)
        self.assertEqual([m.row for m in marks], ["2", "3"])
        self.assertEqual([m.failure for m in marks], ["assertion", "timeout"])
        self.assertEqual([m.category for m in marks], ["分页提示差异", "等待超时"])
        with self.assertRaisesRegex(ValueError, "First public"):
            w.diagnose(JOB, dict(row, stage=PREVIOUS["id"]), raw)
        with self.assertRaisesRegex(ValueError, "Last marker"):
            w.diagnose(JOB, failure(), raw)

    def test_private_text_never_becomes_a_label_file_or_category(self):
        report = dict(
            REPORT,
            failed="FE1.private",
            checks=[dict(PREVIOUS, check="private.mjs:1")],
            boundary=dict(errors=1, categories=["resize", "private"]),
            note="private",
        )
        m = w.marker(JOB, 1, report)
        self.assertNotIn("private", repr(m))
        self.assertEqual((m.stage, m.previous_at, m.candidate), ("", "", ""))
        self.assertEqual(m.boundary, ("resize", "页面错误"))
        self.assertEqual(m.category, "页面或请求异常")
        self.assertEqual(w.marker(JOB, 1, dict(REPORT, checks=[ck("private", "private")])).previous, "")

    def test_login_does_not_turn_shared_wait_or_invalid_marker_into_a_login_error(self):
        job = w.Oracle("interaction_availability_pair", "f:10", ("W18-812",), (), (), "touch")
        raw = [dict(failed=None, boundary=True), dict(failed="login", kind="exception", line=28)]
        marks = w.diagnose(job, failure(stage="login", failure="exception"), raw)
        self.assertEqual(marks[0].stage, "")
        self.assertEqual(marks[1].stage, "login")
        self.assertEqual(marks[1].candidate, "interaction_pair.mjs:28")
        self.assertEqual(marks[1].category, "执行异常")

    def test_recovery_is_retained_and_missing_peers_are_not_counted_as_success(self):
        hist = {"A": {}, "B": {NAME: [(1, failure()), (4, failure(run=2)), (7, match())]}}
        marks = w.observations_for(hist["B"], {NAME: JOB}, {1: [REPORT], 4: [REPORT]})
        rows, detail, priorities, counts = w.rows_for("B", {NAME: JOB}, hist, marks, EMPTY)
        self.assertEqual(len(rows), 1)
        self.assertEqual([r[2] for r in detail], ["1", "4"])
        self.assertEqual((counts["initial"], counts["unresolved"], counts["failedAttempts"]), (1, 0, 2))
        self.assertEqual(rows[0][6], ["复跑吻合"])
        self.assertFalse(priorities)
        hist["B"][NAME].pop()
        self.assertEqual(w.compare("B", NAME, hist), "对照不全")
        hist["A"][NAME] = [(9, failure())]
        self.assertEqual(w.compare("B", NAME, hist), "两组仍失败")
        hist["A"][NAME].append((12, match()))
        self.assertEqual(w.compare("B", NAME, hist), "对组复跑吻合")
        self.assertFalse(w.priority(NAME, hist, marks)[0])

    def test_b_only_rechecks_agreement_within_the_same_variant(self):
        hist = {
            g: {n: [(i, match(n) if g == "A" else failure(n))] for i, n in enumerate((NAME, FF), 1)}
            for g in "AB"
        }
        unknown = w.marker(JOB, 1, dict(REPORT, line=81))
        marks = {1: [unknown], 2: [unknown]}
        self.assertEqual(w.priority(NAME, hist, marks), ("1 多内核或复跑重现", ["firefox"], 1))
        marks[2] = [w.marker(JOB, 1, REPORT)]
        self.assertEqual(w.priority(NAME, hist, marks), ("2 单次待核", [], 1))
        self.assertEqual(w.priority(FF, hist, marks)[0], "4 核对要求差异")
        hist["B"][NAME].append((3, failure(run=2)))
        marks[3] = [unknown]
        self.assertEqual(w.priority(NAME, hist, marks), ("1 多内核或复跑重现", [], 2))
        marks[3] = w.diagnose(JOB, failure(), None)
        self.assertEqual(w.priority(NAME, hist, marks)[0], "3 补证或核对记录")
        rows, detail, priority, counts = w.rows_for("B", {NAME: JOB, FF: JOB}, hist, marks, EMPTY)
        self.assertEqual((len(rows), len(detail), len(priority), counts["unresolved"]), (2, 3, 2, 2))
        for header, data in zip(w.TABLES.values(), (rows, detail, priority), strict=True):
            self.assertTrue(all(len(header.split()) == len(row) for row in data))

    def test_private_run_binding_and_modified_inputs(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            snap = json.dumps(
                dict(source=dict(group="B", checkout=w.FRONT), jobs=[NAME]),
                separators=(",", ":"),
                sort_keys=True,
            ).encode()
            report = json.dumps(REPORT).encode() + b"\n"
            log = b"private log"
            row = failure(rawSha256=sha256(report).hexdigest(), logSha256=sha256(log).hexdigest())
            result = dict(
                name=NAME,
                status="failed",
                reason="capture",
                rawSha256=row["rawSha256"],
                logSha256=row["logSha256"],
            )
            data = json.dumps(result).encode() + b"\n"
            hashes = dict(snapshotSha256=sha256(snap).hexdigest(), resultsSha256=sha256(data).hexdigest())
            (path / "snapshot.json").write_bytes(snap + b"\n")
            (path / "results.jsonl").write_bytes(data)
            (path / "finished.json").write_text(json.dumps(dict(exit=1, **hashes)))
            (path / (NAME + ".jsonl")).write_bytes(report)
            (path / (NAME + ".log")).write_bytes(log)
            runs = [dict(run=1, received=1, failures=1, **hashes)]
            history = {NAME: [(1, row)]}
            self.assertEqual(w.raw_runs([path], "B", runs, history), {1: [REPORT]})
            with self.assertRaises(ValueError):
                w.raw_runs([path], "A", runs, history)
            with self.assertRaises(ValueError):
                w.raw_runs([path, path], "B", runs, history)
            (path / (NAME + ".log")).write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "Changed failure"):
                w.raw_runs([path], "B", runs, history)
            (path / "results.jsonl").write_bytes(data + b"\n")
            with self.assertRaisesRegex(ValueError, "resultsSha256"):
                w.raw_runs([path], "B", runs, history)

    def test_partial_archive_cannot_be_published(self):
        args = SimpleNamespace(evidence=Path.cwd(), out=w.ROOT / "sample-web-refused", partial=True)
        with self.assertRaisesRegex(ValueError, "pilot"):
            w.run(args)

    def test_partial_pair_exports_reconcile_and_leave_unknown_text_private(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            path = Path(tmp).resolve()
            args = SimpleNamespace(
                pins=w.ROOT / "integration/batches/001.json",
                evidence=path,
                a=path / "archive-A",
                b=path / "archive-B",
                out=path / "reports",
                raw_a=[],
                raw_b=[],
                partial=True,
            )
            pins = w.read_pins(args.pins)
            matrix = dict(
                batch="test",
                branches={k: dict(commit=v) for k, v in pins.items()},
                sources={key: dict(tree=key) for key in ("backend", "frontend", "rust-frontend")},
                groups={g: dict(run=g, frontendSha256=g) for g in "AB"},
            )
            (path / "matrix.json").write_text(json.dumps(matrix))
            for g, path_out in (("A", args.a), ("B", args.b)):
                failed = g == "B"
                row = (
                    failure(stage="FE7.private")
                    if failed
                    else dict(match(), labels={}, version="123", run=1, line=1)
                )
                row.update(logSha256="a" * 64, rawSha256="b" * 64)
                summary = dict(requireAll=False, exit=int(failed))
                binding = dict(
                    batch="test",
                    commit=pins[w.FE],
                    main=pins["main"],
                    group=g,
                    run=g,
                    sha256=g,
                    python="backend",
                    web="rust-frontend" if failed else "frontend",
                )
                runs = [
                    dict(
                        run=1,
                        received=1,
                        failures=int(failed),
                        resultsSha256="c" * 64,
                        snapshotSha256="d" * 64,
                    )
                ]
                publish(
                    path_out, g, binding, summary, runs, [row], {NAME: [row]}, [NAME] if failed else [], True
                )
            with (
                patch.object(w, "source", return_value={NAME: JOB}),
                patch.object(w, "definitions", return_value=([], [{"W": key} for key in JOB.expected], [])),
                patch.object(w, "controls", return_value=EMPTY),
            ):
                w.run(args)
            meta = json.loads((args.out / "summary.json").read_text())
            self.assertEqual(meta["archives"]["B"]["maskedStages"], 1)
            self.assertEqual(meta["groups"]["B"]["comparison"], {"仅B失败": 1})
            for name, checksum in meta["files"].items():
                file = args.out / name
                self.assertEqual(w.digest(file), checksum)
                self.assertNotIn("FE7.private", file.read_text())
                self.assertEqual(len(file.read_text().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
