"""Pure checks for synthetic argument framing and fixed, non-executed templates."""

from pathlib import Path
import json
import subprocess
import unittest
from unittest.mock import patch

from local_helpers import (
    BE,
    FALLBACK,
    INSTALLER,
    ORIGINS,
    REPO,
    ROOT,
    SERVICE,
    TEMPLATE,
    VENV,
    evaluate,
    fixture,
    installation,
    launcher,
    reviewed_matrix,
    sandbox,
    templates,
)


def trace(interpreter, args, *, code=0, flags=("-m", "codex_rc.cli"), backend=REPO + "/backend"):
    values = [interpreter, ORIGINS["inside"][0], backend, str(len(args) + 2), *flags, *args]
    return subprocess.CompletedProcess([], code, b"".join(x.encode() + b"\0" for x in values), b"")


class ForwardingTests(unittest.TestCase):
    def test_fallback_and_precedence(self):
        for layout in ("missing", "nonexec", "venv"):
            for path in (FALLBACK, VENV):
                result = evaluate(trace(path, []), layout, "inside", [], 0)
                self.assertEqual(result["matched"], (layout == "venv") == (path == VENV))

    def test_arguments_must_match_individually(self):
        args = ["left right", "", "中文", "*.txt", "line\nbreak"]
        actual = trace(VENV, args, code=37)
        self.assertTrue(evaluate(actual, "venv", "inside", args, 37)["matched"])
        for expected in (["left", "right", *args[1:]], [args[0], *args[2:]], list(reversed(args))):
            self.assertFalse(evaluate(actual, "venv", "inside", expected, 37)["matched"])
        self.assertFalse(evaluate(actual, "venv", "inside", args, 0)["matched"])

    def test_cli_and_backend_are_fixed_and_cwd_is_preserved(self):
        for job, origin in (
            (trace(VENV, [], flags=("-m", "other")), "inside"),
            (trace(VENV, [], backend="/ignored"), "inside"),
            (trace(VENV, []), "relative"),
        ):
            self.assertFalse(evaluate(job, "venv", origin, [], 0)["matched"])

    def test_missing_interpreter_requires_specific_diagnostic(self):
        proc = subprocess.CompletedProcess([], 127, b"", b"exec: python3: not found\n")
        self.assertTrue(evaluate(proc, "neither", "inside", [], 0)["matched"])
        proc.stderr = b"unrelated error"
        self.assertFalse(evaluate(proc, "neither", "inside", [], 0)["matched"])

    def test_refuse_unreviewed_code(self):
        with self.assertRaises(ValueError):
            fixture(Path("."), b"unreviewed", "venv")

    @patch("local_helpers.subprocess.run")
    def test_isolation_arguments(self, run):
        sandbox(Path("fixture"), "inside", [], 0)
        cmd = run.call_args.args[0]
        for flag in ("--clearenv", "--unshare-net", "--unshare-pid", "--remount-ro", "--die-with-parent"):
            self.assertIn(flag, cmd)
        self.assertNotIn("--bind", cmd)
        mounts = {cmd[i + 2] for i, k in enumerate(cmd) if k == "--ro-bind"}
        self.assertEqual(
            mounts,
            {
                "/case",
                "/bin/sh",
                "/bin/dirname",
                "/bin/readlink",
                "/lib64/ld-linux-x86-64.so.2",
                "/lib/x86_64-linux-gnu/libc.so.6",
            },
        )
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    @patch("local_helpers.fixture")
    @patch("local_helpers.sandbox", side_effect=subprocess.TimeoutExpired([], 10))
    def test_timeouts_remain_visible(self, _sandbox, _fixture):
        result = launcher(Path("."), b"")
        self.assertEqual(len(result["cases"]), 27)
        self.assertEqual(result["matched"], 0)
        self.assertTrue(all(c["timeout"] for c in result["cases"]))
        self.assertEqual(result["cases"][-1]["expectedExit"], 127)


class TemplateTests(unittest.TestCase):
    def test_published_inputs_match_only_their_own_matrix(self):
        for number in ("001", "007"):
            pins = json.loads((ROOT / f"integration/batches/{number}.json").read_bytes())
            self.assertTrue(reviewed_matrix(pins)["batch"])
            with self.assertRaisesRegex(ValueError, "Wrong pins"):
                reviewed_matrix({**pins, "main": "0" * 40})
            with self.assertRaisesRegex(ValueError, "Review new matrix"):
                reviewed_matrix({**pins, BE: "0" * 40})

    def test_unit_and_toml_are_checked_as_local_data(self):
        unit = (ROOT / SERVICE).read_text()
        config = (ROOT / TEMPLATE).read_text()
        self.assertTrue(all(templates(unit, config).values()))
        self.assertFalse(templates(unit.replace("[Unit]", "[Unit]\nPartOf=other"), config)["unitScope"])
        self.assertFalse(templates(unit.replace("on-failure", "always"), config)["ownRestart"])
        self.assertFalse(templates(unit, config.replace("enable = true", "enable = 1"))["tls"])
        self.assertFalse(templates(unit, config.replace('type = "tcp"', 'type = "other"'))["oneMapping"])

    def test_static_installer_checks_never_invoke_the_program(self):
        source = (ROOT / INSTALLER).read_text()
        with patch("local_helpers.subprocess.run", side_effect=AssertionError("unexpected program")):
            self.assertTrue(all(installation(source).values()))
            changed = installation(source.replace("--check", "--changed"))
            self.assertFalse(changed["launcherOptions"])
            self.assertFalse(changed["policyOptions"])
            self.assertFalse(installation(source.replace("installed_policy", "changed"))["recheckAndCleanup"])
            with self.assertRaises(ValueError):
                installation(source + "\nextra\n")


if __name__ == "__main__":
    unittest.main()
