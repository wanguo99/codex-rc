"""Independent verification jobs. Published inputs are read-only between tasks."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from . import dependencies, rust
from .artifacts import IncompleteAudit, frontend, receipt
from .common import Task, digest, fresh, git, main, private, read, require, write
from .containers import image, run, workspace


def contract(task, work):
    files = ("docs/api-v2.json", "docs/events-v2.json", "frontend/src/generated-api-v2.ts")
    before = {p: digest(work / "src" / p) for p in files}
    dependencies.python(task, work)
    dependencies.npm(task, work)
    run(
        task,
        work,
        """python -B scripts/export-openapi.py
python scripts/check-api-compat.py
npm --prefix frontend run api:generate""",
        label="contract",
    )
    for name, expected in before.items():
        require(digest(work / "src" / name) == expected, "Stale contract: " + name)
    if task.rust:
        run(task, work, "python -B scripts/export-rust-schema.py --check", label="schema")
    write(work / "result/contracts.json", before)


def online(task, work, command):
    if task.offline and os.getenv("RC_ONLINE_AUDIT") != "1":
        print("Live audit required. Allow audit network access with RC_ONLINE_AUDIT=1.", file=sys.stderr)
        raise IncompleteAudit()
    # The policy script requires a complete JSON response. A scanner that lost
    # its connection can also fail parsing empty input. Keep this distinct from
    # an actual policy violation and never retry a reported finding.
    network_error = re.compile(
        r"requests\.exceptions\.(?:SSLError|ConnectionError|ReadTimeout|ConnectTimeout):"
        r"|(?:^|\s)(?:EAI_AGAIN|ECONNRESET|ETIMEDOUT|ENOTFOUND)(?:$|\s)",
        re.M,
    )
    output = work / "audit.log"
    scanner = "npm" if command.startswith("npm ") else "pip-audit"
    report = work / "result/audit.json"
    for attempt in range(1, 4):
        output.unlink(missing_ok=True)
        try:
            run(task, work, command + " >/work/audit.log 2>&1", network=True, label="audit")
        except subprocess.CalledProcessError as error:
            if not output.is_file() or output.is_symlink():
                raise
            log = output.read_text(errors="replace")
            unavailable = network_error.search(log) and (
                "JSONDecodeError:" in log if scanner == "pip-audit" else "vulnerabilities" not in log
            )
            if not unavailable:
                write(report, dict(scanner=scanner, attempts=attempt, status="failed"))
                print(log, file=sys.stderr)
                raise
            print(f"{scanner} could not reach its registry (attempt {attempt}/3).", file=sys.stderr)
            if attempt == 3:
                write(report, dict(scanner=scanner, attempts=attempt, status="unavailable"))
                raise IncompleteAudit() from error
            time.sleep(attempt * 2)
        else:
            require(output.is_file() and not output.is_symlink(), "Missing audit output")
            print(output.read_text(errors="replace"), flush=True)
            write(report, dict(scanner=scanner, attempts=attempt, status="verified"))
            return


# Only replay these two reviewed test fixes for the original frozen Web checkout.
LEGACY_WEB = "9b68fa976d734ff71ae3ac42d74d9a41b14510c9"
FOCUS_ASSERTIONS = {
    "accessible-controls.mjs": (
        "c9fe944a4dd92ebae364eb4c8e91951a22ab8f190b5340f62ddaaa7ef3909fa9",
        "fe692c2d1191c3db064b91c10f9f589858c6d96dc8d41e827bacc0bd7e5b16f8",
    ),
    "interactions-settings.mjs": (
        "f681028bb9f2b913cba5c36a9eee4b8e37b20f0a82c289f8c4466fc23c9f1227",
        "1663838632d5e2d2b866930f490c0f625fb4351c7ce8de8a73b248e412fae87e",
    ),
}


def accessibility_fixture(task, work):
    """Replay the reviewed assertions in the temporary test copy, never in the Web build."""
    versions = work / "src/versions.json"
    if task.frontend != "frontend" or not versions.is_file():
        return
    if task.data["sources"][task.frontend]["commit"] != LEGACY_WEB:
        return
    revision = read(versions)["framework"]["commit"]
    require(re.fullmatch("[a-f0-9]{40}", revision), "Invalid test fixture revision")
    changed = []
    for name, (legacy, fixed) in FOCUS_ASSERTIONS.items():
        relative = "frontend/tests/workspace/" + name
        fixture = work / "src" / relative
        if not fixture.is_file() or digest(fixture) != legacy:
            continue
        body = git(task.src, "show", revision + ":" + relative)
        require(hashlib.sha256(body).hexdigest() == fixed, "Unexpected accessibility test fixture")
        fixture.write_bytes(body)
        changed.append(dict(path=relative, originalSha256=legacy, testSha256=fixed))
    if changed:
        write(work / "result/accessibility-fixture.json", dict(commit=revision, files=changed))


def web(task, work):
    root = work / "src"
    accessibility_fixture(task, work)
    current = read(root / "frontend/package.json")["scripts"]
    web = "frontend"
    if task.frontend == "rust-frontend" and "test:fe13" in current:
        # FE13 runs its own tests in rust-frontend and replays FE12 in a separate archive.
        web = task.frontend
        (root / "frontend").rename(root / web)
        history = "013b64c14359afa1ff67cc3f2345e66a95a7ade4"
        selected = task.data["sources"][task.frontend]["commit"]
        git(root, "merge-base", "--is-ancestor", history, selected)
    dependencies.python(task, work, tests=True)
    dependencies.npm(task, work, "/work/src/" + web)
    dependencies.browsers(task, work, web)
    if not task.rust:
        online(task, work, "npm --prefix " + web + " audit --omit=dev")
    run(
        task,
        work,
        "bash scripts/build/web-tests.sh",
        label="browser",
        env={"WEB_VARIANT": task.frontend, "BACKEND_VARIANT": task.backend, "RC_TEST_FRONTEND": web},
    )


def server(task, work):
    dependencies.python(task, work, tests=True)
    if not task.rust:
        online(task, work, "python -B scripts/audit-dependencies.py")
    else:
        env = rust.environment(task, "test")
        with rust.target(task) as mounts:
            run(
                task,
                work,
                """cd rust
