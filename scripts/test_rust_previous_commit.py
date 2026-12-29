"""F24-154. Synthetic refs and metadata only. No checkout, tag or executable is needed."""

import os
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from rust_build_source import validate
from rust_previous_commit import BASELINES, select_previous_commit

ROOT = SCRIPTS.parent
WORKFLOW = ROOT / ".github/workflows/linux-release.yml"
CURRENT = "a" * 40
OVERRIDE = "b" * 40
DEFAULT = "7be4d14fe02e481562cd72bd9f836e92c7154103"
RC1 = "91a7096a5f8d24a3277621ad53b84c1f2bfaa533"
PINNED = ("refs/tags/v0.0.5", "refs/tags/v0.0.5-rc.2")
HISTORICAL = {
    "refs/tags/v0.0.5-rc.1": "0ea9d680365c88439c49e35cc67c8d64a1d4d94a",
    "refs/tags/v0.0.4": "b0c3e1af0b735ddb3ab37605679c3490c3f4076c",
    "refs/tags/v0.0.4-rc.2": "75e3843e4dfb28e7cb22cdf7732208c7aa53f349",
    "refs/tags/v0.0.4-rc.1": "47a994c75ec0d1456bc063e0d9c381783cc7e3a3",
    "refs/tags/v0.0.3": DEFAULT,
}


