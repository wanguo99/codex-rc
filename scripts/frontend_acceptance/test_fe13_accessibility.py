"""The two verified runners have different, non-interchangeable completion sets."""

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe13_coverage_runs import outcomes
from fe13_inventory import inventory_commit
from matrix import BOOK, ROOT


class AccessibilityEvidence(unittest.TestCase):
    def setUp(self):
        self.run = Path(self.enterContext(TemporaryDirectory()))
        self.frontend = self.run / "run/frontend"
        (self.frontend / "tests/workspace").mkdir(parents=True)
        self.meta = {"suite": "accessibility", "files": [], "exitCode": 0, "engine": "chromium"}

    def prepare(self, group):
        root = ROOT / ("frontend" if group == "A" else "rust-frontend")
        # A Devtool test job contains only the selected Web tree. The
        # original runner is a test input tied to the frozen inventory.
        projected = group == "A" and os.getenv("RC_TEST_FRONTEND") == "rust-frontend"
        revision = inventory_commit(BOOK) if projected else None
        for path in [
            "package.json",
            "tests/workspace-accessibility.mjs",
            "tests/workspace/accessible-controls.mjs",
        ]:
            data = (
                subprocess.check_output(["git", "cat-file", "blob", f"{revision}:frontend/{path}"], cwd=ROOT)
                if projected
                else (root / path).read_bytes()
            )
            (self.frontend / path).write_bytes(data)
        pkg = json.loads((self.frontend / "package.json").read_bytes())
        surveys = [
            "desktop-login",
            "desktop-session-list",
            "desktop-connections",
            "desktop-session-chat",
            "mobile-viewport-chat",
            "mobile-chat-uncovered",
            "desktop-chat-uncovered",
            "desktop-chat-dark",
            "mobile-chat-dark",
            "mobile-async-question",
        ]
        controls = ["keyboardChoices", "spaceChoices", "panelApprovalFocus"]
        if group == "B":
            controls.append("panelSummaryFocus")
            surveys.extend(["mobile-navigation-drawer", "mobile-settings", "mobile-session-menu"])
        controls.extend(
            [
                "terminalAndStatus",
                "historySearch",
                "delayedSettings",
                "unavailableHistorySearch",
                "narrowScan",
            ]
        )
        header = [
            f"> {pkg['name']}@{pkg['version']} test:accessibility",
            "> node tests/workspace-accessibility.mjs",
        ]
        return (
            header
            + [json.dumps(dict(name=name, passes=1, incomplete=[], violations=[])) for name in surveys]
            + ["Verified " + name for name in controls]
        )

    def check(self, group, lines, code=0):
        (self.run / "output.log").write_text("\n".join(lines) + "\n")
        return outcomes(self.run, self.meta | {"exitCode": code}, [], group=group)

    def test_projected_runner_rejects_missing_original_and_keeps_selected_files(self):
        with (
            patch.dict(os.environ, RC_TEST_FRONTEND="rust-frontend"),
            patch.object(
                subprocess, "check_output", side_effect=subprocess.CalledProcessError(1, "git")
            ) as git,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                self.prepare("A")
            git.assert_called_once_with(
                ["git", "cat-file", "blob", f"{inventory_commit(BOOK)}:frontend/package.json"], cwd=ROOT
            )
            self.prepare("B")
            self.assertEqual(git.call_count, 1)
            self.assertEqual(
                (self.frontend / "package.json").read_bytes(),
                (ROOT / "rust-frontend/package.json").read_bytes(),
            )

    def test_control_lists_and_surveys_are_fixed_to_each_runner(self):
        for group, markers, surveys in [("A", 8, 10), ("B", 9, 13)]:
            lines = self.prepare(group)
            self.assertEqual(
                self.check(group, lines), dict(state="complete", markers=markers, surveys=surveys)
            )
            self.assertEqual(self.check(group, lines, 1), dict(state="failed"))
            with self.assertRaisesRegex(ValueError, "drivers"):
                self.check("B" if group == "A" else "A", lines)
            for i in range(len(lines)):
                with self.subTest(group=group, index=i), self.assertRaises(ValueError):
                    self.check(group, lines[:i] + lines[i + 1 :])
            for extra in ["TAP version 13", "Verified panelSummaryFocus", "Verified narrowScan", "FAIL test"]:
                with self.subTest(group=group, extra=extra), self.assertRaises(ValueError):
                    self.check(group, lines + [extra])
            for key, value in [
                ("passes", True),
                ("passes", 0),
                ("violations", ["issue"]),
                ("incomplete", False),
                ("name", "desktop-login"),
            ]:
                invalid = json.dumps(json.loads(lines[3]) | {key: value})
                with self.subTest(group=group, key=key), self.assertRaises(ValueError):
                    self.check(group, lines[:3] + [invalid] + lines[4:])
            wrong_order = lines[:-2] + [lines[-1], lines[-2]]
            with self.assertRaises(ValueError):
                self.check(group, wrong_order)
            (self.frontend / "tests/workspace/accessible-controls.mjs").write_text("")
            with self.assertRaisesRegex(ValueError, "drivers"):
                self.check(group, lines)