cargo fmt --check
cargo clippy --frozen --all-targets -- -D warnings
cargo test --frozen""",
                builder=image(task, True),
                mounts=mounts,
                label="cargo-test",
                env=env,
            )
        run(task, work, "python -B scripts/test_rust_quality.py", label="quality")
    run(
        task,
        work,
        """ruff check backend tests scripts
ruff format --check backend tests scripts
python -B -W error -m scripts.build.python_tests""",
        label="python-test",
    )
    if task.rust:
        if path := os.environ.get("RUST_QUALITY_AUDIT"):
            source = Path(path)
            if not source.is_absolute():
                source = task.root / source
            if source.is_file() and source.resolve() == source:
                shutil.copyfile(source, work / "audit.json")
        env["RUST_QUALITY_AUDIT_SHA256"] = os.getenv("RUST_QUALITY_AUDIT_SHA256", "")
        try:
            run(task, work, "python -B scripts/build/audit_receipt.py", label="trusted-audit", env=env)
        except subprocess.CalledProcessError as error:
            if error.returncode == 2 and (work / "result/audit.json").is_file():
                audit = read(work / "result/audit.json")["audit"]
                if "incomplete" in {audit["npm"], audit["python"]}:
                    raise IncompleteAudit() from error
            raise


def integration(task, work):
    folder = task.target / "backend"
    info = task.current(folder / "build-evidence.json")
    web = frontend(task)
    require(
        info["frontendSha256"] == task.current(web / "build-evidence.json")["frontendSha256"]
        and info["backend"] == task.data["sources"][task.backend],
        "Incorrect integration inputs",
    )
    require(not (folder / "codex-rc").is_symlink(), "Linked binary")
    shutil.copyfile(folder / "codex-rc", work / "service")
    (work / "service").chmod(0o500)
    require(digest(work / "service") == info["binarySha256"], "Server changed before integration")
    shutil.copyfile(web / "assets-manifest.json", work / "assets-manifest.json")
    dependencies.python(task, work, tests=True)
    if task.rust:
        command = """PYTHONPATH="$PYTHONPATH:scripts" python -B scripts/build/http_assets.py"""
    else:
        command = """PYTHONPATH="$PYTHONPATH:tests" python -B -W error -m unittest -v \
test_transport.TransportTests.test_dual_client_pending_replay_resolved_and_disconnect \
test_transport.TransportTests.test_windows_proxy_fixed_exec_and_dual_client_pending_replay
python -B scripts/portable-bundle-smoke.py /work/service --assets-manifest /work/assets-manifest.json"""
    run(task, work, command, label="service")
    write(work / "result/integration.json", info)


def save_reports(task, folder):
    directory = private(task.reports / task.name)
    for item in folder.iterdir():
        require(item.is_file() and not item.is_symlink(), "Unexpected test report")
        shutil.copyfile(item, directory / item.name)
        shutil.copyfile(item, task.result / item.name)
        if item.suffix == ".failed" and os.getenv("GITHUB_OUTPUT"):
            require(
                item.stem
                in {
                    "operations",
                    "workspace-domains",
                    "browser",
                    "conversation",
                    "tasks",
                    "task-review",
                    "usage",
                    "delta",
                    "review",
                    "fe13",
                },
                "Unknown CI report",
            )
            with Path(os.environ["GITHUB_OUTPUT"]).open("a") as stream:
                print("failed=" + item.stem, file=stream)
        if item.suffix in {".tap", ".log"} and os.getenv("GITHUB_ACTIONS") == "true":
            require(
                item.name in {"operations.tap", "workspace-domains.tap", "browser.log"}
                or item.suffix == ".tap",
                "Unknown CI attachment",
            )
            shutil.copyfile(item, Path(os.environ["RUNNER_TEMP"]) / item.name)


def verify():
    task = Task().load()
    suite = sys.argv[1]
    require(task.name == "test-" + suite, "Unexpected test task")
    fresh(task.result)
    with receipt(task) as details:
        if suite == "framework":
            subprocess.run(
                ["python3", "-EsB", "-m", "unittest", "discover", "-s", "tests/build", "-v"], check=True
            )
        else:
            with workspace(task) as work:
                if task.rust:
                    rust.stage(task, work)
                else:
                    rust.put_web(task, work)
                if task.frontend == "rust-frontend":
                    auxiliary = work / "src/integration/sources/frontend/scripts"
                    if auxiliary.exists():
                        shutil.copytree(auxiliary, work / "src/scripts", dirs_exist_ok=True)
                try:
                    {"contract": contract, "frontend": web, "backend": server, "integration": integration}[
                        suite
                    ](task, work)
                finally:
                    save_reports(task, work / "result")
            details.update(
                image=image(task),
                frontendSha256=task.current(frontend(task) / "build-evidence.json")["frontendSha256"],
            )
        write(task.result / "report.json", task.record(suite=suite, status="verified", **details))


if __name__ == "__main__":
    main(verify)
