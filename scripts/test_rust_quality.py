"""F24-103. Offline receipt, contract drift and failure-artifact regressions."""

from contextlib import redirect_stdout
from datetime import UTC, datetime
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import rust_quality as quality

COMMIT = "9" * 40
NOW = datetime(2026, 12, 29, tzinfo=UTC)
POLICY = runpy.run_path(str(quality.ROOT / "scripts/audit-dependencies.py"))


class PrivateTest(unittest.TestCase):
    def setUp(self):
        scratch = Path(os.environ["TMPDIR"]).resolve(strict=True)
        self.assertFalse(scratch.is_relative_to("/tmp"))
        private = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)
        self.out = self.root / "out"
        self.out.mkdir()
        self.job = quality.Quality(self.root, self.out, COMMIT)
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))


class ReceiptTests(PrivateTest):
    def setUp(self):
        super().setUp()
        self.file = self.root / "audit.json"
        self.locks = {"python": "1" * 64, "npm": "2" * 64}
        self.runtime = {("pillow", "13.0.0"), ("fixture", "1")}
        self.packages = {"": {}, "node_modules/vue": {}, "node_modules/builder": {"dev": True}}
        self.dep = {"name": "pillow", "version": "13.0.0", "vulns": []}
        self.npm = {
            "auditReportVersion": 2,
            "vulnerabilities": {},
            "metadata": {
                "dependencies": {
                    "total": 2,
                    "dev": 1,
                    "prod": 2,
                    "optional": 0,
                    "peer": 0,
                    "peerOptional": 0,
                },
                "vulnerabilities": dict.fromkeys(("info", "low", "moderate", "high", "critical", "total"), 0),
            },
        }
        self.record = {
            "format": 1,
            "commit": COMMIT,
            "auditedAt": "2026-12-28T10:00:00Z",
            "python": {
                "lockSha256": self.locks["python"],
                "exitCode": 0,
                "report": {"dependencies": [self.dep, {"name": "fixture", "version": "1", "vulns": []}]},
            },
            "npm": {"lockSha256": self.locks["npm"], "exitCode": 0, "omit": ["dev"], "report": self.npm},
        }

    def receipt(self, *, body=None, digest=None, now=NOW):
        body = json.dumps(self.record).encode() if body is None else body
        self.file.write_bytes(body)
        return quality.audit_receipt(
            self.file,
            quality.sha(body) if digest is None else digest,
            COMMIT,
            self.locks,
            POLICY,
            self.runtime,
            self.packages,
            now,
        )

    def test_valid_uses_main_policy_and_production_npm_counts(self):
        result = self.receipt()
        self.assertEqual((result["python"], result["npm"]), ("passed", "passed"))
        self.assertEqual(result["sha256"], quality.sha(self.file.read_bytes()))

    def test_missing_untrusted_wrong_commit_ambiguous_stale_and_future(self):
        self.assertEqual(
            quality.audit_receipt(
                self.file, "", COMMIT, self.locks, POLICY, self.runtime, self.packages, NOW
            )["python"],
            "incomplete",
        )
        for options in [
            {"digest": ""},
            {"digest": "0" * 64},
            {"body": b"malformed"},
            {"body": b'{"format":1,"format":2}'},
            {"body": json.dumps(self.record | {"commit": "a" * 40}).encode()},
            {"body": json.dumps(self.record | {"auditedAt": "2027-01-10T00:00:00Z"}).encode()},
        ]:
            with self.subTest(options=options):
                result = self.receipt(**options)
                self.assertEqual((result["python"], result["npm"]), ("incomplete", "incomplete"))
        self.record["npm"]["lockSha256"] = "0" * 64
        self.assertEqual(self.receipt()["npm"], "incomplete")
        del self.record["python"]["report"]
        self.assertEqual(self.receipt()["python"], "incomplete")
        del self.record["python"]
        self.assertEqual(self.receipt()["python"], "incomplete")

    def test_incomplete_or_contradictory_accepted_digest_is_not_success(self):
        with patch.dict(self.record["python"]["report"], error="unavailable"):
            self.assertEqual(self.receipt()["python"], "failed")
        for change in ({"version": "99"}, {"skip_reason": "offline"}, {"vulns": None}):
            with self.subTest(change=change), patch.dict(self.dep, change):
                self.assertEqual(self.receipt()["python"], "failed")
        self.record["python"]["report"]["dependencies"].pop()
        self.assertEqual(self.receipt()["python"], "failed")
        self.record["npm"]["exitCode"] = False
        self.assertEqual(self.receipt()["npm"], "failed")

    def test_limited_python_exception_rechecked_at_review_time(self):
        finding = {"id": "CVE-2026-137940", "fix_versions": []}
        self.dep["vulns"].append(finding)
        self.assertEqual(self.receipt()["python"], "failed")
        self.record["python"]["exitCode"] = 1
        self.assertEqual(self.receipt()["python"], "passed")
        self.assertIn("::warning::Pillow", self.stdout.getvalue())
        self.assertEqual(self.receipt(now=datetime(2027, 1, 15, tzinfo=UTC))["python"], "failed")
        finding["fix_versions"].append("13.1.0")
        self.assertEqual(self.receipt()["python"], "failed")

    def test_npm_wrong_scope_counts_findings_and_exit_code(self):
        for target, change in (
            (self.record["npm"], {"omit": []}),
            (self.record["npm"], {"exitCode": 1}),
            (self.npm, {"auditReportVersion": 1}),
            (self.npm, {"error": "unavailable"}),
            (self.npm, {"vulnerabilities": {"vue": {}}}),
            (self.npm["metadata"]["dependencies"], {"prod": 0}),
            (self.npm["metadata"]["vulnerabilities"], {"critical": 1}),
        ):
            with self.subTest(change=change), patch.dict(target, change):
                self.assertEqual(self.receipt()["npm"], "failed")


