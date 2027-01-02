"""Historical input, current inventory, append-only evidence and assertion movement controls."""

from hashlib import sha256
import json
from pathlib import Path
import tempfile
from unittest import TestCase, main
from unittest.mock import patch

from fe11_current import batch_changes, compare, link_features, summary, verify_update
from fe11_delta import locate, signatures
from fe11_locations import interaction_locations
from fe11_snapshot import (
    CURRENT,
    FIRST,
    FIRST_TABLES,
    PRODUCT,
    encoded,
    first_inverse,
    first_tables,
    live_tables,
    previous_inputs,
    progress_views,
)
from matrix import BOOK, PROGRESS, index, matrix


class MatrixHistory(TestCase):
    def test_lazy_task_view_preserves_agent_history_and_checks_its_live_successor(self):
        previous = "frontend/src/features/tasks/useAgentView.ts"
        current = "frontend/src/features/tasks/useTaskView.ts"
        unrelated = "frontend/src/features/other/useTaskView.ts"
        for number in range(466, 470):
            key = f"W19-{number}"
            with self.subTest(key=key):
                self.assertEqual(interaction_locations(key, [], [previous], {previous}), [previous])
                self.assertEqual(interaction_locations(key, [], [previous], {current}), [current])
                with self.assertRaisesRegex(ValueError, f"Unresolved location {key}"):
                    interaction_locations(key, [], [previous], {unrelated})

    def test_frozen_jsonl_output_byte_for_byte(self):
        # SHA-256 of matrix.py --jsonl on 68b918a5, before any FE11 changes.
        original = "83c6b6f00db62c3a27a66f4dfde7117f82c5dd0f600fbfa18c152cfbd88606d9"
        self.assertEqual(sha256(b"".join(map(encoded, matrix()))).hexdigest(), original)

    def test_first_sync_numbers_and_boundaries(self):
        # Byte-for-byte output of 0d716125 fe11_current.py --delta --jsonl.
        rows = compare(inventory=FIRST)
        delta = "".join(
            json.dumps(row, ensure_ascii=False) + "\n" for row in rows.values() if row["products"]
        )
        self.assertEqual(
            sha256(delta.encode()).hexdigest(),
            "b7058ace46c5777fc3d948c4eb68b76ba624e41e1bcf4ca8a5aa57b235d9cb7e",
        )
        counts = summary(rows, inventory=FIRST)
        self.assertEqual(counts["inventory"], FIRST)
        self.assertEqual(counts["unreviewed"], 7152)
        self.assertEqual((counts["features"], counts["active"], counts["retired"]), (1442, 7152, 6))
        self.assertEqual(counts["changed"], {"F": 14, "W": 50})
        self.assertEqual(rows["W19-521"]["successors"], ["W19-517", "W19-785"])
        self.assertEqual(rows["F18-016"]["interactions"], [])
        self.assertIn("重新生成计划", rows["W19-517"]["changes"]["result"]["after"])
        self.assertNotIn("重新生成计划", rows["W19-517"]["changes"]["result"]["before"])
        self.assertNotIn("changes", rows["W09-096"])

    def test_current_numbers_and_boundaries(self):
        rows = compare()
        counts = summary(rows)
        self.assertEqual((counts["features"], counts["active"], counts["retired"]), (1442, 7152, 6))
        self.assertEqual(counts["changed"], {"F": 20, "W": 62})
        self.assertEqual(rows["W19-521"]["successors"], ["W19-517", "W19-785"])
        self.assertIn("重新生成计划", rows["W19-517"]["changes"]["result"]["after"])
        self.assertEqual(counts["unreviewed"] + sum(counts["recordedFE11"].values()), 7152)
        for item in rows.values():
            if item.get("current"):
                self.assertEqual(item["current"]["inventoryCommit"], CURRENT)

    def test_only_seventh_batch(self):
        rows = compare(since=FIRST)
        self.assertEqual(summary(rows)["changed"], {"F": 6, "W": 12})
        self.assertEqual(rows["W09-096"]["products"], [PRODUCT])
        self.assertIn("五秒", rows["W09-096"]["changes"]["result"]["before"])
        self.assertIn("15 秒", rows["W09-096"]["changes"]["result"]["after"])
        self.assertIn("安全区", rows["W18-605"]["changes"]["result"]["after"])
        self.assertIn("补读", rows["F21-021"]["changes"]["failure"]["after"])
        self.assertNotIn("changes", rows["W19-517"])
        self.assertEqual(rows["W19-517"]["products"], [])
        # The old ledger and active successor IDs are insufficient if the
        # acceptance table points to a different subset.
        inputs = live_tables(BOOK)
        name = "acceptance/interaction.jsonl"
        wrong = inputs[name].replace(b'["W19-517","W19-785"]', b'["W19-517"]')
        with self.assertRaisesRegex(ValueError, "Invalid successors W19-521"):
            link_features(rows, index(progress_views(PROGRESS)[0]), inputs | {name: wrong})

    def test_inverse_and_logs_reject_drift(self):
        inputs = live_tables(BOOK)
        reverse = list(first_inverse(inputs))
        wrong = reverse[-1] | {"previous": {"result": "invalid"}}
        with self.assertRaisesRegex(ValueError, "da458a80 table content differs"):
            previous_inputs(inputs, [*reverse[:-1], wrong], FIRST_TABLES, "da458a80")
        name = "changes/definitions.jsonl"
        definitions = inputs[name].splitlines(keepends=True)
        for i in (0, -1):
            bad = definitions.copy()
            bad[i] = bad[i - 1]
            with self.subTest(i=i), self.assertRaises(ValueError):
                batch_changes(
                    first_tables(BOOK), inputs | {name: b"".join(bad)}, PRODUCT, 1, 18, {"F": 6, "W": 12}
                )


class AppendTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ledger = self.root / "docs/progress/frontend.jsonl"
        self.ledger.parent.mkdir(parents=True)
        (self.root / "frontend").mkdir()
        (self.root / "frontend/Example.vue").write_text("example\n")
        self.ledger.with_name("frontend-fe11.md").write_text("report")
        self.key = "W19-517"
        self.old = {"id": self.key, "life": "生效", "updates": [{"evidence": {"stage": "FE8.7"}}]}
        self.update = {
            "commit": "a" * 40,
            "inventoryCommit": CURRENT,
            "date": "2026-12-28",
            "status": "仅静态核对",
            "difference": "example",
            "remaining": "example",
            "locations": ["frontend/Example.vue"],
            "evidence": {
                "stage": "FE11.4",
                "features": ["F18-109"],
                "owner": "FE8.2",
                "input": "example",
                "environment": ["synthetic"],
                "python": "untested",
                "rust": "untested",
                "device": "none",
                "realDevice": "untested",
                "references": ["frontend-fe11.md"],
            },
        }

    def split(self, *updates):
        row = self.old | {"updates": list(updates)}
        self.ledger.write_bytes(encoded(row))
        with patch("fe11_snapshot.LEDGER", sha256(encoded(self.old)).hexdigest()):
            return progress_views(self.ledger)

    def verify(self):
        verify_update(self.key, self.update, "FE8.2", ["F18-109"], self.root)

    def test_append_only(self):
        first = self.old["updates"][0]
        history, extra = self.split(first, self.update)
        self.assertEqual(history, [self.old])
        self.assertEqual(extra, {self.key: [self.update]})
        self.verify()
        for bad in [
            (first | {"status": "已验证通过"}, self.update),
            (self.update, first),
            (first, self.update, self.update),
            (first, self.update | {"inventoryCommit": "b" * 40}),
            (first, self.update | {"inventoryCommit": FIRST}),
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.split(*bad)

    def test_wrong_features_or_source(self):
        with patch.dict(self.update["evidence"], features=["F18-080"]), self.assertRaises(ValueError):
            self.verify()
        for source in ("frontend/../frontend/Example.vue", "frontend/missing.vue", "frontend/Example.vue:2"):
            with patch.dict(self.update, locations=[source]), self.assertRaises(ValueError):
                self.verify()

    def test_runtime_evidence_must_match(self):
        self.update["status"] = "已验证通过"
        with self.assertRaisesRegex(ValueError, "Missing runtime evidence"):
            self.verify()
        proof = self.ledger.with_name("frontend-fe11-results.jsonl")
        good = {
            "id": self.key,
            "commit": self.update["commit"],
            "status": self.update["status"],
            "checks": ["example"],
        }
        rows = [
            good,
            good | {"id": "W19-516"},
            good | {"commit": "1" * 40},
            good | {"status": "部分验证"},
            good | {"checks": []},
        ]
        proof.write_bytes(b"".join(map(encoded, rows)))
        self.update["evidence"]["references"] = [proof.name + ":1"]
        self.verify()
        for n in range(2, len(rows) + 2):
            self.update["evidence"]["references"] = [proof.name + ":" + str(n)]
            with self.subTest(n=n), self.assertRaises(ValueError):
                self.verify()


class AssertionSites(TestCase):
    def test_move_requires_same_case_and_full_statement(self):
        lines = ["test('same', () => {", "  assert.equal(", "    actual,", "    1,", "  )", "})"]
        sites = {"2": signatures(lines)[2]}
        self.assertEqual(locate(sites, ["// shift", *lines], "a"), {"a:2": "a:3"})
        for changed in [
            ["test('other', () => {", *lines[1:]],
            [*lines[:3], "    2,", *lines[4:]],
            [*lines, *lines],
            ["waitFor()"],
        ]:
            with self.assertRaises(ValueError):
                locate(sites, changed, "a")


if __name__ == "__main__":
    main()
