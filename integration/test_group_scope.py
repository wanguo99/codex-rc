"""Offline tests for physical-line joins, evidence boundaries and four-group accounting."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import group_scope as scope
import group_scope_inputs as src
from batch import FE, ROOT, read_pins


def mock_rows(kind="未测"):
    return {
        s: {
            "行": str(n),
            "观察": kind,
            "有效组": "1" if kind in ("直接", "间接") else "—",
            "仅接口组": "1" if kind == "触发" else "—",
            "失败或跳过组": "1" if kind == "仅失败或跳过" else "—",
        }
        for n, s in enumerate(scope.SCOPES, 2)
    }


def w(**changes):
    return {k: "—" for k in scope.BROWSER + scope.ARCHIVE} | {"浏览器依据": "未测试"} | changes


def feature(total, observed, hit="—"):
    return {"生效交互": str(total), "有观察交互": str(observed), "联调观察": hit, "联调中止标签": "—"}


class GroupScope(unittest.TestCase):
    def test_separate_levels_and_rust_without_python_or_mock(self):
        for source, ui, python, state, level in (
            (w(联调中止标签="2", 归档首轮失败关联="1"), {}, False, "未测试", "仅失败或跳过"),
            (w(归档间接="3"), {}, False, "未测试", "间接或触发"),
            (w(), mock_rows("触发"), False, "未测试", "间接或触发"),
            (w(), mock_rows("间接"), False, "未测试", "间接或触发"),
            (w(), mock_rows("仅失败或跳过"), False, "未测试", "仅失败或跳过"),
            (w(), mock_rows(), False, "未测试", "无证据"),
            (w(), mock_rows(), True, "未测试", "Python参考"),
            (w(), mock_rows("直接"), True, "未测试", "模拟直接"),
            (w(条件或负例="6", 浏览器依据="部分验证"), mock_rows("直接"), True, "部分验证", "条件或负例"),
            (w(归档检查="5", 条件或负例="9", 浏览器依据="部分验证"), {}, False, "部分验证", "归档检查"),
            (w(联调观察="3", 归档检查="5", 浏览器依据="部分验证"), {}, True, "部分验证", "联调观察"),
        ):
            self.assertEqual(scope.w_scope("B", source, ui, python)[:2], (state, level))
        self.assertEqual(scope.w_scope("B", w(), {}, False, True)[1], "仅失败或跳过")
        for group in "CD":
            for ui, python in ((mock_rows("直接"), False), ({}, True)):
                with self.assertRaisesRegex(ValueError, "fallback"):
                    scope.w_scope(group, w(), ui, python)
            with self.assertRaisesRegex(ValueError, "fallback"):
                scope.f_scope(group, feature(0, 0), [], True)
            with self.assertRaisesRegex(ValueError, "evidence level"):
                scope.w_scope(group, w(联调中止标签="2", 浏览器依据="部分验证"), {}, False)

    def test_physical_input_and_repeats(self):
        profile = dict(
            已测组="AB",
            来源="first.jsonl",
            A行="10",
            B行="11",
            A结果="通过",
            B结果="断言",
            场景="history",
            内核="webkit",
            视口="touch",
        )
        again = dict(profile, 已测组="B", 来源="again.jsonl", B行="3", B结果="通过")
        scenario = dict(
            来源="first.jsonl", 行号="10", 场景="history", 内核="webkit", 设备="touch", 结果="通过"
        )
        rows = {"A": [scenario], "B": [dict(scenario, 行号="11", 结果="未通过")]}
        browser, extra = src.profile_lines([profile, again], rows)
        self.assertEqual(browser, {("A", "2"): 2, ("B", "2"): 2})
        self.assertEqual(set(extra), {("B", "again.jsonl", "3")})
        for key, value in (("行号", "11"), ("内核", "chromium"), ("设备", "desktop"), ("结果", "未通过")):
            with self.assertRaises(ValueError):
                src.profile_lines([profile], {"A": [scenario | {key: value}]})
        with self.assertRaisesRegex(ValueError, "Repeated"):
            src.profile_lines([profile, profile], rows)

    def test_archive_keeps_first_failure_and_every_retry(self):
        spec = {"spec": ("entry", ("--narrow",), []), "python": ("job", "one:12")}
        catalog = {("entry", "chromium"): spec}
        base = dict(job="job", engine="chromium", version="1")
        history = {
            "A": {"job": [(1, base | dict(status="failed")), (3, base | dict(status="observed"))]},
            "B": {"job": [(2, base | dict(status="failed"))]},
        }
        rows, ids = src.archive_lines(catalog, history)
        self.assertEqual(rows[0][2:4], ["touch", "AB"])
        self.assertEqual(rows[0][6:8], [["1", "3"], ["失败", "观察"]])
        self.assertEqual(ids, {("A", "1"): 2, ("A", "3"): 2, ("B", "2"): 2})
        history["B"]["job"][0][1]["version"] = "2"
        with self.assertRaisesRegex(ValueError, "versions"):
            src.archive_lines(catalog, history)

    def test_composite_no_inheritance_or_replacement_transfer(self):
        items = {
            "F01-001": dict(line=1, index=2, item=dict(名称="一", 验收入口="交互", 生效W="W01-001")),
            "F01-002": dict(line=2, index=3, item=dict(名称="二", 验收入口="前端", 生效W="—")),
            "W01-001": dict(line=1, index=2, item=dict(名称="甲", 归属F="F01-001", 替换终点="—")),
            "W01-002": dict(line=2, index=3, item=dict(名称="旧", 归属F="F01-001", 替换终点="W01-001")),
        }
        groups = {
            g: {
                "F01-001": feature(1, int(g in "AB")),
                "F01-002": feature(0, 0, "3" if g == "D" else "—"),
                "W01-001": w(联调观察="2", 浏览器依据="部分验证") if g in "AB" else w(联调中止标签="2"),
                "W01-002": w(联调观察="3", 后继="W01-001"),
            }
            for g in "ABCD"
        }
        ui = {g: {"W01-001": mock_rows("直接")} for g in "AB"}
        primary = {(g, "2"): 2 if g != "B" else 4 for g in "ABCD"} | {("D", "3"): 3}
        reference = {"F01-002": {"通过": {5}}, "W01-001": {"通过": {8}}}
        f, active, old, counts, common = scope.rows_for(items, groups, ui, reference, primary, {})
        self.assertEqual((len(f), len(active), len(old)), (2, 1, 1))
        self.assertEqual(old[0][-2:], [["W01-001"], ["2"]])
        self.assertEqual(dict(zip(scope.F_FIELDS.split(), f[0], strict=True))["A直接状态"], "未测试")
        row = dict(zip(scope.W_FIELDS.split(), active[0], strict=True))
        self.assertEqual(row["联调观察"], ["2:A", "4:B"])
        self.assertEqual(row["联调中止标签"], ["2:CD"])
        self.assertEqual(row["D依据"], "仅失败或跳过")
        self.assertEqual(counts["W"]["C"]["分项"]["Python参考"], 0)
        self.assertEqual(counts["F"]["A"]["分项"]["无交互且有Python参考"], 1)
        self.assertEqual(counts["F"]["D"]["状态"]["部分验证"], 1)
        self.assertEqual(common["W"]["联调观察"]["AB"], 0)
        self.assertEqual(common["W"]["联调中止标签"]["CD"], 1)
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            scope.rows_for(items, groups, ui, reference, {}, {})

    def test_both_pinned_selections_keep_environment_variants(self):
        for number in scope.BATCHES:
            pins = read_pins(ROOT / f"integration/batches/{number}.json")
            catalog = src.archive_catalog(pins[FE])
            self.assertEqual(Counter(k[1] for k in catalog), {e: 856 for e in src.ENGINES})
            a = catalog["plan_clarification_pair", "chromium"]["spec"]
            b = catalog["plan_clarification_pair-fe8_start_active-1", "chromium"]["spec"]
            self.assertEqual(a[:2], b[:2])
            self.assertNotEqual(a[2], b[2])

    def test_incomplete_publication_does_not_write_an_output(self):
        with TemporaryDirectory() as tmp, patch.object(src, "COMPARISON", Path(tmp)):
            out = Path(tmp) / "result"
            with self.assertRaisesRegex(ValueError, "complete group indexes"):
                scope.run("007", out)
            self.assertFalse(out.exists())

    def test_ui_bound_to_selected_group_without_transport_promotion(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(src, "active_interactions", return_value=({"W01-001"}, None)),
        ):
            folder = Path(tmp).resolve()
            records = []
            rows = []
            counts = {}
            levels = {}
            for n, engine in enumerate(scope.SCOPES, 1):
                if engine == "node":
                    rows.append(["W01-001", engine, "未测", "", "", "", ""])
                    levels[engine] = {"未测": 1}
                    continue
                records.append(
                    dict(
                        engine=engine,
                        number=n,
                        lane="first",
                        files=215,
                        totals={"tests": 2},
                        state="complete",
                        eligible=True,
                        exceptions=[],
                        observedLines={engine: 1},
                    )
                )
                rows.append(["W01-001", engine, "触发", "", "", "", str(n)])
                levels[engine] = {"触发": 1}
                counts[engine] = dict(first=dict(runs=1, files=215, eligible=1, tests=2))
            log = folder / "attempts.jsonl"
            log.write_text("".join(json.dumps(r) + "\n" for r in records))
            ts = folder / "interactions.tsv"
            scope.table(ts, "W 环境 观察 直接组 有效组 失败或跳过组 仅接口组", rows)
            meta = dict(
                binding={"group": "B"},
                partial=False,
                through="units",
                matrixSha256=src.LEDGER,
                observations=levels,
                counts=counts,
                sha256={p.name: src.digest(p) for p in (log, ts)},
            )
            (folder / "summary.json").write_text(json.dumps(meta))
            valid = src.ui(folder, "007", {}, "B")["W01-001"]
            self.assertEqual(scope.w_scope("B", w(), valid, False)[1], "间接或触发")
            with self.assertRaisesRegex(ValueError, "complete history"):
                src.ui(folder, "007", {}, "A")
            ts.write_bytes(ts.read_bytes().replace(b"1\n", b"2\n"))
            with self.assertRaisesRegex(ValueError, "changed Web"):
                src.ui(folder, "007", {}, "B")
            meta["sha256"][ts.name] = src.digest(ts)
            (folder / "summary.json").write_text(json.dumps(meta))
            with self.assertRaisesRegex(ValueError, "transport-only"):
                src.ui(folder, "007", {}, "B")
