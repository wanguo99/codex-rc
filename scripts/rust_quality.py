"""F24-103. Offline build and regression checks for verify-rust-quality.sh."""

import hashlib
from importlib import metadata
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LOCKS = {"python": "requirements.lock", "npm": "frontend/package-lock.json", "rust": "rust/Cargo.lock"}
CONTRACTS = ("docs/api-v2.json", "docs/events-v2.json", "frontend/src/generated-api-v2.ts")
NPM = ("npm", "--prefix", "frontend", "run")
PYTHON = (sys.executable, "-B")
WEB_TASKS = (
    "format:check",
    "typecheck",
    "quality:types",
    "test:domain",
    "test:session-list",
    "test:auth-coordinator",
    "test:auth-inventory",
    "test:assets",
    "test:fixture-assets",
)
BROWSER_TASKS = (
    "test:auth-baseline",
    "test:interaction-performance",
    "test:interaction-latency",
    "test:accessibility",
    "test:operations",
)
ATTACHMENTS = {
    "operations": "operations.tap",
    "workspace-domains": "workspace-domains.tap",
    "browser": "browser.log",
}
REQUIRED = {
    "builder-locks",
    "python-lock",
    "cargo-lock",
    "npm-ci",
    "npm-tree",
    "ruff",
    "ruff-format",
    "python",
    "quality-tests",
    "rust-schema",
    "openapi",
    "api-compat",
    "api-generate",
    "build",
    "budget",
    "precompression",
    "shared-login",
    "browser-receipts",
    "workspace-domains",
    "browser",
    *(task.replace(":", "-") for task in WEB_TASKS),
    *(task.removeprefix("test:") for task in BROWSER_TASKS),
}


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def python_inventory(root, policy):
    # The test cache may have only pip's vendored packaging. Reuse the main
    # marker/canonical-name logic without requiring the network audit CLI.
    # The repository also has a packaging/ directory without an __init__.py.
    # Do not import that namespace before adding the cached implementation.
    if not getattr(find_spec("packaging"), "origin", None):
        import pip

        sys.path.append(str(Path(pip.__file__).parent / "_vendor"))
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    runtime = policy["locked_versions"]()
    require(runtime, "No active Python dependencies")
    wanted = list(runtime)
    for name in ("requirements.txt", "requirements-test.txt", "requirements-dev.txt"):
        for line in (root / name).read_text().splitlines():
            if not line or line.startswith(("#", "-r ")):
                continue
            dep = Requirement(line)
            if dep.marker and not dep.marker.evaluate():
                continue
            (pin,) = dep.specifier
            require(pin.operator == "==", "Unpinned dependency")
            item = (canonicalize_name(dep.name), pin.version)
            if name == "requirements.txt":
                require(item in runtime, "Runtime dependency outside lock")
            # The live scanner is installed by the Devtool test job, outside this offline image.
            if item[0] != "pip-audit":
                wanted.append(item)
    for name, version in wanted:
        require(metadata.version(name) == version, f"Installed Python version mismatch for {name}")
    require(sqlite3.sqlite_version == "3.54.1", "Unexpected SQLite runtime")
    return runtime


def npm_inventory(root):
    web = root / "frontend"
    pkg = json.loads((web / "package.json").read_bytes())
    lock = json.loads((web / "package-lock.json").read_bytes())
    packages = lock["packages"]
    require(lock["lockfileVersion"] == 3 and len(packages) > 1, "Invalid npm lock")
    for key in ("name", "version", "dependencies", "devDependencies"):
        require(packages[""][key] == pkg[key], f"npm lock mismatch for {key}")
    for name, version in (pkg["dependencies"] | pkg["devDependencies"]).items():
        require(packages["node_modules/" + name]["version"] == version, f"npm version mismatch for {name}")
    return packages


def unique_object(pairs):
    item = dict(pairs)
    require(len(item) == len(pairs), "Ambiguous receipt")
    return item


