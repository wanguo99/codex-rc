"""F24-103. Offline receipt, contract drift and failure-artifact regressions."""

from contextlib import redirect_stdout
from datetime import UTC, datetime
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import call, patch

# Devtool runs this file directly with only backend/ on PYTHONPATH.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import rust_quality as quality
from scripts.build import frontend, testing

COMMIT = "9" * 40
NOW = datetime(2026, 12, 29, tzinfo=UTC)
POLICY = runpy.run_path(str(quality.ROOT / "scripts/audit-dependencies.py"))
CONFIGS = quality.ROOT / "configs/build"
A = "config-origin-backend-origin-frontend"
C = "config-rust-backend-origin-frontend"
WEB_TESTS = quality.ROOT / "scripts/build/web-tests.sh"

# The stock Web suites are common to A and C. Build and generation run in
# separate Devtool jobs. Only C adds both type checks and precompression.
COMMON_WEB = (
    "format:check test:domain test:session-list test:auth-coordinator test:auth-inventory "
    "test:assets test:fixture-assets quality:budget test:auth-baseline test:interaction-performance "
    "test:interaction-latency test:accessibility"
).split()
RUST_WEB = ["typecheck", "quality:types"]
SUITES = ("test:operations", "test:workspace:domains", "test:browser")
NPM_TASKS = ("api:generate", "build", *COMMON_WEB, *RUST_WEB, *SUITES)
LOGIN = ("-W", "error", "scripts/test-shared-login.py", "--terminal")
RECEIPTS = ("-W", "error", "scripts/probe-browser-receipts.py")


def config(name):
    with (CONFIGS / (name + ".toml")).open("rb") as stream:
        return tomllib.load(stream)


def stock_task(root, profile, suite):
    """Resolve A/C settings, then use Devtool's directory-to-variant mapping."""
    base = config(A)
    quality.require(
        base["include"] == "build-baseline.toml"
        and base["parameters"] == {"frontend": "origin", "backend": "origin"}
        and set(base) == {"include", "env", "parameters"},
        "Wrong A selection",
    )
    params, settings = base["parameters"], base["env"]
    pinned = (quality.ROOT / "versions.json").is_file()
    if profile == C:
        overlay = config(C)
        expected = {"include": A + ".toml", "parameters": {"backend": "rust"}}
        if not pinned:
            expected["env"] = {"RC_BACKEND": {"choices": {"rust": "rust"}}}
        quality.require(overlay == expected, "Wrong C selection")
        params.update(overlay["parameters"])
        if "env" in overlay:
            settings["RC_BACKEND"]["choices"].update(overlay["env"]["RC_BACKEND"]["choices"])
    selected = {}
    for key, parameter in (("RC_BACKEND", "backend"), ("RC_FRONTEND", "frontend")):
        quality.require(settings[key]["select"] == parameter, "Wrong profile selector: " + key)
        selected[key] = settings[key]["choices"][params[parameter]]
    backend = "backend" if profile == A else "rust-backend" if pinned else "rust"
    quality.require(selected == {"RC_FRONTEND": "frontend", "RC_BACKEND": backend}, "Wrong A/C inputs")
    output = root / "output" / profile
    with patch.dict(
        os.environ,
        selected,
        clear=True,
        SOURCE_DIR=str(root),
        DEVTOOL_OUTPUT_ROOT=str(output),
        DEVTOOL_CONFIG=str(root / "configs/build" / (profile + ".toml")),
        BUILD_DIR=str(output / "build" / ("test-" + suite)),
        OFFLINE="1",
    ):
        task = testing.Task()
    task.commit, task.run = COMMIT, "fixture"
    task.data = {
        "dirty": False,
        "snapshot": "0" * 64,
        "sources": {key: {"commit": COMMIT} for key in (task.frontend, task.backend)},
    }
    return task


