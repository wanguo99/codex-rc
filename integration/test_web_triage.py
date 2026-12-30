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


def binding_for(number, group):
    pins = w.read_pins(w.ROOT / f"integration/batches/{number}.json")
    _, matrix = w.reviewed(pins)
    return dict(
        batch=matrix["batch"],
        commit=pins[w.FE],
        main=pins["main"],
        group=group,
        run=matrix["groups"][group]["run"],
        sha256=matrix["groups"][group]["frontendSha256"],
        python=matrix["sources"]["backend"]["tree"],
        web=matrix["sources"]["rust-frontend" if group == "B" else "frontend"]["tree"],
    )


class WebTriage(unittest.TestCase):
    def test_draft_error_projection_uses_bound_context_and_fixed_fields(self):
        def point(label, loc):
            return ck(label, f"draft_notice_pair.mjs:{loc}") | dict(
                viewport=dict(width=390, height=844), input="touch"
            )

        probes = [point("W15-104.retry", 177), point("FE6.draft.retry", 192)]
        probes[1]["scope"] = (
            "两次手动恢复均实读同账号新代次，首次受控 422 未填入，按钮解锁，重试后文字及空格一致。"
            "首个错误在列表 true，可见 false，可访问警报 0，切换隔离 未切换，重试后清除 false"
        )
        reports = {4: [dict(kind="assertion", failed="W15-106", checks=probes, engine="webkit")]}
        job = "draft_notice_pair-case-retry-narrow-python-webkit"
        history = {job: [(4, dict(run=2, stage="W15-106"))]}
        self.assertEqual(
            w.notice_rows(history, reports),
            [["4", "2", "retry", "webkit", "390", "true", "false", "0", "未切换", "false"]],
        )
        self.assertEqual(w.notice_rows(history, {}), [])
        for altered in (
            job.replace("retry", "switch"),
            job.replace("-narrow", ""),
            job.replace("webkit", "firefox"),
        ):
            with self.assertRaises(ValueError):
                w.notice_rows({altered: history[job]}, reports)
        probes[1]["scope"] += " raw message"
        with self.assertRaises(ValueError):
            w.notice_rows(history, reports)

    def test_007_moved_assertions_and_checked_position_never_use_another_script(self):
        entry = "interaction_availability_pair"
        old = ck("W18-812", entry + ".mjs:127")
        current = ck("W18-812", entry + ".mjs:170")
        for version, correct, stale, line, other in (
            ("001", old, current, 84, 112),
            ("007", current, old, 112, 84),
        ):
            job = w.Oracle(entry, "f:11", ("W18-812",), (old,), ("availability-hidden",), "desktop", version)
            report = dict(failed="W18-812", kind="assertion", line=line, checks=[correct])
            m = w.marker(job, 1, report)
            self.assertEqual(m.candidate, f"{entry}.mjs:{line}")
            self.assertEqual(m.previous_at, correct["check"].removeprefix(w.PREFIX))
            self.assertEqual(w.old_locations(job, old["id"]), [entry + ".mjs:127"])
            stale_marker = w.marker(job, 1, dict(report, checks=[stale], line=other))
            self.assertEqual((stale_marker.previous_at, stale_marker.candidate), ("", ""))

    def test_007_read_locations_require_matching_variant(self):
        entry = "interaction_availability_pair"
        for kind, line, variants in (
            ("assertion", 112, {"hidden"}),
            ("timeout", 125, {"expired"}),
            ("assertion", 128, {"forbidden", "missing"}),
        ):
            for variant in ("expired", "forbidden", "missing", "partial", "hidden"):
                case = w.controls_for(dict(entry=entry, args=["--case", variant]), "007")
                task = w.Oracle(entry, "ref", (), (), case, "desktop", "007")
                marker = w.marker(task, 1, dict(kind=kind, failed="login", line=line))
                self.assertEqual(bool(marker.candidate), variant in variants)

    def test_same_input_and_failure_priority_in_both_batches(self):
        baseline = None
        for number in ("001", "007"):
            jobs = w.source(w.read_pins(w.ROOT / f"integration/batches/{number}.json"))
            self.assertEqual(len(jobs), 2556)
            self.assertEqual(sum(bool(t.controls) for t in jobs.values()), 504 if number == "001" else 528)
            expected = {name: (t.ref, t.expected, t.checks, t.view) for name, t in jobs.items()}
            if baseline is None:
                baseline = expected
            self.assertEqual(expected, baseline)
            names = (NAME, FF)
            hist = {
                g: {n: [(i, match(n) if g == "A" else failure(n))] for i, n in enumerate(names, 1)}
                for g in "AB"
            }
            for line, rank in ((35, "4 核对要求差异"), (81, "1 多内核或复跑重现")):
                marks = {i: [w.marker(jobs[n], 1, dict(REPORT, line=line))] for i, n in enumerate(names, 1)}
                self.assertEqual(w.priority(NAME, hist, marks)[0], rank)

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
        for number in ("001", "007"):
            with self.subTest(number=number):
                self.check_private_run(number)

    def check_private_run(self, number):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            binding = binding_for(number, "B")
            source = dict(
                group="B",
                checkout=binding["commit"],
                backend=binding["main"],
                frontend=binding["commit"],
                source="rust-frontend",
                tree=binding["web"],
                backendTree=binding["python"],
            )
            snap = json.dumps(
                dict(
                    source=source, jobs=[NAME], schema="fe13-replay-1", archives=w.FE10, runner=w.REPLAY_007
                ),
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
            binding["runs"] = [dict(run=1, received=1, failures=1, **hashes)]
            history = {NAME: [(1, row)]}
            self.assertEqual(w.raw_runs([path], "B", binding, history), {1: [REPORT]})
            other = binding_for("001" if number == "007" else "007", "B")
            with self.assertRaisesRegex(ValueError, "checkout"):
                w.raw_runs([path], "B", dict(other, runs=binding["runs"]), history)
            with self.assertRaisesRegex(ValueError, "tree"):
                w.raw_runs([path], "B", dict(binding, web="other"), history)
            with self.assertRaises(ValueError):
                w.raw_runs([path], "A", binding, history)
            with self.assertRaises(ValueError):
                w.raw_runs([path, path], "B", binding, history)
            (path / (NAME + ".log")).write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "Changed failure"):
                w.raw_runs([path], "B", binding, history)
            (path / "results.jsonl").write_bytes(data + b"\n")
            with self.assertRaisesRegex(ValueError, "resultsSha256"):
                w.raw_runs([path], "B", binding, history)

    def test_partial_archive_cannot_be_published(self):
        args = SimpleNamespace(evidence=Path.cwd(), out=w.ROOT / "sample-web-refused", partial=True)
        with self.assertRaisesRegex(ValueError, "pilot"):
            w.run(args)

    def test_baseline_disallows_pilot_and_b_inputs(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp).resolve() / "results"
            inputs = dict(
                baseline_only=True,
                partial=False,
                raw_a=[],
                raw_b=[],
                a=None,
                b=None,
                evidence=out.parent,
                out=out,
            )
            for extra in (dict(partial=True), dict(partial_controls=True), dict(b=out), dict(raw_b=[out])):
                with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "A baseline"):
                    w.run(SimpleNamespace(**(inputs | extra)))
            self.assertFalse(out.exists())

    def test_full_a_only_does_not_guess_peer_or_publish_b_priorities(self):
        for number in ("001", "007"):
            with self.subTest(number=number), TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
                path = Path(tmp).resolve()
                args = SimpleNamespace(
                    pins=w.ROOT / f"integration/batches/{number}.json",
                    evidence=w.ROOT / "docs/acceptance" / number,
                    a=path / "archive-A",
                    b=None,
                    raw_a=[],
                    raw_b=[],
                    out=path / "report",
                    baseline_only=True,
                    partial=False,
                )
                jobs = w.source(w.read_pins(args.pins))
                rows = []
                for line, (name, job) in enumerate(jobs.items(), 1):
                    row = (
                        failure(affected=list(job.expected)) if name == NAME else dict(match(name), labels={})
                    )
                    row.update(run=1, line=line, version="123", logSha256="a" * 64, rawSha256="b" * 64)
                    rows.append(row)
                runs = [
                    dict(run=1, received=2556, failures=1, resultsSha256="c" * 64, snapshotSha256="d" * 64)
                ]
                publish(
                    args.a,
                    "A",
                    binding_for(number, "A"),
                    dict(requireAll=True, exit=1),
                    runs,
                    rows,
                    {r["job"]: [r] for r in rows},
                    [NAME],
                    False,
                )
                with (
                    patch.object(w, "source", return_value=jobs),
                    patch.object(w, "controls", return_value=EMPTY),
                ):
                    w.run(args)
                meta = json.loads((args.out / "summary.json").read_bytes())
                self.assertTrue(meta["baselineOnly"])
                self.assertFalse(meta["partial"])
                self.assertEqual(set(meta["groups"]), {"A"})
                self.assertEqual(meta["groups"]["A"]["comparison"], {"对照不全": 1})
                self.assertEqual(set(meta["files"]), {"failures.tsv", "details.tsv"})
                self.assertFalse((args.out / "priority-B.tsv").exists())

    def test_partial_pair_exports_reconcile_and_leave_unknown_text_private(self):
        for number in ("001", "007"):
            with self.subTest(number=number):
                self.check_partial_pair(number)

    def check_partial_pair(self, number):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            path = Path(tmp).resolve()
            args = SimpleNamespace(
                pins=w.ROOT / f"integration/batches/{number}.json",
                evidence=w.ROOT / "docs/acceptance" / number,
                a=path / "archive-A",
                b=path / "archive-B",
                out=path / "reports",
                raw_a=[],
                raw_b=[],
                partial=True,
                partial_controls=number == "007",
            )
            pins = w.read_pins(args.pins)
            matrix = w.checked(args.evidence / "matrix.json")
            jobs = w.source(pins)
            for g, path_out in (("A", args.a), ("B", args.b)):
                failed = g == "B"
                row = (
                    failure(stage="FE7.private", affected=list(jobs[NAME].expected))
                    if failed
                    else dict(match(), labels={}, version="123", run=1, line=1)
                )
                row.update(logSha256="a" * 64, rawSha256="b" * 64)
                summary = dict(requireAll=False, exit=int(failed))
                binding = binding_for(number, g)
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
                patch.object(w, "source", return_value=jobs),
                patch.object(w, "controls", return_value=EMPTY),
            ):
                w.run(args)
            meta = json.loads((args.out / "summary.json").read_text())
            self.assertEqual(meta["batch"], matrix["batch"])
            self.assertEqual("partialControls" in meta, number == "007")
            self.assertEqual(meta["groups"]["B"]["priority"], {"3 补证或核对记录": 1})
            self.assertEqual(meta["archives"]["B"]["maskedStages"], 1)
            self.assertEqual(meta["groups"]["B"]["comparison"], {"仅B失败": 1})
            for name, checksum in meta["files"].items():
                file = args.out / name
                self.assertEqual(w.digest(file), checksum)
                self.assertNotIn("FE7.private", file.read_text())
                self.assertEqual(len(file.read_text().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