def check_python_report(path):
    """Check the module receipt emitted by the stock discovery and ID reconciliation runner."""
    require(path.is_file() and not path.is_symlink(), "Missing Python module report")
    report = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
    require(isinstance(report, dict) and report.get("failed") == [], "Failed Python modules")
    modules = report.get("modules")
    require(isinstance(modules, list) and modules, "Empty Python module report")
    seen = set()
    tests = skipped = 0
    for row in modules:
        require(isinstance(row, dict), "Invalid Python module record")
        name = row.get("module")
        require(
            isinstance(name, str) and name.strip() and name not in seen, "Invalid or repeated Python module"
        )
        seen.add(name)
        require(
            row.get("status") is True
            and type(row.get("exitCode")) is int
            and row["exitCode"] == 0
            and type(row.get("tests")) is int
            and row["tests"] > 0
            and type(row.get("skipped")) is int
            and row["skipped"] >= 0
            and all(
                isinstance(row.get(key), str) and re.fullmatch("[0-9a-f]{64}", row[key])
                for key in ("idsSha256", "skippedIdsSha256")
            ),
            "Incomplete Python module",
        )
        tests += row["tests"]
        # A skipped subtest has its own ID but does not increase the test count.
        skipped += row["skipped"]
    require(
        all(type(report.get(key)) is int for key in ("tests", "discovered", "skipped"))
        and report["tests"] == report["discovered"] == tests
        and report["skipped"] == skipped,
        "Python discovery totals do not match module results",
    )


def annotate(group, log):
    """Emit only the group, test title and fixture location in CI annotations."""
    failed = None
    with log.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if group != "browser" and line.startswith("not ok "):
                failed = line.strip()[:240].replace("%", "%25")
                print(f"::error::{group} - {failed}")
            if group == "browser" or (failed and "location:" in line):
                location = re.search(r"/frontend/tests/([\w./-]+\.mjs):(\d+)(?::(\d+))?", line, re.ASCII)
                if not location or ".." in location[1] or location[1].startswith("/"):
                    continue
                col = location[3] or "1"
                print(
                    f"::error file=frontend/tests/{location[1]},line={location[2]},col={col}::{group} - {failed or 'Browser regression'}"
                )
                if group == "browser":
                    break
                failed = None