def check_graph(tasks):
    """Require the five reviewed suites and their actual frozen inputs."""
    inputs = ["frontend", "builder-backend"]
    suites = {
        "framework": ["check"],
        "contract": inputs,
        "integration": ["backend"],
        "frontend": ["frontend"],
        "backend": inputs,
    }
    jobs = {
        "check": ([], "snapshot"),
        "builder": (["check"], "images base"),
        "builder-backend": (["builder"], "images backend"),
        "frontend": (["builder"], "frontend"),
        "backend": (inputs, "backend"),
        **{"test-" + name: (deps, "testing " + name) for name, deps in suites.items()},
    }
    release = {"check-package", "check-update", "package", "update"}
    quality.require(set(tasks) == jobs.keys() | {"test", "all"} | release, "Unreviewed Devtool task set")
    for group, deps in (("all", ["backend"]), ("test", ["test-" + name for name in suites])):
        quality.require(tasks[group] == {"dependencies": deps}, "Wrong aggregate: " + group)
    for name, (deps, entry) in jobs.items():
        job = tasks[name]
        prefix = "" if name == "check" else 'cd "$DEVTOOL_OUTPUT_ROOT/build/check/src" && '
        quality.require(job.get("dependencies", []) == deps, "Wrong dependencies: " + name)
        quality.require(
            job.get("source_dir") == "."
            and job.get("build_dir") == name
            and job.get("build") == prefix + "python3 -EsB -m scripts.build." + entry,
            "Wrong Devtool entry: " + name,
        )


def stock_scripts(root):
    # rust.put_web moves the original tree aside when staging a matrix job
    # with the other Web. Never validate that replacement against A/C names.
    web = root / "frontend"
    if (
        root.name == "src"
        and (root / "versions.json").is_file()
        and (root.parent / "unused-frontend").is_dir()
    ):
        web = root.parent / "unused-frontend"
    data = (web / "package.json").read_bytes()
    scripts = json.loads(data, object_pairs_hook=quality.unique_object)["scripts"]
    for name in NPM_TASKS:
        command = scripts.get(name)
        args = shlex.split(command, comments=True) if isinstance(command, str) else []
        if name.startswith("test:"):
            valid = args[:1] == ["node"] and any(p.startswith("tests/") and p.endswith(".mjs") for p in args)
        else:
            valid = len(args) > 1 and args[0] in {"node", "vue-tsc", "prettier", "openapi-typescript"}
        quality.require(valid, "Missing npm script: " + name)
    return scripts


