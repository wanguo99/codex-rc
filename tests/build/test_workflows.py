"""Exercise the actual Devtool trust checks and cross-job Linux receipt without CI credentials."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from scripts.build.testing import save_reports

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / ".github/workflows/ci.yml").read_text()
RELEASE = (ROOT / ".github/workflows/linux-release.yml").read_text()
PROFILE = "config-origin-backend-origin-frontend"


def shell_step(workflow, name):
    # The framework suite runs on a bare Python host. Read only this literal shell block.
    block = workflow.split(f"      - name: {name}\n", 1)[1].split("        run: |\n", 1)[1]
    return textwrap.dedent(block.split("\n      - ", 1)[0])


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def shell(self, command, *, ok=True, **env):
        result = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", command],
            cwd=self.root,
            env=os.environ | env,
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def test_native_entry_and_pinned_tool_before_execution(self):
        binary = self.root / "devtool"
        sidecar = self.root / "devtool.sha256"
        for workflow, task in [(CI, "test"), (RELEASE, "package")]:
            with self.subTest(task=task):
                script = shell_step(workflow, "Verify the pinned Devtool binary")
                entry = f"./devtool build {task} -b {PROFILE}"
                self.assertEqual(workflow.count(entry), 1)
                self.assertLess(workflow.index("Verify the pinned Devtool binary"), workflow.index(entry))
                shutil.copy2(ROOT / "devtool", binary)
                shutil.copyfile(ROOT / "devtool.sha256", sidecar)
                self.shell(script)
                binary.write_text("#!/bin/bash\ntouch ran\n")
                sha = hashlib.sha256(binary.read_bytes()).hexdigest()
                sidecar.write_text(f"{sha}  devtool\n")
                self.shell(script, ok=False)
                self.assertFalse((self.root / "ran").exists())

    def test_four_combinations_use_their_own_test_profile_and_attachments(self):
        command = shell_step(CI, "Run checks in the Linux builder")
        tool = self.root / "devtool"
        tool.write_text('#!/bin/bash\necho "$*"\n[[ "$2" != "$FAIL_TASK" ]]\n')
        tool.chmod(0o700)
        self.assertIn("fail-fast: false", CI)
        self.assertIn("backend: [origin, rust]", CI)
        self.assertIn("web: [frontend, rust-frontend]", CI)
        self.assertIn("BACKEND: ${{ matrix.backend }}", CI)
        self.assertIn("WEB: ${{ matrix.web }}", CI)
        self.assertNotIn("steps.checks.outputs.logs", CI)
        self.assertEqual(CI.count("path: ${{ runner.temp }}/"), 2)
        self.assertEqual(CI.count("name: ${{ matrix.backend }}-${{ matrix.web }}-"), 2)
        self.assertLess(
            CI.index("Verify the pinned Devtool binary"), CI.index("Run checks in the Linux builder")
        )
        rust_tasks = ["test-framework", "test-contract", "test-integration", "test-frontend"]
        for backend in ("origin", "rust"):
            for variant, web in (("origin", "frontend"), ("rust", "rust-frontend")):
                with self.subTest(backend=backend, web=web):
                    profile = f"config-{backend}-backend-{variant}-frontend"
                    tasks = ["test"] if backend == "origin" else rust_tasks
                    expected = [f"build {task} -b {profile}" for task in tasks]
                    log = self.shell(command, WEB=web, BACKEND=backend, FAIL_TASK="")
                    self.assertEqual(log.splitlines(), expected)
                    self.assertTrue((ROOT / f"configs/build/{profile}.toml").is_file())
                    for index, task in enumerate(tasks):
                        log = self.shell(command, WEB=web, BACKEND=backend, FAIL_TASK=task, ok=False)
                        self.assertEqual(log.splitlines(), expected[: index + 1])
        for backend, web in (("origin", "unknown"), ("rust", "unknown"), ("unknown", "frontend")):
            self.assertEqual(self.shell(command, BACKEND=backend, WEB=web, ok=False), "")

    def test_workflows_use_pinned_actions_and_leave_no_git_credentials(self):
        actions = set()
        for workflow in (CI, RELEASE):
            for step in workflow.split("      - uses: ")[1:]:
                action = step.splitlines()[0].split()[0]
                name, _, revision = action.partition("@")
                actions.add(name)
                self.assertRegex(revision, r"^[0-9a-f]{40}$")
                if name == "actions/checkout":
                    self.assertIn("persist-credentials: false", step.split("\n      - ", 1)[0])
        self.assertEqual(
            actions,
            {
                "actions/checkout",
                "actions/setup-python",
                "actions/upload-artifact",
                "actions/download-artifact",
            },
        )

    def test_only_manual_rehearsals_default_to_the_historical_baseline(self):
        fallback = "7be4d14fe02e481562cd72bd9f836e92c7154103"
        baseline = RELEASE.split("  PORTABLE_BASELINE: ", 1)[1].splitlines()[0]
        self.assertIn("github.ref == 'refs/tags/v0.0.3' && '" + fallback + "'", baseline)
        self.assertTrue(
            baseline.endswith(
                "|| vars.CODEX_RC_PREVIOUS_COMMIT || (github.event_name == 'workflow_dispatch' && '"
                + fallback
                + "') || '' }}"
            )
        )
        step = "Check the release predecessor"
        self.assertLess(RELEASE.index(step), RELEASE.index("./devtool build package"))
        script = shell_step(RELEASE, step)
        for previous in ("", "false", "abc123", "g" * 40, "a" * 40, "b" * 40 + "\n"):
            with self.subTest(previous=previous):
                log = self.shell(script, ok=False, PORTABLE_BASELINE=previous, GITHUB_SHA="a" * 40)
                self.assertIn("CODEX_RC_PREVIOUS_COMMIT", log)
        for previous in (fallback, "b" * 40):
            self.shell(script, PORTABLE_BASELINE=previous, GITHUB_SHA="a" * 40)

    def test_failure_evidence_reaches_the_runner(self):
        class Job:
            reports = self.root / "private"
            name = "test-frontend"
            result = self.root / "result"

        Job.result.mkdir()
        out, temp = self.root / "GITHUB_OUTPUT", self.root / "temp"
        temp.mkdir()
        for web, name in (
            ("frontend", "operations"),
            ("frontend", "workspace-domains"),
            ("frontend", "browser"),
            ("rust-frontend", "browser"),
            ("rust-frontend", "operations"),
            ("rust-frontend", "fe13"),
        ):
            with self.subTest(web=web, name=name):
                browser = name == "browser"
                step = "Locate browser failure" if browser else "Record failed frontend tests"
                file = name + (".log" if browser else ".tap")
                body = (
                    "" if browser else "not ok 1 - synthetic\n"
                ) + f"/work/src/{web}/tests/theme.mjs:21:9\n"
                folder = self.root / f"{web}-{name}"
                folder.mkdir()
                (folder / (name + ".failed")).touch()
                (folder / file).write_text(body)
                with patch.dict(
                    os.environ, GITHUB_ACTIONS="true", GITHUB_OUTPUT=str(out), RUNNER_TEMP=str(temp)
                ):
                    save_reports(Job, folder)
                self.assertEqual(out.read_text().splitlines()[-1], "failed=" + name)
                self.assertEqual((temp / file).read_text(), body)
                annotation = self.shell(shell_step(CI, step), RUNNER_TEMP=str(temp), SUITE=name, WEB=web)
                self.assertIn(f"::error file={web}/tests/theme.mjs,line=21,col=9::", annotation)
                if browser:
                    self.assertNotIn("/work/src", annotation)
                else:
                    self.assertIn("::error::" + name + " - not ok 1 - synthetic", annotation)

    def test_candidate_mismatch_stops_archive_job(self):
        script = shell_step(RELEASE, "Match the candidate receipt to the downloaded artifacts")
        dest = self.root / "candidate"
        release, dist = dest / "release-bin", dest / "dist"
        release.mkdir(parents=True)
        dist.mkdir()
        binary, archive = release / "codex-rc-linux-amd64", dist / "codex-rc-linux-amd64.tar.gz"
        previous = dest / "baseline-bin/codex-rc"
        previous.parent.mkdir()
        previous.write_bytes(b"synthetic baseline")
        tests = dest / "python-tests.json"
        tests.write_text("{}")
        binary.write_bytes(b"synthetic executable")
        archive.write_bytes(b"synthetic archive")
        env = {"GITHUB_SHA": "a" * 40, "PORTABLE_BASELINE": "b" * 40}
        build = shell_step(RELEASE, "Build and verify the Linux candidate in the shared builder")
        out = self.root / "job-output"
        self.shell("previous=$(sha256sum" + build.split("previous=$(sha256sum", 1)[1], GITHUB_OUTPUT=str(out))
        env["PREVIOUS_BINARY_SHA256"] = out.read_text().strip().removeprefix("previous_sha256=")
        report = dict(
            mode="package",
            profile=PROFILE,
            dirty=False,
            commit=env["GITHUB_SHA"],
            previousCommit=env["PORTABLE_BASELINE"],
            previousBinarySha256=env["PREVIOUS_BINARY_SHA256"],
            packageTestsSha256=hashlib.sha256(tests.read_bytes()).hexdigest(),
            stagedFrontendSha256="c" * 64,
            verifiedPublicFiles=23,
            binarySha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
            archiveSha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
        )
        proof = dict(
            commit=report["commit"],
            packageSha256=report["binarySha256"],
            trackedSourceModified=False,
            verifiedWebFiles=24,
            resources=dict(
                commit=report["commit"],
                previousCommit=report["previousCommit"],
                frontendSha256=report["stagedFrontendSha256"],
            ),
        )
        for name in ("component-inventory.json", "notice-review.json"):
            review = dict(
                commit=report["commit"],
                previousCommit=report["previousCommit"],
                packageSha256=report["binarySha256"],
            )
            (dest / name).write_text(json.dumps(review))
        receipt = dest / "candidate.json"
        receipt.write_text(json.dumps(report))
        (release / "evidence.json").write_text(json.dumps(proof))
        self.shell(script, **env)
        for key in (
            "commit",
            "previousCommit",
            "previousBinarySha256",
            "packageTestsSha256",
            "stagedFrontendSha256",
            "verifiedPublicFiles",
            "binarySha256",
            "archiveSha256",
            "dirty",
            "mode",
            "profile",
        ):
            with self.subTest(key=key):
                receipt.write_text(json.dumps(report | {key: "unrelated"}))
                self.shell(script, ok=False, **env)
        receipt.write_text(json.dumps(report))
        for path in (
            archive,
            binary,
            previous,
            tests,
            dest / "component-inventory.json",
            dest / "notice-review.json",
        ):
            with self.subTest(path=path.name):
                contents = path.read_bytes()
                path.write_bytes(b"altered")
                self.shell(script, ok=False, **env)
                path.write_bytes(contents)

    def test_python_setup_uses_a_supported_runner(self):
        # The Python 3.13.5 x64 manifest has no Ubuntu 26.04 build.
        for workflow, count in ((CI, 1), (RELEASE, 2)):
            sections = workflow.split("      - uses: actions/setup-python@")
            self.assertEqual(len(sections) - 1, count)
            for before, setup in zip(sections, sections[1:]):
                runner = before.rsplit("    runs-on: ", 1)[1].splitlines()[0]
                with self.subTest(runner=runner):
                    self.assertIn(runner, ("ubuntu-22.04", "ubuntu-24.04"))
                    self.assertIn("python-version: '3.13.5'", setup.split("\n      - ", 1)[0])
