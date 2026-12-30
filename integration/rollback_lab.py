"""Verify a complete pre-import state copy using the original and replacement single-file programs."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, BE, ROOT, read_pins
from evidence import checked_group, context
from paired import ENGINES, summarize
from prepare_matrix import extract
from rollback_results import boundary_detail
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read, require

# Each frozen versions.json binds the batch, all four branches and their input trees.
VERSIONS = {
    # 001
    "dc3b2d55a05ae1e7d5e245beead5f465daf20618": "370120c63fb961f0f02b0ad159c4bf64fd0b1af43ea4765de411a61df2d24a51",
    # 007
    "cae2643a52434faa51f41bb3566dc2fc7e86dab3": "7602e70a7dd2149618a197e5f8a2790a9405abb5701885386b9ea8c0ec209e10",
}
# Identical in both batches. Include the two-device driver and the local orchestration probe.
HELPERS = (
    "fixture_tls rust_cli rust_contract rust_diff rust_diff_python rust_fixture rust_stubs soak_fixture "
    "test_rust_accounts test_rust_admin_cli test_rust_backup_keys test_rust_doctor test_rust_import_personal "
    "test_rust_installed test_rust_key_status test_rust_online_backup test_rust_prepare_upgrade "
    "test_rust_python_import test_rust_restore_reconciliation test_rust_stage_restore test_rust_web_rotation"
).split()
CLIENTS = (
    "fe11_clients_pair.mjs interaction_pair.mjs interaction_pair.py obs03_page.py registry_fixture.mjs "
    "runtime_pair.py runtime_pair_targets.py single_target.py"
).split()
FIXTURES = (
    "probe.py",
    "tests/test_registry_vault.py",
    "fe/frontend/tests/fixture-browser.mjs",
    *("scripts/" + name + ".py" for name in HELPERS),
    *("fe/scripts/frontend_acceptance/" + name for name in CLIENTS),
)
FIXTURE_SHA = "80b885062fc8fce398d9c85c70e842ef1e7e18f273ca62ed6846d44ffb40060c"


def review(matrix, pins):
    path = matrix / "versions.json"
    require(digest(path) == VERSIONS.get(pins[BE]), "Review import and reconciliation first")
    expected = {name: row["commit"] for name, row in read(path)["branches"].items()}
    require(pins == expected, "Recovery pins differ from frozen batch")


def check_fixtures(source):
    rows = "".join(name + " " + digest(source / name) + "\n" for name in sorted(FIXTURES))
    require(sha256(rows.encode()).hexdigest() == FIXTURE_SHA, "Review changed recovery fixtures")


def select_pair(groups, manual, restart):
    pair = "AC" if groups[0] in "AC" else "BD"
    require(set(groups) <= set(pair), "Separate Web builds")
    require(not (manual and restart), "Separate manual and restart trials")
    require(not (manual or restart) or list(groups) == [pair[1]], "Reconnect only the imported service")
    return pair


def run(a):
    os.umask(0o077)
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use a private unprivileged Linux venv",
    )
    matrix, path = a.matrix.absolute(), a.output.absolute()
    require(
        path == path.resolve() and not any(path.is_relative_to(p) for p in (ROOT, matrix, sys.prefix)),
        "Use fresh scratch",
    )
    pins = read_pins(a.pins)
    pair = select_pair(a.groups, a.manual, a.restart)
    review(matrix, pins)
    src = context(matrix, pins)
    programs, proofs = {}, {}
    for values in (a.groups, a.views, a.engines):
        require(len(values) == len(set(values)), "Repeated recovery case")
    for group in dict.fromkeys("A" + pair):
        target, proofs[group] = checked_group(matrix, src, group)
        programs[group] = target / "backend/codex-rc"
    require(proofs[pair[0]]["frontendSha256"] == proofs[pair[1]]["frontendSha256"], "Different Web inputs")
    browsers = a.browsers.resolve(strict=True)
    path.mkdir(mode=0o700)
    source = path / "source"
    extract(ROOT, pins["main"], source, ("backend", "tests", "docs/product-inventory"))
    extract(ROOT, pins[BE], source, ("scripts",))
    extract(ROOT, pins[FE], source / "fe", ("scripts",))
    web = source / "fe/frontend"
    extract(ROOT, pins["main"] + ":frontend" if pair == "AC" else pins[FE] + ":rust-frontend", web)
    shutil.copytree(target / "frontend/dist", web / "dist")
    cache = path / "npm"
    shutil.copytree(matrix / ".local/builder/downloads/npm/_cacache", cache / "_cacache")
    subprocess.run(
        ["npm", "ci", "--offline", "--prefix", web, "--cache", cache, "--no-audit", "--no-fund"],
        env=dict(PATH="/usr/bin:/bin", HOME=str(path), TMPDIR=str(path), LANG="C.UTF-8"),
        check=True,
        stdout=subprocess.DEVNULL,
    )
    shutil.copyfile(Path(__file__).with_name("rollback_probe.py"), source / "probe.py")
    check_fixtures(source)
    fixed = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix, browsers):
        fixed += ["--ro-bind", p, p]
    for g, program in programs.items():
        fixed += ["--ro-bind", program, f"/rc/{g}"]
    fixed += [
        "--ro-bind",
        source,
        "/lab",
        "--tmpfs",
        "/etc/ssh",
        "--tmpfs",
        "/tmp",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
    ]
    results = []
    for group in a.groups:
        for engine in a.engines:
            for view in a.views:
                label = f"{group}-{engine}-{view}"
                env = dict(
                    PATH="/usr/bin:/bin",
                    HOME="/r/home",
                    LANG="C.UTF-8",
                    TMPDIR="/r",
                    CODEX_RC_UPDATE_CHECKS="0",
                    PYTHONPATH="/lab/backend:/lab/tests:/lab/scripts:/lab/fe/scripts:/lab/fe/scripts/frontend_acceptance",
                    PLAYWRIGHT_BROWSERS_PATH=str(browsers),
                    PLAYWRIGHT_BROWSER=engine,
                    PYTHONDONTWRITEBYTECODE="1",
                )
                with TemporaryDirectory(dir=path) as scratch:
                    (Path(scratch) / "home").mkdir(mode=0o700)
                    command = [
                        *fixed,
                        "--bind",
                        scratch,
                        "/r",
                        "--chdir",
                        "/lab",
                        "--",
                        sys.executable,
                        "-B",
                        "probe.py",
                        group,
                        view,
                        "manual" if a.manual else ("restart" if a.restart else "auto"),
                    ]
                    proc = subprocess.run(
                        command, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=240
                    )
                if proc.returncode:
                    # No exception text, HTTP payloads or browser output in published receipts.
                    print(label, "failed", flush=True)
                    (path / (label + ".private")).write_bytes(proc.stderr + proc.stdout)
                    results.append(False)
                    continue
                envelopes = [
                    json.loads(line) for line in proc.stdout.splitlines() if line.startswith(b'{"restored":')
                ]
                require(len(envelopes) == 1, "Missing restore proof")
                record = envelopes[0]
                report = record.pop("pair")
                if report.get("failed") == "FE3.account.scope" and "boundary" in report:
                    record["boundary"] = boundary_detail(report["boundary"])
                job = summarize(
                    report,
                    int(bool(report.get("failed"))),
                    engine,
                    group,
                    "clients",
                    proofs[group]["frontendFiles"],
                )
                require(
                    job["assets"]
                    and record["restored"] == group
                    and record["connection"]["manual"] is a.manual
                    and record["connection"]["afterManualRestart"] is a.restart
                    and job["passed"] == (not report.get("failed")),
                    "Pair or restore proof failed",
                )
                for g, binary in programs.items():
                    require(digest(binary) == proofs[g]["binarySha256"], "Binary changed")
                require(manifest(web / "dist")["sha256"] == proofs[group]["frontendSha256"], "Web changed")
                record.update(
                    job,
                    batch=src[0]["batch"],
                    engine=engine,
                    view=view,
                    runs={g: p["run"] for g, p in proofs.items()},
                )
                with (path / "results.jsonl").open("a") as stream:
                    print(json.dumps(record, sort_keys=True), file=stream)
                results.append(job["passed"])
                print(label, "passed" if job["passed"] else "failed", len(job["checks"]), flush=True)
    return int(not all(results))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--manual", action="store_true")
    mode.add_argument("--restart", action="store_true")
    p.add_argument("--groups", choices=list("ABCD"), nargs="+", default=["A", "C"])
    p.add_argument("--engines", choices=ENGINES, nargs="+", default=["chromium"])
    p.add_argument("--views", choices=["desktop", "touch"], nargs="+", default=["desktop"])
    sys.exit(run(p.parse_args()))
