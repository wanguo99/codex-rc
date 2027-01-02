"""Keep the 024 review additive. A scoped rerun alone never closes an issue."""

import re
import unittest

from batch import BE, FE, ROOT, read_pins
from receipts_024 import CASES, conforms
from recheck_ledger import CLOSED, DOCS, ISSUES, table
from scripts.build.common import read


class Handoff024(unittest.TestCase):
    def test_receipt_provenance(self):
        runs = set()
        binaries = set()
        pages = {}
        for version, groups in (("024", "AB"), ("025", "CD")):
            pins = read_pins(ROOT / "integration/batches" / (version + ".json"))
            root = DOCS / "acceptance" / version
            matrix = read(root / "matrix.json")
            receipts = read(root / "receipts.json")
            self.assertEqual(receipts["pins"], pins)
            self.assertEqual(receipts["batch"], matrix["batch"])
            self.assertEqual(set(matrix["groups"]), set(groups))
            self.assertEqual(
                [(r["group"], r["case"]) for r in receipts["rows"]],
                [(g, key) for g in groups for key in CASES],
            )
            for group in groups:
                ref = matrix["groups"][group]
                runs.add(ref["run"])
                binaries.add(ref["binarySha256"])
                pages[group] = ref["frontendSha256"]
                if group != "D":
                    preflight = read(root / "preflight" / (group + ".json"))
                    self.assertEqual(preflight["commit"], pins[{"A": "main", "B": FE, "C": BE}[group]])
                    self.assertEqual(preflight["profile"], ref["profile"])
                    self.assertEqual(preflight["task"], "check-package")
                    self.assertEqual(preflight["status"], "verified")
                    self.assertIs(preflight["dirty"], False)
            for row in receipts["rows"]:
                ref = matrix["groups"][row["group"]]
                self.assertEqual(row["run"], ref["run"])
                self.assertEqual(row["binary"], ref["binarySha256"])
                self.assertEqual(row["web"], ref["frontendSha256"])
                self.assertEqual(row["exit"], 0)
                initial_error = version == "024" and row["case"] == "batch_restart_023_probe"
                self.assertEqual(row["state"], "tool-error" if initial_error else "passed")
                self.assertTrue(conforms(row["case"], row["group"], row["verified"]))
        self.assertEqual((len(runs), len(binaries)), (4, 4))
        self.assertEqual(pages["A"], pages["C"])
        self.assertEqual(pages["B"], pages["D"])
        self.assertNotEqual(pages["A"], pages["B"])

    def test_issues(self):
        old = table(ISSUES / "recheck.tsv")
        new = table(ISSUES / "018-new.tsv")
        current = table(ISSUES / "024-review.tsv")
        self.assertEqual((len(old), len(new), len(current)), (67, 37, 104))
        root = DOCS / "acceptance/024"
        for i, (row, base) in enumerate(zip(current, old + new, strict=True), 1):
            with self.subTest(issue=i):
                self.assertTrue(all(s.strip() for s in row))
                self.assertEqual(row[0], f"INT-{i:03}")
                self.assertEqual(row[0], base[0])
                self.assertEqual(row[1:3], base[1:3] if i <= 67 else [base[-1], base[3]])
                self.assertEqual(row[3], f"recheck.tsv#{i + 1}" if i <= 67 else f"018-new.tsv#{i - 66}")
                self.assertEqual(row[4], base[-2])
                if i in CLOSED:
                    self.assertEqual(row[7], "保留历史关闭")
                else:
                    self.assertIn(row[7], ("观察", "保留开放", "专项通过待完整回归"))
                if row[7] == "专项通过待完整回归":
                    self.assertNotEqual(row[6], "—")
                for name in row[6].split("|"):
                    if name != "—":
                        path = root / name
                        self.assertTrue(path.resolve().is_relative_to(root) and path.is_file(), name)

    def test_tasks(self):
        handoff = (ISSUES / "023-handoff.md").read_text()
        tasks = handoff.split("## 交接时保留")[1].split("## 工具")[0]
        ids = re.findall(r"IT\d+(?:\.\d+\.[RL])?(?!\d)", tasks)
        progress = DOCS / "progress"
        rows = table(progress / "integration-024.tsv")
        self.assertEqual(len(set(ids)), 39)
        self.assertEqual([r[0] for r in rows], ids)
        names = {r[1]: r[2] for r in table(progress / "integration-tasks.tsv")}
        names.update({r[0]: r[1] for r in table(progress / "integration-018-followup.tsv")})
        for code, name, status, note, history in rows:
            self.assertEqual(name, names[code])
            self.assertTrue(note.strip())
            path = (progress / history.partition("#")[0]).resolve()
            self.assertTrue(path.is_relative_to(DOCS) and path.is_file(), history)
            self.assertEqual(
                status,
                "completed" if code in ("IT501.104.R", "IT441.01.R", "IT487.03.R") else "pending",
            )