class PreviousCommit(unittest.TestCase):
    def test_all_pins_precede_even_an_unusable_repository_variable(self):
        pins = {**dict.fromkeys(PINNED, RC1), **HISTORICAL}
        self.assertEqual(BASELINES, pins)
        for ref, expected in pins.items():
            for variable in (None, "", OVERRIDE, CURRENT, "invalid fallback"):
                with self.subTest(ref=ref, variable=variable):
                    self.assertEqual(select_previous_commit(ref, CURRENT, variable), expected)

    def test_no_prefix_suffix_case_or_short_tag_matching(self):
        for ref in (
            "",
            "refs/heads/main",
            "refs/heads/v0.0.5",
            "refs/heads/refs/tags/v0.0.5",
            "refs/pull/5/merge",
            "v0.0.5",
            "v0.0.5-rc.2",
            "refs/tags/V0.0.5",
            "refs/tags/v0.0.5-rc",
            "refs/tags/v0.0.5-rc.20",
            "refs/tags/v0.0.5-rc.02",
            "refs/tags/v0.0.5-rc.2/other",
            "refs/tags/v0.0.5-rc.2\n",
            "refs/tags/v0.0.50",
            "refs/tags/v0.0.6",
            "refs/tags/v0.0.3-rc",
            "refs/tags/v0.0.4-rc.3",
        ):
            with self.subTest(ref=ref):
                self.assertEqual(select_previous_commit(ref, CURRENT, OVERRIDE), OVERRIDE)
                self.assertEqual(select_previous_commit(ref, CURRENT, ""), DEFAULT)
                self.assertEqual(select_previous_commit(ref, CURRENT), DEFAULT)

    def test_reject_invalid_or_identical_selected_commits_without_falling_back(self):
        for bad in (
            OVERRIDE[:-1],
            OVERRIDE + "0",
            OVERRIDE.upper(),
            OVERRIDE + "\n",
            " " + OVERRIDE,
            "g" * 40,
            "０" * 40,
            "HEAD^",
            "refs/tags/v0.0.5",
            0,
            False,
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    select_previous_commit("", CURRENT, bad)
                with self.assertRaises(ValueError):
                    select_previous_commit(PINNED[0], bad, OVERRIDE)
        for ref, commit in (("", OVERRIDE), (PINNED[0], RC1), (PINNED[1], RC1), *HISTORICAL.items()):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                select_previous_commit(ref, commit, OVERRIDE)
        with self.assertRaises(ValueError):
            select_previous_commit("refs/heads/main", DEFAULT)
        with self.assertRaises(ValueError):
            select_previous_commit(None, CURRENT)

    def test_public_frontend_selection_does_not_attest_a_rust_predecessor(self):
        source = select_previous_commit(PINNED[0], CURRENT, OVERRIDE)
        public = dict(commit=source, schemaVersion=25, version="0.0.5-rc.1")
        with self.assertRaises(ValueError):
            validate(public, source, "package")
        # A private build can have the same schema while its own verified
        # Web and Rust commits belong to a different update chain.
        private = dict(
            commit=OVERRIDE,
            rustCommit=OVERRIDE,
            webCommit=OVERRIDE,
            schemaVersion=25,
            os="linux",
            arch="x86_64",
            apiVersion=2,
            buildProfile="package",
        )
        validate(private, OVERRIDE, "package")
        with self.assertRaises(ValueError):
            validate(private, source, "package")
        with self.assertRaises(ValueError):
            validate({**private, "webCommit": source}, OVERRIDE, "package")

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-IB", SCRIPTS / "rust_previous_commit.py", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env={
                **{
                    name: os.environ[name]
                    for name in ("HOME", "TMPDIR", "TMP", "TEMP", "XDG_CACHE_HOME", "LD_LIBRARY_PATH")
                    if name in os.environ
                },
                "GITHUB_REF": PINNED[0],
                "PORTABLE_BASELINE": CURRENT,
                "CODEX_RC_PREVIOUS_COMMIT": CURRENT,
                "PREVIOUS_EXE": "never-execute",
            },
            timeout=10,
            umask=0o077,
        )

    def test_cli_is_one_line_and_uses_only_explicit_inputs(self):
        for ref, variable, expected in (
            (PINNED[0], OVERRIDE, RC1),
            (PINNED[1], "bad", RC1),
            ("refs/heads/main", OVERRIDE, OVERRIDE),
            ("refs/heads/main", "", DEFAULT),
            ("", None, DEFAULT),
        ):
            with self.subTest(ref=ref, variable=variable):
                extra = [] if variable is None else ["--baseline", variable]
                result = self.cli("--ref", ref, "--commit", CURRENT, *extra)
                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr), (0, f"{expected}\n".encode(), b"")
                )

    def test_cli_rejections_do_not_emit_a_baseline(self):
        for args in (
            ("--ref", PINNED[1], "--commit", RC1, "--baseline", OVERRIDE),
            ("--ref", "refs/heads/main", "--commit", CURRENT, "--baseline", "invalid-input"),
            ("--ref", PINNED[0], "--commit", CURRENT[:12]),
            ("--ref", PINNED[0]),
            ("--commit", CURRENT),
            ("--ref", "", "--commit", CURRENT, "--base", OVERRIDE),
            ("--ref", PINNED[0], "--commit", CURRENT, "--ref", "refs/heads/test"),
            ("--ref", PINNED[1], "--commit", CURRENT, "--commit", OVERRIDE),
            ("--ref", "", "--commit", CURRENT, "--baseline", "", "--baseline", OVERRIDE),
        ):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"invalid-input", result.stderr)

    @unittest.skipUnless(WORKFLOW.is_file(), "The minimal unit mount omits the release workflow")
    def test_source_contract_matches_the_workflow_and_local_default(self):
        # Check the expression as text. Never execute workflow YAML or source shell.
        lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
        (expression,) = [
            line.split(":", 1)[1].strip() for line in lines if line.strip().startswith("PORTABLE_BASELINE:")
        ]
        terms = [
            f"(github.ref == '{PINNED[0]}' || github.ref == '{PINNED[1]}') && '{RC1}'",
            *(f"github.ref == '{ref}' && '{sha}'" for ref, sha in HISTORICAL.items()),
            "vars.CODEX_RC_PREVIOUS_COMMIT",
            f"'{DEFAULT}'",
        ]
        self.assertEqual(" ".join(expression.split()), "${{ " + " || ".join(terms) + " }}")
        build = (SCRIPTS / "container-build.sh").read_text(encoding="utf-8")
        self.assertIn("base=${PORTABLE_BASELINE:-" + DEFAULT + "}", build.splitlines())
        notes = (ROOT / "docs/releases/v0.0.5.md").read_text(encoding="utf-8")
        (upgrade,) = [line for line in notes.splitlines() if RC1 in line]
        self.assertIn("v0.0.5-rc.1", upgrade)
        self.assertIn("v25", upgrade)


if __name__ == "__main__":
    unittest.main()