def trace_web(folder, env, source, fail=""):
    """Execute the real Bash branches. Only shell builtins and recording functions are available."""
    quality.require(source.count("\nout=/work/result\n") == 1, "Unknown Web report location")
    # Keep fd 3 independent of the suite pipes and the precompression redirect.
    record = r"""
exec 3>&1 1>&2
trace() { printf '%q ' "$@" >&3; printf '\n' >&3; }
npm() { trace npm "$@"; [[ "$4" != "$FAIL" ]]; }
node() { trace node "$@"; }
python() { trace "browser=$PLAYWRIGHT_BROWSER" "path=$PYTHONPATH" python "$@"; }
tee() { : > "$1"; }
touch() { : > "$1"; }
"""
    command = record + source.replace("\nout=/work/result\n", "\nout=.\n")
    result = subprocess.run(
        [shutil.which("bash"), "--noprofile", "--norc", "-c", command],
        cwd=folder,
        env=dict(
            env,
            PATH="",
            HOME=str(folder),
            TMPDIR=str(folder),
            TMP=str(folder),
            TEMP=str(folder),
            PYTHONPATH="backend",
            PLAYWRIGHT_BROWSER="",
            FAIL=fail,
        ),
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode != int(bool(fail)):
        raise AssertionError(f"Unexpected web-tests exit {result.returncode}: {result.stderr}")
    return [tuple(shlex.split(line)) for line in result.stdout.splitlines()]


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
        self.enterContext(
            patch.dict(
                os.environ,
                PYTHONPATH="backend",
                npm_config_cache=str(self.root / "npm"),
                npm_config_offline="true",
                npm_config_update_notifier="false",
                NODE_DISABLE_COMPILE_CACHE="1",
                RUST_QUALITY_AUDIT="",
                RUST_QUALITY_AUDIT_SHA256="",
            )
        )

    def web_env(self, profile):
        task = stock_task(self.root, profile, "frontend")
        work = self.root / profile
        testing.write(work / "src/frontend/package.json", {"scripts": stock_scripts(quality.ROOT)})
        with (
            patch.object(testing, "dependencies") as deps,
            patch.object(testing, "online") as audit,
            patch.object(testing, "run") as run,
        ):
            testing.web(task, work)
        expected = [call.python(task, work, tests=True), call.npm(task, work, "/work/src/frontend")]
        self.assertEqual(deps.mock_calls, [*expected, call.browsers(task, work, "frontend")])
        if profile == A:
            audit.assert_called_once_with(task, work, "npm --prefix frontend audit --omit=dev")
        else:
            audit.assert_not_called()
        env = run.call_args.kwargs["env"]
        run.assert_called_once_with(task, work, "bash scripts/build/web-tests.sh", label="browser", env=env)
        backend = "backend" if profile == A else "rust-backend"
        self.assertEqual(
            env, dict(WEB_VARIANT="frontend", RC_TEST_FRONTEND="frontend", BACKEND_VARIANT=backend)
        )
        return env

    def checked_web(self, profile, source):
        reports = self.out / profile
        reports.mkdir()
        commands = trace_web(reports, self.web_env(profile), source)
        names = COMMON_WEB + (RUST_WEB if profile == C else [])
        expected = [(*quality.NPM, name) for name in names]
        files = set(quality.ATTACHMENTS.values())
        if profile == C:
            expected.insert(0, ("node", "scripts/build/rust_candidate_assets.mjs", "frontend"))
            files.add("precompression.json")
        expected += [
            (*quality.NPM, "test:operations"),
            ("browser=chromium", "path=backend", "python", "-B", *LOGIN),
            ("browser=", "path=backend:tests", "python", "-B", *RECEIPTS),
            (*quality.NPM, "test:workspace:domains"),
            (*quality.NPM, "test:browser"),
        ]
        self.assertEqual(commands, expected, "Unreviewed Web commands for " + profile)
        self.assertEqual({path.name for path in reports.iterdir()}, files)
        return [args for args in commands if args[: len(quality.NPM)] == quality.NPM]


class DevtoolTests(PrivateTest):
    def test_framework_dispatch_uses_build_tests(self):
        task = stock_task(self.root, A, "framework")
        task.reports = self.out
        with (
            patch.object(sys, "argv", ["testing", "framework"]),
            patch.object(testing, "Task") as constructor,
            patch.object(subprocess, "run") as run,
        ):
            constructor.return_value.load.return_value = task
            testing.verify()
        argv = "python3 -EsB -m unittest discover -s tests/build -v".split()
        run.assert_called_once_with(argv, check=True)

    def test_missing_extra_or_misdirected_tasks_are_rejected(self):
        tasks = config("build-baseline")["tasks"]
        for job, change, reason in (
            (tasks["test"], {"dependencies": tasks["test"]["dependencies"][1:]}, "aggregate"),
            (tasks, {"test-extra": {"dependencies": ["check"]}}, "task set"),
            (tasks["test-integration"], {"dependencies": ["frontend"]}, "dependencies"),
            (tasks["test-backend"], {"dependencies": ["frontend"]}, "dependencies"),
            (tasks["test-frontend"], {"build": tasks["test-backend"]["build"]}, "entry"),
        ):
            with (
                self.subTest(change=change),
                patch.dict(job, change),
                self.assertRaisesRegex(ValueError, reason),
            ):
                check_graph(tasks)

    def test_missing_or_empty_npm_entry_is_rejected(self):
        path = self.root / "frontend/package.json"
        path.parent.mkdir()
        scripts = stock_scripts(quality.ROOT)
        for name, value in (
            ("quality:budget", ""),
            ("test:browser", None),
            ("test:operations", "# removed"),
            ("test:workspace:domains", "node -e '0'"),
            ("build", "true"),
        ):
            with self.subTest(name=name), patch.dict(scripts, {name: value}):
                path.write_text(json.dumps({"scripts": scripts}))
                with self.assertRaisesRegex(ValueError, name):
                    stock_scripts(self.root)

    def test_matrix_staging_uses_the_original_web_manifest(self):
        src = self.root / "src"
        testing.write(src / "versions.json", {})
        testing.write(src / "frontend/package.json", {"scripts": {}})
        scripts = stock_scripts(quality.ROOT)
        testing.write(self.root / "unused-frontend/package.json", {"scripts": scripts})
        self.assertEqual(stock_scripts(src), scripts)

    def test_unreviewed_web_invocations_are_rejected(self):
        source = WEB_TESTS.read_text()
        for profile, changed in (
            (A, source + '\nnpm --prefix "$web" run test:extra\n'),
            (
                C,
                source.replace(
                    "run_suite test:operations operations", "# run_suite test:operations operations"
                ),
            ),
        ):
            with (
                self.subTest(profile=profile),
                self.assertRaisesRegex(AssertionError, "Unreviewed Web commands"),
            ):
                self.checked_web(profile, changed)

    def test_web_failure_stops_at_failed_task_and_retains_attachments(self):
        env = self.web_env(C)
        for name in ("quality:budget", *SUITES):
            with self.subTest(name=name):
                reports = self.out / name
                reports.mkdir()
                commands = trace_web(reports, env, WEB_TESTS.read_text(), fail=name)
                self.assertEqual(commands[-1], (*quality.NPM, name))
                if name in SUITES:
                    group = name.removeprefix("test:").replace(":", "-")
                    self.assertTrue((reports / quality.ATTACHMENTS[group]).is_file())
                    self.assertEqual(list(reports.glob("*.failed")), [reports / (group + ".failed")])

    def test_build_budget_and_independent_service_inputs(self):
        def compile_web(task, work, command, *, env, label):
            self.assertEqual(label, "compile")
            self.assertEqual(env["VITE_CODEX_RC_BUILD"], COMMIT)
            build, budget = map(shlex.split, command.splitlines())
            self.assertEqual(build, [*quality.NPM, "build"])
            tool, path = shlex.split(stock_scripts(quality.ROOT)["quality:budget"])
            self.assertEqual(budget, [tool, "frontend/" + path, ">", "/work/result/budget.txt"])
            dist = work / "src/frontend/dist"
            dist.mkdir()
            for name in ("index.html", "sw.js"):
                (dist / name).write_bytes(b"x")
            checks = {name: {"actual": 2, "max": 3} for name in ("cleanDist", "workspaceWithControllers")}
            (work / "result/budget.txt").write_text(
                json.dumps(checks) + "\nPASS local clean-build size budgets"
            )

        for profile in (A, C):
            with self.subTest(profile=profile):
                task = stock_task(self.root, profile, "integration")
                src, web, backend = task.src / "frontend", task.target / "frontend", task.target / "backend"
                testing.write(src / "package.json", {"version": "1", "scripts": stock_scripts(quality.ROOT)})
                testing.write(src / "package-lock.json", {"packages": {"": {}}})
                with (
                    patch.object(frontend.dependencies, "npm") as install,
                    patch.object(frontend, "run", compile_web),
                ):
                    frontend.generate(task, web)
                    install.assert_called_once()
                assets = frontend.verify_web(web)
                self.assertEqual(testing.read(web / "budget-report.json")["checks"]["cleanDist"]["actual"], 2)
                record = task.record(
                    frontendSha256=assets["sha256"], frontend=task.data["sources"]["frontend"]
                )
                testing.write(web / "build-evidence.json", record)
                binary = b"synthetic service"
                record.update(backend=task.data["sources"][task.backend], binarySha256=quality.sha(binary))
                testing.write(backend / "build-evidence.json", record)
                (backend / "codex-rc").write_bytes(binary)
                work = self.out / profile
                work.mkdir()
                with patch.object(testing.dependencies, "python"), patch.object(testing, "run") as run:
                    testing.integration(task, work)
                    self.assertEqual((work / "service").read_bytes(), binary)
                    self.assertEqual(testing.read(work / "assets-manifest.json"), assets)
                    command = run.call_args.args[2]
                    run.assert_called_once_with(task, work, command, label="service")
                    if profile == C:
                        expected = "PYTHONPATH=$PYTHONPATH:scripts python -B scripts/build/http_assets.py"
                    else:
                        expected = (
                            "PYTHONPATH=$PYTHONPATH:tests python -B -W error -m unittest -v "
                            "test_transport.TransportTests.test_dual_client_pending_replay_resolved_and_disconnect "
                            "test_transport.TransportTests.test_windows_proxy_fixed_exec_and_dual_client_pending_replay\n"
                            "python -B scripts/portable-bundle-smoke.py /work/service "
                            "--assets-manifest /work/assets-manifest.json"
                        )
                    self.assertEqual(
                        list(map(shlex.split, command.splitlines())),
                        list(map(shlex.split, expected.splitlines())),
                    )
                    (backend / "codex-rc").write_bytes(b"changed")
                    with (
                        testing.workspace(task) as retry,
                        self.assertRaisesRegex(ValueError, "Server changed"),
                    ):
                        testing.integration(task, retry)
                    self.assertEqual(run.call_count, 1)

    def test_contract_jobs_generate_types_and_check_rust_schema(self):
        for profile in (A, C):
            task = stock_task(self.root, profile, "contract")
            with (
                self.subTest(profile=profile),
                patch.object(testing, "dependencies") as deps,
                patch.object(testing, "run") as run,
            ):
                for name in quality.CONTRACTS:
                    path = task.src / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"reference")
                with testing.workspace(task) as work:
                    testing.contract(task, work)
                    self.assertEqual(deps.mock_calls, [call.python(task, work), call.npm(task, work)])
                    self.assertEqual(
                        [c.kwargs["label"] for c in run.call_args_list],
                        ["contract", "schema"] if profile == C else ["contract"],
                    )
                    self.assertEqual(
                        [shlex.split(line) for line in run.call_args_list[0].args[2].splitlines()],
                        [
                            ["python", "-B", "scripts/export-openapi.py"],
                            ["python", "scripts/check-api-compat.py"],
                            [*quality.NPM, "api:generate"],
                        ],
                    )
                    if profile == C:
                        self.assertEqual(
                            run.call_args.args[2], "python -B scripts/export-rust-schema.py --check"
                        )

    def test_backend_jobs_keep_live_and_offline_audits_separate(self):
        def record(task, work, command, *, label, **options):
            self.assertFalse(options.get("network"))
            self.assertNotIn(label, commands)
            commands[label] = command.splitlines()
            if label == "trusted-audit":
                testing.write(
                    work / "result/audit.json", {"audit": {"python": "incomplete", "npm": "incomplete"}}
                )
                raise subprocess.CalledProcessError(2, command)

        for profile in (A, C):
            commands = {}
            task = stock_task(self.root, profile, "backend")
            work = self.out / profile
            with (
                self.subTest(profile=profile),
                patch.object(testing.dependencies, "python"),
                patch.object(testing, "online") as audit,
                patch.object(testing, "run", record),
            ):
                if profile == A:
                    testing.server(task, work)
                    audit.assert_called_once_with(task, work, "python -B scripts/audit-dependencies.py")
                    self.assertEqual(list(commands), ["python-test"])
                else:
                    task.data["locks"] = {
                        "rust-backend/Cargo.lock": "lock",
                        "rust-backend/Cargo.toml": "manifest",
                    }
                    testing.write(
                        task.output / "build/builder-backend/image.json", task.record(image="fixture")
                    )
                    with self.assertRaises(testing.IncompleteAudit) as result:
                        testing.server(task, work)
                    self.assertEqual(result.exception.code, 2)
                    audit.assert_not_called()
                    self.assertEqual(
                        list(commands), ["cargo-test", "quality", "python-test", "trusted-audit"]
                    )
                    self.assertEqual(commands["quality"], ["python -B scripts/test_rust_quality.py"])
                    self.assertEqual(
                        commands["cargo-test"],
                        [
                            "cd rust",
                            "cargo fmt --check",
                            "cargo clippy --frozen --all-targets -- -D warnings",
                            "cargo test --frozen",
                        ],
                    )
                    self.assertEqual(commands["trusted-audit"], ["python -B scripts/build/audit_receipt.py"])
                self.assertEqual(
                    commands["python-test"],
                    [
                        "ruff check backend tests scripts",
                        "ruff format --check backend tests scripts",
                        "python -B -W error -m scripts.build.python_tests",
                    ],
                )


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