class Quality:
    def __init__(self, root, out, commit):
        self.root = root
        self.out = out
        self.commit = commit
        self.steps = {}
        self.locks = {}

    def run(self, name, args, *, cwd=None, env=None, timeout=900, verify=None):
        log = self.out / ATTACHMENTS.get(name, name + ".log")
        start = time.monotonic()
        with log.open("xb") as stream:
            try:
                proc = subprocess.Popen(
                    args,
                    cwd=cwd or self.root,
                    env=os.environ | (env or {}),
                    stdin=subprocess.DEVNULL,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
                try:
                    code = proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                    code = 124
                if not code and verify:
                    verify()
            except (OSError, ValueError) as exc:
                stream.write(f"\n{type(exc).__name__}: {exc}\n".encode())
                code = 1
        self.steps[name] = {
            "exitCode": code,
            "seconds": round(time.monotonic() - start, 3),
            "log": log.name,
        }
        print(f"{name} exit={code} seconds={self.steps[name]['seconds']}", flush=True)
        if code:
            print(f"::error::{name} failed (exit {code})")
            if name in ATTACHMENTS:
                (self.out / (name + ".failed")).touch(exist_ok=False)
                annotate(name, log)
        return code == 0

    def contracts(self):
        # Keep the archived contracts as independent byte references, even on
        # generator failure. A no-op generator cannot reuse stale output.
        with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as scratch:
            fresh = Path(scratch)
            for name in ("docs", "scripts", "frontend/src"):
                (fresh / name).mkdir(parents=True)
            for name in (
                "scripts/export-openapi.py",
                "scripts/check-api-compat.py",
                "frontend/package.json",
                "frontend/tsconfig.json",
                "frontend/.prettierrc.json",
            ):
                shutil.copyfile(self.root / name, fresh / name)
            (fresh / "frontend/node_modules").symlink_to(self.root / "frontend/node_modules")

            def compare(names):
                for name in names:
                    path, source = fresh / name, self.root / name
                    require(
                        path.resolve() == path
                        and source.resolve() == source
                        and path.is_file()
                        and path.read_bytes() == source.read_bytes(),
                        f"Contract drift in {name}",
                    )

            if not self.run(
                "openapi",
                (*PYTHON, "scripts/export-openapi.py"),
                cwd=fresh,
                verify=lambda: compare(CONTRACTS[:2]),
            ):
                return
            self.run(
                "api-compat",
                (*PYTHON, "scripts/check-api-compat.py"),
                cwd=fresh,
                env={"GIT_DIR": "/work/api.git"},
            )
            self.run("api-generate", (*NPM, "api:generate"), cwd=fresh, verify=lambda: compare(CONTRACTS))

    def offline(self):
        self.run("ruff", ("ruff", "check", "backend", "tests", "scripts"))
        self.run("ruff-format", ("ruff", "format", "--check", "backend", "tests", "scripts"))
        self.run("quality-tests", (*PYTHON, "scripts/test_rust_quality.py"))
        self.run(
            "python",
            (*PYTHON, "-W", "error", "-m", "scripts.build.python_tests"),
            env={"BUILD_JOBS": "2"},
            timeout=3600,
            verify=lambda: check_python_report(self.out / "python-tests.json"),
        )
        self.run("rust-schema", (*PYTHON, "scripts/export-rust-schema.py", "--check"))
        self.contracts()
        for task in WEB_TASKS:
            self.run(task.replace(":", "-"), (*NPM, task))
        if not self.run("build", (*NPM, "build")):
            return
        self.run("budget", (*NPM, "quality:budget"))
        self.run("precompression", ("node", "scripts/rust_candidate_assets.mjs", "frontend"))
        for task in BROWSER_TASKS:
            self.run(task.removeprefix("test:"), (*NPM, task), timeout=3600)
        self.run(
            "shared-login",
            (*PYTHON, "-W", "error", "scripts/test-shared-login.py", "--terminal"),
            env={"PLAYWRIGHT_BROWSER": "chromium"},
        )
        self.run(
            "browser-receipts",
            (*PYTHON, "-W", "error", "scripts/probe-browser-receipts.py"),
            env={"PYTHONPATH": os.environ["PYTHONPATH"] + ":tests"},
        )
        self.run("workspace-domains", (*NPM, "test:workspace:domains"), timeout=7200)
        self.run("browser", (*NPM, "test:browser"), timeout=3600)

    def execute(self):
        self.locks = {kind: sha((self.root / name).read_bytes()) for kind, name in LOCKS.items()}
        references = {name: (self.root / name).read_bytes() for name in CONTRACTS}
        if not self.run("builder-locks", ("sha256sum", "-c", "/opt/rc-locks")):
            return
        policy = runpy.run_path(str(self.root / "scripts/audit-dependencies.py"))
        python_inventory(self.root, policy)
        npm_inventory(self.root)
        for name, cmd in (
            ("python-lock", (*PYTHON, "-m", "pip", "check")),
            (
                "cargo-lock",
                (
                    "cargo",
                    "metadata",
                    "--manifest-path",
                    "rust/Cargo.toml",
                    "--format-version",
                    "1",
                    "--frozen",
                ),
            ),
            ("npm-ci", ("npm", "--prefix", "frontend", "ci", "--offline", "--no-audit", "--no-fund")),
            ("npm-tree", ("npm", "--prefix", "frontend", "ls", "--all", "--offline")),
        ):
            if not self.run(name, cmd):
                return
        self.offline()
        require(
            self.locks == {kind: sha((self.root / name).read_bytes()) for kind, name in LOCKS.items()},
            "Dependency lock changed during quality checks",
        )
        for name, original in references.items():
            path = self.root / name
            require(path.resolve() == path and path.read_bytes() == original, f"Modified reference {name}")

    def finish(self, error=None):
        failures = [key for key, record in self.steps.items() if record["exitCode"]]
        blocked = sorted(REQUIRED - self.steps.keys())
        offline = "failed" if failures or error else "blocked" if blocked else "passed"
        code = int(offline != "passed")
        summary = {
            "commit": self.commit,
            "locks": self.locks,
            "offline": offline,
            "status": "failed" if code else "passed",
            "failed": failures,
            "error": error,
            "blocked": blocked,
            "steps": self.steps,
        }
        with (self.out / "quality.json").open("x", encoding="utf-8") as stream:
            print(json.dumps(summary, indent=2, sort_keys=True), file=stream)
        print(f"Offline checks {offline}, quality gate {summary['status']}", flush=True)
        return code


def main():
    os.umask(0o077)
    require(len(sys.argv) == 2 and re.fullmatch("[0-9a-f]{40}", sys.argv[1]), "Expected a full commit")
    require(
        ROOT == Path.cwd() == Path("/work/src")
        and not (ROOT / ".git").exists()
        and Path("/input/source.tar").is_file()
        and Path("/work/api.git").is_dir(),
        "Use verify-rust-quality.sh in a private offline archive",
    )
    quality = Quality(ROOT, Path("/work/result"), sys.argv[1])
    try:
        quality.execute()
    except (ImportError, KeyError, TypeError, ValueError, OSError, metadata.PackageNotFoundError) as exc:
        print(f"::error::Quality precondition failed ({type(exc).__name__})", flush=True)
        return quality.finish(f"{type(exc).__name__}: {exc}")
    return quality.finish()


if __name__ == "__main__":
    sys.exit(main())