class PipelineTests(PrivateTest):
    def setUp(self):
        super().setUp()
        for directory in ("frontend/src", "frontend/node_modules", "scripts", "docs", "rust"):
            (self.root / directory).mkdir(parents=True)
        for filename in quality.LOCKS.values():
            (self.root / filename).write_text("{}")
        for name in ("frontend/.prettierrc.json", "frontend/tsconfig.json", "scripts/audit-dependencies.py"):
            (self.root / name).write_text("{}")
        for name in quality.CONTRACTS:
            (self.root / name).write_text("expected")
        self.export = self.root / "scripts/export-openapi.py"
        self.export.write_text(
            "from pathlib import Path\n"
            "Path('docs/api-v2.json').write_text('expected')\n"
            "Path('docs/events-v2.json').write_text('expected')\n"
        )
        self.compat = self.root / "scripts/check-api-compat.py"
        self.compat.write_text("import os\nassert os.environ['GIT_DIR'] == '/work/api.git'\n")
        self.generate("expected")

    def generate(self, body):
        command = f"""node -e "require('node:fs').writeFileSync('src/generated-api-v2.ts','{body}')" """
        (self.root / "frontend/package.json").write_text(json.dumps({"scripts": {"api:generate": command}}))

    def test_python_runtime_outside_lock_unpinned_and_wrong_install(self):
        requirements = self.root / "requirements.txt"
        for name in ("requirements-test.txt", "requirements-dev.txt"):
            (self.root / name).write_text("")
        policy = {"locked_versions": lambda: {("fixture", "1")}}
        for line, error in (
            ("fixture==2", "outside lock"),
            ("fixture>=1", "Unpinned"),
            ("fixture==1", "Installed Python version"),
        ):
            with self.subTest(line=line), patch.object(quality.metadata, "version", return_value="2"):
                requirements.write_text(line)
                with self.assertRaisesRegex(ValueError, error):
                    quality.python_inventory(self.root, policy)

    def test_npm_manifest_and_direct_resolution_must_match_lock(self):
        pkg = {"name": "app", "version": "1", "dependencies": {"vue": "1"}, "devDependencies": {}}
        lock = {"lockfileVersion": 3, "packages": {"": pkg, "node_modules/vue": {"version": "1"}}}
        (self.root / "frontend/package.json").write_text(json.dumps(pkg))
        path = self.root / "frontend/package-lock.json"
        path.write_text(json.dumps(lock))
        self.assertEqual(quality.npm_inventory(self.root), lock["packages"])
        with patch.dict(pkg, {"dependencies": {}}):
            path.write_text(json.dumps(lock))
            with self.assertRaisesRegex(ValueError, "lock mismatch"):
                quality.npm_inventory(self.root)
        lock["packages"]["node_modules/vue"]["version"] = "2"
        path.write_text(json.dumps(lock))
        with self.assertRaisesRegex(ValueError, "version mismatch"):
            quality.npm_inventory(self.root)

    def test_clean_contract_regeneration_and_original_bytes_preserved(self):
        self.job.contracts()
        self.assertEqual([x["exitCode"] for x in self.job.steps.values()], [0, 0, 0])
        for name in quality.CONTRACTS:
            self.assertEqual((self.root / name).read_bytes(), b"expected")

    def test_http_or_event_drift_and_missing_generation(self):
        source = self.export.read_text()
        for n, script in enumerate(
            (source.replace("expected", "changed", 1), source.replace("events-v2.json", "other.json"), "pass")
        ):
            with self.subTest(n=n):
                self.export.write_text(script)
                output = self.out / str(n)
                output.mkdir()
                job = quality.Quality(self.root, output, COMMIT)
                job.contracts()
                self.assertEqual(job.steps["openapi"]["exitCode"], 1)
                self.assertNotIn("api-generate", job.steps)
                self.assertEqual((self.root / quality.CONTRACTS[0]).read_text(), "expected")

    def test_compatibility_and_types_each_fail_separately(self):
        self.compat.write_text("raise SystemExit(7)")
        self.generate("stale")
        self.job.contracts()
        self.assertEqual(self.job.steps["api-compat"]["exitCode"], 7)
        self.assertEqual(self.job.steps["api-generate"]["exitCode"], 1)
        self.assertEqual((self.root / quality.CONTRACTS[-1]).read_text(), "expected")

    def test_failure_attachments_are_grouped_and_location_only_for_browser(self):
        for group, filename in quality.ATTACHMENTS.items():
            text = "not ok 2 - fixture 50%\n  location: '/work/src/frontend/tests/ui/case.mjs:9:4'\n"
            if group == "browser":
                text = "ignored diagnostic\nat /work/src/frontend/tests/other.mjs:14:6\n"
            cmd = (sys.executable, "-c", f"print({text!r}, end=''); raise SystemExit(13)")
            self.assertFalse(self.job.run(group, cmd))
            self.assertEqual((self.out / filename).read_text(), text)
            self.assertTrue((self.out / (group + ".failed")).is_file())
            self.assertEqual(self.job.steps[group]["exitCode"], 13)
        output = self.stdout.getvalue()
        self.assertIn("operations - not ok 2 - fixture 50%25", output)
        self.assertIn("workspace-domains - not ok 2", output)
        self.assertIn("file=frontend/tests/ui/case.mjs,line=9,col=4", output)
        self.assertIn("file=frontend/tests/other.mjs,line=14,col=6", output)
        self.assertNotIn("ignored diagnostic", output)
        with self.assertRaises(FileExistsError):
            self.job.run("browser", ("false",))

    def test_timeout_and_unavailable_executable_are_not_passes(self):
        self.assertFalse(
            self.job.run("hang", (sys.executable, "-c", "import signal; signal.pause()"), timeout=0.2)
        )
        self.assertEqual(self.job.steps["hang"]["exitCode"], 124)
        self.assertFalse(self.job.run("absent", (self.root / "missing",)))
        self.assertEqual(self.job.finish(), 1)

    def exercise(self, audits=None, fail=None):
        commands = {}

        def run(name, args, **kwargs):
            commands[name] = args
            self.job.steps[name] = {"exitCode": int(name == fail)}
            return name != fail

        with (
            patch.object(self.job, "run", run),
            patch.object(quality, "python_inventory"),
            patch.object(quality, "npm_inventory"),
            patch.object(
                quality, "audit_receipt", return_value=audits or {"python": "incomplete", "npm": "incomplete"}
            ),
        ):
            self.job.execute()
        status = self.job.finish()
        report = json.loads((self.out / "quality.json").read_bytes())
        return status, report, commands

    def test_missing_receipts_continue_every_offline_job_but_do_not_turn_green(self):
        status, report, commands = self.exercise()
        self.assertEqual((status, report["status"], report["offline"]), (2, "incomplete", "passed"))
        self.assertEqual(set(commands), quality.REQUIRED)
        self.assertEqual(commands["api-generate"], (*quality.NPM, "api:generate"))
        self.assertIn("--offline", commands["npm-ci"])
        self.assertIn("--frozen", commands["cargo-lock"])
        self.assertIn("--terminal", commands["shared-login"])
        self.assertIn("discover", commands["python"])
        web = {args[-1] for args in commands.values() if args[: len(quality.NPM)] == quality.NPM}
        job = (quality.ROOT / "scripts/container-job.sh").read_text()
        main = job.split("for task in ", 1)[1].split("; do", 1)[0].split()
        self.assertTrue(
            set(main)
            | {"typecheck", "quality:types", "test:operations", "test:workspace:domains", "test:browser"}
            <= web
        )
        for args in commands.values():
            self.assertNotIn("audit", args)
            self.assertNotIn("pip_audit", args)
            self.assertNotIn("scripts/container-build-rust.sh", args)

    def test_verified_audit_failure_blocks_work(self):
        code, report, commands = self.exercise({"python": "passed", "npm": "failed"})
        self.assertEqual((code, report["offline"]), (1, "blocked"))
        self.assertEqual(set(commands), {"builder-locks"})

    def test_dependency_failure_precedes_tests(self):
        code, report, commands = self.exercise(fail="npm-ci")
        self.assertEqual((code, report["failed"]), (1, ["npm-ci"]))
        self.assertNotIn("python", commands)

    def test_modified_lock_after_checks_is_rejected(self):
        def change():
            (self.root / "rust/Cargo.lock").write_text("different lock")

        with patch.object(self.job, "offline", change), self.assertRaisesRegex(ValueError, "lock changed"):
            self.exercise()

    def test_a_job_cannot_replace_a_committed_contract_reference(self):
        def change():
            (self.root / quality.CONTRACTS[-1]).write_text("changed")

        with (
            patch.object(self.job, "offline", change),
            self.assertRaisesRegex(ValueError, "Modified reference"),
        ):
            self.exercise()

    def test_failed_build_never_uses_existing_dist(self):
        code, report, commands = self.exercise(fail="build")
        self.assertEqual((code, report["failed"]), (1, ["build"]))
        for name in ("budget", "precompression", "operations", "workspace-domains", "browser"):
            self.assertNotIn(name, commands)
            self.assertIn(name, report["blocked"])

    def test_browser_failure_has_priority_over_missing_receipts(self):
        code, report, commands = self.exercise(fail="operations")
        self.assertEqual((code, report["offline"]), (1, "failed"))
        self.assertIn("workspace-domains", commands)

    def test_complete_report_requires_both_audits_and_all_jobs(self):
        code, report, _ = self.exercise({"python": "passed", "npm": "passed"})
        self.assertEqual((code, report["status"], report["blocked"]), (0, "passed", []))
        with self.assertRaises(FileExistsError):
            self.job.finish()

    def test_rejects_direct_checkout_execution(self):
        with patch.object(quality, "ROOT", self.root), patch.object(sys, "argv", ["quality", COMMIT]):
            with self.assertRaisesRegex(ValueError, "private offline archive"):
                quality.main()

    def test_shell_rejects_checkout_scratch_and_wrong_commit_before_building(self):
        # No Git repository, image or user configuration is needed for either path.
        script = quality.ROOT / "scripts/verify-rust-quality.sh"
        for scratch, error in (
            (quality.ROOT, "scratch parent outside"),
            (self.root, "must use the same HEAD"),
        ):
            with self.subTest(scratch=scratch):
                result = subprocess.run(
                    (
                        "bash",
                        "-c",
                        """git() { printf '%040d\\n' 1; }
                        docker() { exit 55; }
                        source "$0" "$1" """,
                        str(script),
                        COMMIT,
                    ),
                    env=os.environ | {"RUST_TMPDIR": str(scratch)},
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn(error, result.stderr)


if __name__ == "__main__":
    unittest.main()
