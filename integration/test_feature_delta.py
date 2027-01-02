"""Check static attribution and denominators without starting any candidate program."""

from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from batch import BE, FE, ROOT, read_pins
import feature_delta as delta
import feature_delta_sources as sources


def pins(number):
    return read_pins(ROOT / f"integration/batches/{number}.json")


def table(path, name):
    with (path / (name + ".tsv")).open(encoding="utf-8") as source:
        return list(csv.DictReader(source, delimiter="\t"))


class SourceTests(unittest.TestCase):
    def test_contextless_additions_and_removals_do_not_claim_adjacent_lines(self):
        pairs = sources.spans("@@ -21,0 +22,7 @@\n@@ -35 +41,0 @@\n@@ -60,3 +67,2 @@")
        old, new = zip(*pairs, strict=True)
        self.assertFalse(sources.touches(old, 21, 21))
        self.assertTrue(sources.touches(new, 22, 28))
        self.assertTrue(sources.touches(old, 35, 35))
        self.assertFalse(sources.touches(new, 41, 41))
        self.assertEqual(sources.ranges(old), "35,60-62")
        self.assertEqual(sources.ranges(new), "22-28,67-68")

    def test_candidate_mapping_is_not_executable(self):
        source = 'FILE = "source.ts"\nREPLACEMENTS = {f"{FILE}:1":(FILE, "header")}'
        self.assertEqual(sources.rules(source), {"source.ts:1": ("source.ts", "header")})
        for bad in (
            "REPLACEMENTS = action()",
            'REPLACEMENTS = {"a":(action(), "x")}',
            "REPLACEMENTS = {**other}",
        ):
            with self.assertRaises(ValueError):
                sources.rules(bad)

    def test_ambiguous_replacement_fails_closed(self):
        rule = {"source.ts:7": ("dest.ts", "function header()")}
        with patch.object(sources, "coordinates", return_value={}):
            with patch.object(sources, "content", return_value="function header()\nfunction header()"):
                with self.assertRaises(ValueError):
                    sources.locate("source.ts:7", "new", rule)
            self.assertIsNone(sources.locate("source.ts:7", "new", {}))

    def test_parse_only_leading_ids_in_literal_test_titles(self):
        source = "\n".join(
            (
                "test('W23-027/029/030 open', handler)",
                "  test('W23-014,016 reset', handler)",
                "  // test('W23-005 missing', handler)",
                "  assert.equal(code, 'W23-013')",
            )
        )
        self.assertEqual(
            [key for key, *_ in sources.tagged_titles(source)],
            ["W23-027", "W23-029", "W23-030", "W23-014", "W23-016"],
        )

    def test_do_not_mix_backend_main_or_changed_contracts(self):
        before, after = pins("007"), pins("008")
        for key in (BE, "main"):
            with patch.object(sources, "validate"), self.assertRaises(ValueError):
                sources.source_check(before, after | {key: "0" * 40})
        with patch.object(sources, "identity", side_effect=lambda commit, _: commit):
            with self.assertRaises(ValueError):
                sources.source_check(before, after)
        with self.assertRaises(ValueError):
            sources.scope("docs/progress/frontend.jsonl")


class InventoryTests(unittest.TestCase):
    def test_007_to_008_crosswalk(self):
        with TemporaryDirectory() as root:
            out = Path(root) / "impact"
            result = delta.report(pins("007"), pins("008"), out)
            self.assertFalse(result["runtime"])
            self.assertEqual(result["affectedBuilds"], ["B", "D"])
            self.assertEqual(result, json.loads((out / "summary.json").read_text()))
            for path, row in result["tables"].items():
                self.assertEqual(sha256((out / path).read_bytes()).hexdigest(), row["sha256"])
            counts = result["counts"]
            self.assertEqual(counts["changes"], {"前端源码": 7, "前端测试": 3, "构建配置": 1, "定位工具": 1})
            self.assertEqual(counts["anchors"], {"变更行": 22, "同文件": 139})
            self.assertEqual(counts["anchorIds"], {"F": 28, "W": 86})
            self.assertEqual(counts["features"], {"保守复验": 91, "精确关联": 9})
            self.assertEqual(counts["interactions"], {"保守复验": 675, "精确关联": 22})
            self.assertEqual(counts["entries"], {"自身变化": 3, "直接引入": 160, "间接引入": 23})
            anchors = table(out, "anchors")
            self.assertEqual(len({r["FE13原始定位"] for r in anchors if r["定位规则变化"] == "新增"}), 4)
            self.assertEqual(sum(r["关系"] == "定位待核" for r in anchors), 0)
            interactions = {r["W"]: r for r in table(out, "interactions")}
            direct = {
                "W23-" + code
                for code in (
                    "005 014 015 016 027 028 029 030 031 032 033 038 116 329 358 364 365 366 369 372 373 374"
                ).split()
            }
            self.assertEqual({k for k, v in interactions.items() if v["范围"] == delta.EXACT}, direct)
            self.assertEqual(interactions["W23-369"]["直连"], "—")
            self.assertEqual(interactions["W23-092"]["范围"], delta.NEAR)
            self.assertEqual(interactions["W18-002"]["范围"], delta.NEAR)
            self.assertEqual(interactions["W24-716"]["范围"], delta.NEAR)
            self.assertEqual(len({r["编号"] for r in table(out, "titles") if r["关系"] == "标题变更"}), 9)
            self.assertEqual({r["编号"] for r in table(out, "ledger")} <= interactions.keys(), True)
            ops = {r["操作"]: r for r in table(out, "operations")}
            self.assertEqual(
                {k for k, r in ops.items() if r["范围"] == "精确W直连"}, {"T00", "T03", "T05", "T07", "T09"}
            )
            self.assertEqual(ops["H045"]["范围"], "精确W前置")
            self.assertEqual(ops["T12"]["范围"], "精确F声明")
            self.assertEqual(ops["H015"]["范围"], "保守关联")
            pages = table(out, "websocket")
            self.assertEqual(len({r["序号"] for r in pages}), 42)
            self.assertEqual(
                Counter(r["关系"] for r in table(out, "tests") if r["精确FW"] != "—")["assertions"], 44
            )
            self.assertTrue(any(r["编号或入口"] == "Y746" for r in table(out, "tests")))
            self.assertTrue(all("通过" not in r["范围"] for r in interactions.values()))

    def test_module_only_rule_does_not_claim_interaction_success(self):
        before, after = pins("007"), pins("008")
        book = delta.Book(after)
        changes = sources.changes(before[FE], after[FE])
        touched = {sources.VITE: changes[sources.VITE]}
        rank, _ = delta.selected(book, touched, [], [], [])
        self.assertEqual(set(rank), set(delta.BUILD))
        self.assertEqual(set(rank.values()), {delta.NEAR})


if __name__ == "__main__":
    unittest.main()
