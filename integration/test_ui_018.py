"""Do not turn a partial probe, wrong view, or inconsistent report into a pass."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import ROOT
import plan_018 as plans
import quality_018
import ui_018 as ui
import ui_018_results as results
from verify_matrix import checked


class UiCase(unittest.TestCase):
    def test_tap(self):
        data = b"# tests 2\n# pass 2\n# fail 0\n# skipped 0\n# cancelled 0\n# todo 0\n"
        self.assertTrue(ui.counts(data, 0)["passed"])
        for source, code in [
            (data, 1),
            (data * 2, 0),
            (data[:-9], 0),
            (data.replace(b"pass 2", b"pass 1"), 0),
        ]:
            self.assertFalse(ui.counts(source, code)["passed"])
        for key in (b"skipped", b"fail", b"cancelled", b"todo"):
            source = data.replace(b"pass 2", b"pass 1").replace(key + b" 0", key + b" 1")
            self.assertFalse(ui.counts(source, 0)["passed"])

    def test_plan(self):
        for case, checks in plans.MUST.items():
            tags = checks.split() + ["FE3.account.scope"]
            if case == "restore-plan":
                tags.append("W19-488")
            row = dict(case=case, checks=tags, view="desktop")
            self.assertTrue(plans.assess(row, None))
            if case == "restore-plan":
                self.assertFalse(plans.assess(dict(row, view="touch"), None))
            self.assertFalse(plans.assess(dict(row, checks=tags[1:]), None))
            self.assertFalse(plans.assess(dict(row, checks=tags + ["FE8.Rust.skip"]), None))
        for suffix in ("details", "revoke", "preview"):
            case = "scope-" + suffix
            self.assertFalse(plans.assess(dict(case=case, checks=["FE3.account.scope"]), None))

    def test_unknown_job(self):
        with self.assertRaises(ValueError):
            quality_018.command("unknown", "A")

    def test_public(self):
        data = checked(ROOT / "docs/acceptance/018/ui.json")
        self.assertEqual([a["name"] for a in data["attempts"]], [*results.UI, *results.QUALITY])
        for a in data["attempts"]:
            self.assertEqual(
                [[r[k] for k in ("group", "case", "engine", "view")] for r in a["rows"]],
                results.keys(a["name"]),
            )
        self.assertEqual(
            [sum(not r["passed"] for r in a["rows"]) for a in data["attempts"]], [0, 0, 1, 0, 3, 0, 0]
        )
        matrix = checked(ROOT / "docs/acceptance/018/matrix.json")
        self.assertEqual(data["batch"], matrix["batch"])
        steps = data["attempts"][0]["rows"][0]["steps"]
        with TemporaryDirectory() as tmp:
            log = Path(tmp) / "switch.log"
            for changed in (
                {},
                {"foreign": 1},
                {"group": "A"},
                {"previousResourceSeen": True},
                {"revision": 2},
            ):
                rows = [dict(row, ok=True) for row in steps]
                rows[1].update(changed)
                log.write_text("".join(json.dumps(row) + "\n" for row in rows))
                if changed:
                    with self.assertRaises(ValueError):
                        results.switch_proof(log, matrix)
                else:
                    self.assertEqual(results.switch_proof(log, matrix), steps)
