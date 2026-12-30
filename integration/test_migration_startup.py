"""Offline tests for the 010 ordinary-startup observer. Never launch a product."""

from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import migration_startup as check
import migration_startup_probe as probe


class Startup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = check.sources()

    def test_exact_scope_and_isolation(self):
        self.assertEqual(check.CASES, probe.CASES)
        self.assertEqual(self.meta["source"]["number"], "010")
        self.assertEqual(list(self.meta["programs"]), ["C", "D"])
        with self.assertRaises(ValueError):
            probe.probe("tty25")
        with self.assertRaises(ValueError):
            check.expected("tty23")
        with TemporaryDirectory() as tmp, patch("migration_review_lab.subprocess.run") as run:
            root = Path(tmp)
            run.return_value = subprocess.CompletedProcess([], 0, check.expected("tty25"), b"")
            row = check.trial(root, root / "lab", root / "candidate", "D", "tty25")
            self.assertTrue(row["passed"])
            command = run.call_args.args[0]
            for flag in ("--unshare-net", "--unshare-pid", "--new-session"):
                self.assertIn(flag, command)
            self.assertEqual(command.count("--bind"), 1)
            self.assertEqual(command[command.index("--bind") + 2], "/r")
            self.assertEqual(command[-2:], [check.PROBE, "tty25"])
            self.assertEqual(run.call_args.kwargs["env"]["CODEX_RC_UPDATE_CHECKS"], "0")
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            run.return_value = subprocess.CompletedProcess([], 0, check.expected("pipe24"), b"unexpected")
            self.assertFalse(check.trial(root, root / "lab", root / "candidate", "C", "pipe24")["passed"])

    def test_normal_command_never_uses_check_or_inherited_stdio(self):
        for tty in (False, True):
            result = subprocess.CompletedProcess([], 1, None if tty else b"", probe.ERRORS[tty][0])
            with patch.object(probe.subprocess, "run", return_value=result) as run:
                self.assertEqual(probe.launch("copy", tty)["refusalExit"], 1)
                self.assertEqual(run.call_args.args[0], [probe.PROGRAM, "--data-dir", "copy"])
                opts = run.call_args.kwargs
                self.assertEqual(opts["env"]["CODEX_RC_UPDATE_CHECKS"], "0")
                self.assertEqual(opts["timeout"], 8)
                if tty:
                    self.assertEqual(opts["stdin"], opts["stdout"])
                    self.assertNotIn(opts["stdin"], (0, 1, 2))
                else:
                    self.assertEqual((opts["stdin"], opts["stdout"]), (subprocess.DEVNULL, subprocess.PIPE))

    def test_reject_other_errors_success_or_terminal_output(self):
        for tty in (False, True):
            for reason in ("wrong", "success", "output"):

                def fake(command, **args):
                    if tty and reason == "output":
                        os.write(args["stdout"], b"unexpected")
                    return subprocess.CompletedProcess(
                        command,
                        0 if reason == "success" else 1,
                        b"unexpected" if reason == "output" else b"",
                        probe.ERRORS[tty != (reason == "wrong")][0],
                    )

                with patch.object(probe.subprocess, "run", side_effect=fake), self.assertRaises(ValueError):
                    probe.launch("copy", tty)

    def test_only_eight_complete_original_refusals(self):
        rows = []
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for group, name in product("CD", check.CASES):
                raw = check.expected(name)
                rows.append(
                    dict(json.loads(raw), exit=0, group=group, passed=True, log=sha256(raw).hexdigest())
                )
                (root / f"{group}-{name}.private").write_bytes(raw)
            (root / "attempts.jsonl").write_bytes(b"".join(check.encoded(r) for r in rows))
            report = dict(self.meta, results=rows)
            check.validate(self.meta, report, root)
            (root / "C-tty24.private").write_bytes(check.expected("pipe24"))
            with self.assertRaises(ValueError):
                check.validate(self.meta, report, root)
            for changes in (
                {"refusalExit": 0},
                {"refusalExit": True},
                {"group": "D"},
                {"reason": "other"},
                {"copyUnchanged": False},
                {"markerCreated": True},
                {"log": "a" * 64},
                {"text": "detail"},
            ):
                edit = deepcopy(report)
                edit["results"][0].update(changes)
                with self.assertRaises(ValueError):
                    check.validate(self.meta, edit)
            for edit in (rows[:-1], rows[::-1], rows + [rows[0]]):
                with self.assertRaises(ValueError):
                    check.validate(self.meta, dict(self.meta, results=edit))
            with self.assertRaises(ValueError):
                check.validate(self.meta, report | dict(programs={"C": self.meta["programs"]["D"]}))
