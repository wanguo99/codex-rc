"""F24-154. Synthetic refs and metadata only. No checkout, tag or executable is needed."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from rust_build_source import validate
from rust_previous_commit import BASELINES, select_previous_commit

ROOT = SCRIPTS.parent
WORKFLOW = ROOT / ".github/workflows/linux-release.yml"
CONFIG = ROOT / "configs/build/build-baseline.toml"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from scripts.build import release

CURRENT = "a" * 40
OVERRIDE = "b" * 40
UNKNOWN = "refs/tags/v9.9.9"
RELEASE = "refs/tags/v0.0.6"
REISSUE = "389eb62cfdd31603feb6a85b0cfb4e10a73ed65f"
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
EXPECTED_PINS = {RELEASE: REISSUE, **dict.fromkeys(PINNED, RC1), **HISTORICAL}


class PreviousCommit(unittest.TestCase):
    def test_all_pins_precede_even_an_unusable_repository_variable(self):
        self.assertEqual(BASELINES, EXPECTED_PINS)
        for ref, expected in EXPECTED_PINS.items():
            for event in (None, "push", "workflow_dispatch"):
                for variable in (None, "", OVERRIDE, CURRENT, "invalid fallback"):
                    with self.subTest(ref=ref, event=event, variable=variable):
                        self.assertEqual(
                            select_previous_commit(ref, CURRENT, variable, event=event), expected
                        )

    def test_no_prefix_suffix_case_or_short_tag_matching(self):
        for ref in (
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
            "refs/tags/v0.0.6-rc.1",
            "refs/heads/v0.0.6",
            UNKNOWN,
            "refs/tags/v0.0.3-rc",
            "refs/tags/v0.0.4-rc.3",
        ):
            with self.subTest(ref=ref):
                self.assertEqual(select_previous_commit(ref, CURRENT, OVERRIDE), OVERRIDE)
                for missing in ("", None):
                    with self.assertRaisesRegex(ValueError, "CODEX_RC_PREVIOUS_COMMIT"):
                        select_previous_commit(ref, CURRENT, missing)

    def test_only_explicit_manual_or_local_can_default(self):
        for ref, event in (
            ("", None),
            ("refs/heads/main", "workflow_dispatch"),
            (UNKNOWN, "workflow_dispatch"),
        ):
            with self.subTest(ref=ref):
                for missing in ("", None):
                    self.assertEqual(select_previous_commit(ref, CURRENT, missing, event=event), DEFAULT)
                self.assertEqual(select_previous_commit(ref, CURRENT, OVERRIDE, event=event), OVERRIDE)
                for invalid in (CURRENT, OVERRIDE.upper(), OVERRIDE + "\n", " "):
                    with self.assertRaises(ValueError):
                        select_previous_commit(ref, CURRENT, invalid, event=event)
        for missing in ("", None):
            with self.assertRaisesRegex(ValueError, "CODEX_RC_PREVIOUS_COMMIT"):
                select_previous_commit(UNKNOWN, CURRENT, missing, event="push")
        for previous in (DEFAULT, OVERRIDE):
            self.assertEqual(select_previous_commit(UNKNOWN, CURRENT, previous, event="push"), previous)

    def test_explicit_workflow_event_and_ref_must_agree(self):
        for event, ref in (
            ("push", ""),
            ("push", "refs/heads/main"),
            ("workflow_dispatch", ""),
            ("workflow_dispatch", "refs/heads/"),
            ("workflow_dispatch", "refs/pull/5/merge"),
            ("workflow_dispatch", "refs/tags/V0.0.5"),
            ("push", "refs/tags/v0.0.5-RC.2"),
            ("push", "refs/tags/v0.0.5\n"),
            ("push", "v0.0.5"),
            ("WORKFLOW_DISPATCH", UNKNOWN),
            ("pull_request", PINNED[0]),
        ):
            with self.subTest(event=event, ref=ref), self.assertRaises(ValueError):
                select_previous_commit(ref, CURRENT, OVERRIDE, event=event)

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
        for ref, commit in (("", OVERRIDE), *EXPECTED_PINS.items()):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                select_previous_commit(ref, commit, OVERRIDE)
        with self.assertRaises(ValueError):
            select_previous_commit("refs/heads/main", DEFAULT, event="workflow_dispatch")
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
                "GITHUB_EVENT_NAME": "workflow_dispatch",
                "RUST_WEB_EVENT": "workflow_dispatch",
                "PORTABLE_BASELINE": CURRENT,
                "CODEX_RC_PREVIOUS_COMMIT": CURRENT,
                "PREVIOUS_EXE": "never-execute",
                "PREVIOUS_EVIDENCE_SHA256": "e" * 64,
            },
            timeout=10,
            umask=0o077,
        )

    def test_cli_is_one_line_and_uses_only_explicit_inputs(self):
        for ref, event, variable, expected in (
            (RELEASE, "push", OVERRIDE, REISSUE),
            (PINNED[0], "push", OVERRIDE, RC1),
            (PINNED[1], None, "bad", RC1),
            (UNKNOWN, "push", OVERRIDE, OVERRIDE),
            (UNKNOWN, "workflow_dispatch", None, DEFAULT),
            ("refs/heads/main", None, OVERRIDE, OVERRIDE),
            ("refs/heads/main", "workflow_dispatch", "", DEFAULT),
            ("", None, None, DEFAULT),
        ):
            with self.subTest(ref=ref, variable=variable):
                extra = [] if variable is None else ["--baseline", variable]
                if event is not None:
                    extra.extend(["--event", event])
                result = self.cli("--ref", ref, "--commit", CURRENT, *extra)
                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr), (0, f"{expected}\n".encode(), b"")
                )

    def test_cli_rejections_do_not_emit_a_baseline(self):
        for args in (
            ("--ref", UNKNOWN, "--commit", CURRENT),
            ("--ref", UNKNOWN, "--commit", CURRENT, "--event", "push", "--baseline", ""),
            ("--ref", UNKNOWN, "--commit", CURRENT, "--event", "push", "--baseline", OVERRIDE.upper()),
            ("--ref", UNKNOWN, "--commit", CURRENT, "--event", "workflow_dispatch", "--event", "push"),
            ("--ref", UNKNOWN, "--commit", CURRENT, "--event", "WORKFLOW_DISPATCH"),
            ("--ref", PINNED[0], "--commit", CURRENT, "--previous-evidence-sha256", "e" * 64),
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

    def test_source_contract_matches_the_workflow_and_devtool_entry(self):
        # Check the expression as text. Never execute workflow YAML or source shell.
        self.assertTrue(WORKFLOW.is_file(), f"Missing release workflow: {WORKFLOW}")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        lines = workflow.splitlines()
        (expression,) = [
            line.split(":", 1)[1].strip() for line in lines if line.strip().startswith("PORTABLE_BASELINE:")
        ]
        terms = [
            f"github.ref == '{RELEASE}' && '{REISSUE}'",
            f"(github.ref == '{PINNED[0]}' || github.ref == '{PINNED[1]}') && '{RC1}'",
            *(f"github.ref == '{ref}' && '{sha}'" for ref, sha in HISTORICAL.items()),
            "vars.CODEX_RC_PREVIOUS_COMMIT",
            f"(github.event_name == 'workflow_dispatch' && '{DEFAULT}')",
            "''",
        ]
        self.assertEqual(" ".join(expression.split()), "${{ " + " || ".join(terms) + " }}")
        entry = "./devtool build package -b config-origin-backend-origin-frontend"
        self.assertEqual(workflow.count(entry), 1)
        start = workflow.index("Check the release predecessor")
        check = workflow[start : workflow.index(entry)]
        self.assertIn('! "${PORTABLE_BASELINE:-}" =~ ^[0-9a-f]{40}$', check)
        self.assertIn('"$PORTABLE_BASELINE" == "$GITHUB_SHA"', check)
        self.assertIn(
            'report["previousCommit"] == evidence["resources"]["previousCommit"] == os.environ["PORTABLE_BASELINE"]',
            workflow,
        )
        notes = (ROOT / "docs/releases/v0.0.5.md").read_text(encoding="utf-8")
        (upgrade,) = [line for line in notes.splitlines() if RC1 in line]
        self.assertIn("v0.0.5-rc.1", upgrade)
        self.assertIn("v25", upgrade)

    def test_devtool_candidate_tasks_invoke_the_release_module(self):
        self.assertTrue(CONFIG.is_file(), f"Missing Devtool configuration: {CONFIG}")
        tasks = tomllib.loads(CONFIG.read_text(encoding="utf-8"))["tasks"]
        for mode in ("package", "update"):
            self.assertIn("check-" + mode, tasks[mode]["dependencies"])
            for action in ("check-" + mode, mode):
                self.assertTrue(tasks[action]["build"].endswith(" -m scripts.build.release " + action))


class DevtoolPreflight(unittest.TestCase):
    """Run the real candidate input checks, substituting only the Git query."""

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"])))
        self.task = SimpleNamespace(
            root=root,
            src=root / "frozen",
            check=root / "check",
            rust=False,
            data={"dirty": False},
            commit=CURRENT,
            record=dict,
        )
        self.control = self.task.check / "candidate.json"
        self.git = self.enterContext(patch.object(release, "git", autospec=True))
        self.enterContext(patch.dict(os.environ))
        for name in ("OUT", "PORTABLE_BASELINE", "PREVIOUS_EXE", "RECOVERY_EXE"):
            os.environ.pop(name, None)

    def test_original_package_checks_selected_commit_against_frozen_head(self):
        self.assertEqual(release.DEFAULT_PREVIOUS, DEFAULT)
        for previous in (None, RC1, REISSUE, OVERRIDE):
            with self.subTest(previous=previous):
                if previous is not None:
                    os.environ["PORTABLE_BASELINE"] = previous
                expected = previous or DEFAULT
                receipt = release.preflight(self.task, "package")
                self.assertEqual(receipt, release.digest(self.control))
                self.assertEqual(release.read(self.control), dict(mode="package", baseline=expected))
                self.git.assert_called_once_with(
                    self.task.src, "merge-base", "--is-ancestor", expected, CURRENT
                )
                self.git.reset_mock()
                self.control.unlink()

    def test_invalid_explicit_predecessor_nonancestor_or_existing_output(self):
        for invalid in ("", OVERRIDE.upper(), OVERRIDE[:12], OVERRIDE + "\n", CURRENT):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "predecessor"):
                os.environ["PORTABLE_BASELINE"] = invalid
                release.preflight(self.task, "package")
        os.environ["PORTABLE_BASELINE"] = OVERRIDE
        out = self.task.root / "candidate"
        out.mkdir()
        with patch.dict(os.environ, OUT=str(out)), self.assertRaisesRegex(ValueError, "OUT"):
            release.preflight(self.task, "package")
        self.assertEqual(list(out.iterdir()), [])
        self.git.assert_not_called()
        self.git.side_effect = subprocess.CalledProcessError(1, "merge-base")
        with self.assertRaises(subprocess.CalledProcessError):
            release.preflight(self.task, "package")
        self.assertFalse(self.control.exists())

    def test_web_selection_and_history_digest_cannot_supply_an_update_executable(self):
        self.task.rust = True
        os.environ.update(PORTABLE_BASELINE=RC1, PREVIOUS_EVIDENCE_SHA256="e" * 64)
        release.preflight(self.task, "package")
        self.assertEqual(release.read(self.control), {"mode": "package"})
        with self.assertRaisesRegex(ValueError, "PREVIOUS_EXE"):
            release.preflight(self.task, "update")
        self.git.assert_not_called()


if __name__ == "__main__":
    unittest.main()