class PythonRunnerTests(PrivateTest):
    def setUp(self):
        super().setUp()
        self.report = self.out / "python-tests.json"
        # Keep the real verification callback, without launching the other offline jobs.
        with patch.object(self.job, "run") as commands, patch.object(self.job, "contracts"):
            self.job.offline()
        (step,) = (item for item in commands.call_args_list if item.args[0] == "python")
        self.verify = step.kwargs["verify"]
        self.env = step.kwargs["env"]

    def run_modules(self, mode="pass"):
        tests = self.root / "tests"
        tests.mkdir()
        common = """\
import os
from pathlib import Path
import unittest

class Probe(unittest.TestCase):
    def test_process(self):
        Path(__name__ + ".pid").write_text(str(os.getpid()))
"""
        (tests / "test_first.py").write_text(
            common
            + """
    @unittest.skip("synthetic skip")
    def test_skip(self):
        self.fail("skipped test ran")
"""
        )
        (tests / "test_second.py").write_text(
            common
            + """
    def test_check(self):
        self.assertNotEqual(os.environ["MODE"], "fail", "synthetic assertion")
        if os.environ["MODE"] == "subtests":
            for index in range(4):
                with self.subTest(index=index):
                    self.skipTest("synthetic subtest")

def load_tests(loader, suite, pattern):
    # Only discovery supplies a filename pattern. Let a successful worker omit one test.
    if pattern is None and os.environ["MODE"] == "omit":
        return unittest.TestSuite([Probe("test_process")])
    return suite
"""
        )
        # Call the stock parent with a private report path to keep /work/result untouched.
        launcher = """\
from pathlib import Path
import os
from scripts.build.python_tests import run
Path("parent.pid").write_text(str(os.getpid()))
raise SystemExit(run(Path("out/python-tests.json")))
"""
        private = str(self.root)
        env = dict(
            self.env,
            MODE=mode,
            PYTHONPATH=str(quality.ROOT),
            HOME=private,
            TMPDIR=private,
            TMP=private,
            TEMP=private,
            RUST_TMPDIR=private,
        )
        with patch.object(quality, "check_python_report", wraps=quality.check_python_report) as check:
            passed = self.job.run(
                "python",
                (*quality.PYTHON, "-W", "error", "-c", launcher),
                env=env,
                timeout=30,
                verify=self.verify,
            )
        log = (self.out / "python.log").read_text()
        success = mode in ("pass", "subtests")
        self.assertEqual(passed, success, log)
        self.assertEqual(self.job.steps["python"]["exitCode"], int(not success), log)
        if success:
            check.assert_called_once_with(self.report)
        else:
            # The runner must fail on its own before the quality gate checks the receipt.
            check.assert_not_called()
        report = json.loads(self.report.read_bytes())
        modules = {row["module"]: row for row in report["modules"]}
        self.assertCountEqual([row["module"] for row in report["modules"]], ["test_first", "test_second"])
        pids = {int((self.root / (name + ".pid")).read_text()) for name in ("parent", *modules)}
        self.assertEqual(len(pids), 3)
        self.assertEqual((report["discovered"], report["skipped"]), (4, 5 if mode == "subtests" else 1))
        self.assertEqual(report["failed"], [] if success else ["test_second"])
        self.assertEqual((modules["test_first"]["tests"], modules["test_first"]["skipped"]), (2, 1))
        self.assertEqual(
            modules["test_first"]["skippedIdsSha256"], quality.sha(b'["test_first.Probe.test_skip"]')
        )
        return report, modules, log

    def test_check_python_report_accepts_real_workers_and_rejects_inconsistent_receipts(self):
        report, modules, _ = self.run_modules()
        quality.check_python_report(self.report)
        self.assertEqual(report["tests"], 4)
        first = modules["test_first"]
        for row, change in (
            (report, {"discovered": 5}),
            (report, {"skipped": 0}),
            (report, {"failed": ["test_first"]}),
            (first, {"tests": 1}),
            (first, {"module": "test_second"}),
            (first, {"status": False}),
            (first, {"exitCode": 1}),
            (first, {"idsSha256": None}),
            (first, {"skippedIdsSha256": "g" * 64}),
        ):
            with self.subTest(change=change), patch.dict(row, change):
                self.report.write_text(json.dumps(report))
                with self.assertRaises(ValueError):
                    quality.check_python_report(self.report)

        alias = self.out / "alias.json"
        alias.symlink_to(self.report)
        self.report.write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            quality.check_python_report(alias)
        self.report.write_text('{"failed": [], ' + json.dumps(report)[1:])
        with self.assertRaises(ValueError):
            quality.check_python_report(self.report)

    def test_skipped_subtest_ids_are_separate_from_test_starts(self):
        report, modules, _ = self.run_modules("subtests")
        self.assertEqual((report["tests"], report["skipped"]), (4, 5))
        ids = [f"test_second.Probe.test_check (index={i})" for i in range(4)]
        self.assertEqual(modules["test_second"]["skippedIdsSha256"], quality.sha(json.dumps(ids).encode()))

    def test_missing_python_report_rejects_even_a_clean_exit(self):
        with self.assertRaises(ValueError):
            quality.check_python_report(self.report)
        self.assertFalse(self.job.run("python", (*quality.PYTHON, "-c", "pass"), verify=self.verify))
        self.assertEqual(self.job.steps["python"]["exitCode"], 1)

    def test_assertion_failure_propagates_with_all_tests_accounted_for(self):
        report, modules, log = self.run_modules("fail")
        self.assertEqual(report["tests"], 4)
        self.assertEqual(modules["test_second"]["exitCode"], 1)
        self.assertIn("synthetic assertion", log)
        with self.assertRaises(ValueError):
            quality.check_python_report(self.report)

    def test_successful_worker_cannot_omit_a_discovered_test(self):
        report, modules, log = self.run_modules("omit")
        self.assertEqual(report["tests"], 3)
        self.assertEqual(modules["test_second"]["exitCode"], 0)
        self.assertIs(modules["test_second"]["status"], False)
        self.assertIn("test_second: executed tests differ from discovery", log)
        with self.assertRaises(ValueError):
            quality.check_python_report(self.report)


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
            self.assertNotIn(name, commands)
            if name == "python":
                self.assertTrue(callable(kwargs.pop("verify")))
                self.assertEqual(kwargs, {"timeout": 3600, "env": {"BUILD_JOBS": "2"}})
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
        self.assertEqual(
            commands["python"], (*quality.PYTHON, "-W", "error", "-m", "scripts.build.python_tests")
        )
        web = [args for args in commands.values() if args[: len(quality.NPM)] == quality.NPM]
        check_graph(config("build-baseline")["tasks"])
        source = WEB_TESTS.read_text()
        original = self.checked_web(A, source)
        rust = self.checked_web(C, source)
        self.assertCountEqual(rust, original + [(*quality.NPM, name) for name in RUST_WEB])
        self.assertCountEqual(web, [commands["api-generate"], commands["build"], *rust])
        self.assertEqual(commands["build"], (*quality.NPM, "build"))
        self.assertEqual(commands["budget"], (*quality.NPM, "quality:budget"))
        self.assertEqual(
            commands["precompression"], ("node", "scripts/rust_candidate_assets.mjs", "frontend")
        )
        self.assertEqual(commands["shared-login"], (*quality.PYTHON, *LOGIN))
        self.assertEqual(commands["browser-receipts"], (*quality.PYTHON, *RECEIPTS))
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
