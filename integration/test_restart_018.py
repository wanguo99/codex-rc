"""Recheck single-device recovery and SSH management acceptance guards."""

import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git
import restart_018 as replay


class RestartTests(unittest.TestCase):
    def test_cross_check_first_run_and_retries(self):
        directory = ROOT / "docs/acceptance/018"
        matrix = json.loads((directory / "matrix.json").read_bytes())
        pins = {k: v["commit"] for k, v in matrix["branches"].items()}
        attempts = set()
        for category, counts in (("ssh", [1, 0, 0, 0]), ("plan", [4, 4, 0, 0])):
            raw = (directory / f"restart-{category}.jsonl").read_text().splitlines()
            for row, failures in zip(map(json.loads, raw), counts, strict=True):
                self.assertNotIn(row["attempt"], attempts)
                attempts.add(row["attempt"])
                self.assertEqual((row["batch"], row["pins"]), (matrix["batch"], pins))
                self.assertEqual(row["state"], "failed" if failures else "finished")
                seen = 0
                for key, outcome in zip(row["inputs"], row["observations"], strict=True):
                    fields = ["group", "case", "engine", "view"]
                    self.assertEqual([outcome[k] for k in fields], key)
                    self.assertEqual(outcome["attempt"], row["attempt"])
                    for k, v in row["groups"][key[0]].items():
                        self.assertEqual(matrix["groups"][key[0]][k], v)
                    self.assertTrue(outcome["assets"])
                    ok = replay.assess(key[1], key[3], outcome["checks"], outcome["native"])
                    self.assertEqual(outcome["state"] == "passed", ok)
                    self.assertEqual(outcome["exit"] == 0, ok)
                    if not ok:
                        seen += 1
                        self.assertEqual(outcome["kind"], "timeout")
                        self.assertEqual(outcome["line"], 73 if category == "plan" else 137)
                    elif category == "plan" and key[-1] == "touch":
                        self.assertIn("INT.restart.return", outcome["checks"])
                self.assertEqual(seen, failures)

    def test_scope_and_input_identity(self):
        self.assertEqual(len(replay.selection(list("ABCD"), ["restart"], ["desktop", "touch"])), 8)
        self.assertEqual(
            len(replay.selection(list("AB"), ["forms", "concurrent", "settings"], ["desktop", "touch"])), 6
        )
        for group, cases in [(["A", "A"], ["restart"]), (["C"], ["forms"]), (["A"], ["forms", "forms"])]:
            with self.assertRaises(ValueError):
                replay.selection(group, cases, ["desktop"])

    def test_same_device_and_no_replayed_commands(self):
        checks = "INT.restart.before INT.restart.socket INT.restart.identity W19-115.restart INT.restart.checked FE3.account.scope".split()
        native = dict(verified=1, epochs=2, restart=1, auth=2, resumes=1, resumeAfter=0, start=0, reply=0)
        for view in ("desktop", "touch"):
            self.assertTrue(replay.assess("restart", view, checks, native))
            for miss in checks:
                self.assertFalse(replay.assess("restart", view, [k for k in checks if k != miss], native))
            for key in native.keys() - {"resumes"}:
                self.assertFalse(replay.assess("restart", view, checks, native | {key: native[key] + 1}))

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_observer_and_touch_handler_syntax(self):
        pins, _ = replay.reviewed(["management"])
        with TemporaryDirectory() as folder:
            source = Path(folder)
            script = source / "scripts/frontend_acceptance/ssh_forms_pair.mjs"
            script.parent.mkdir(parents=True)
            script.write_bytes(
                git(ROOT, "show", pins[FE] + ":scripts/frontend_acceptance/ssh_forms_pair.mjs")
            )
            replay.observe_forms(source)
            for probe in (script, Path(replay.__file__).with_name("restart_018_pair.mjs")):
                subprocess.run(["node", "--check", probe], check=True)
            with self.assertRaises(ValueError):
                replay.observe_forms(source)

    def test_missing_and_untrusted_report(self):
        with TemporaryDirectory() as folder:
            out = Path(folder) / "test.out"
            err = Path(folder) / "test.err"
            out.touch()
            err.touch()
            args = out, err, dict(frontendFiles=1), {}, ("B", "forms", "chromium", "both")
            for exit, expected in [(0, "no-report"), (124, "timeout")]:
                state, details = replay.collect(exit, *args)
                self.assertEqual(state, expected)
                self.assertFalse(details["assets"])
            out.write_text('NATIVE {"host": 1}\n')
            with self.assertRaises(ValueError):
                replay.collect(0, *args)


if __name__ == "__main__":
    unittest.main()
