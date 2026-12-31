"""Run 018 C or D with the original Rust matrix verifier and synthetic loopback fixtures."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from batch import BE, FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_lab import BACKEND_INPUTS, ORIGINAL_INPUTS, package_info
from service_results import attempt, summarize

PINS = ROOT / "integration/batches/018.json"
PIN_SHA = "9991ede4fcd2a1ff8175fb5d91ca54662adff7d3f4a083712e45896936c7ab85"
DRIVER = "d1d50d6065a21b0b23b11753cdd482614d3a50180d5f2d1e0b4aa9e4eb207ddb"
INVENTORY = "8e1e7347c34440738a87baf6ce4a6781f71cebd7"
CONTRACT = "docs/product-inventory/contracts/web.jsonl"
CHECKED = (
    "docs/api-v2.json",
    "docs/events-v2.json",
    CONTRACT,
    "docs/product-inventory/features/F24.jsonl",
    "docs/product-inventory/gaps/tasks.jsonl",
)
EXTRA = ("first_identity", "import_recovery")
SUITES = (
    "package_info",
    *EXTRA,
    "late",
    "terminal_browser",
    "terminal",
    "terminal_input",
    "terminal_observations",
    "terminal_poll",
    "terminal_slots",
    "terminal_transport",
    "management",
    "models",
    "native_identity",
    "account_transition",
    "credential_setup",
    "revocation",
    "recovery_proofs",
    "python_import",
    "live_scope",
    "pending_revisions",
    "order",
    "plan_tool",
    "live_reconnect",
    "catalog_attachment",
    "project_boundary",
)
# The two new backend checks have the exact same CLI as the registered suites. Extend
# only the argparse choices in this child. Keep capture, matrix_package and bwrap intact.
REGISTER = f"""
import sys
sys.path.insert(0, 'scripts')
import rust_regression as driver
for name in {EXTRA!r}:
    if name in driver.SUITES or name in driver.SELF_ISOLATED or name in driver.OPTIONS:
        raise ValueError("Review changed suite registration")
    driver.SUITES.append(name)
driver.main()
"""

VERIFY = """
import sys
from pathlib import Path
sys.path.insert(0, 'scripts')
from rust_matrix import http_contract, read_capture
contract = http_contract()
for name in sys.argv[3:]:
    read_capture(Path(sys.argv[1]) / (name + '.json'), contract, name=name, digest=sys.argv[2])
"""


def reviewed(suites):
    require(digest(PINS) == PIN_SHA, "Review changed 018 pins")
    pins = read_pins(PINS)
    require(suites and len(set(suites)) == len(suites) and set(suites) <= set(SUITES), "Review suite list")
    require(
        sha256(git(ROOT, "show", pins[BE] + ":scripts/rust_regression.py")).hexdigest() == DRIVER,
        "Review changed Rust runner",
    )
    require(
        not git(ROOT, "diff", "--name-only", INVENTORY, pins["main"], "--", *CHECKED),
        "Review changed HTTP inventory",
    )
    web = git(ROOT, "show", pins["main"] + ":" + CONTRACT)
    ids = [json.loads(line)["id"] for line in web.splitlines()]
    require(
        sorted(k for k in ids if k.startswith("H")) == [f"H{i:03d}" for i in range(1, 115)],
        "Review changed HTTP IDs",
    )
    return pins, {k for k in ids if k.startswith("H")}


def stage(output, matrix, target, proof, pair, pins, env):
    lab = output / "lab"
    extract(ROOT, pins[BE], lab, BACKEND_INPUTS)
    if pair == "C":
        extract(ROOT, pins["main"], lab, ORIGINAL_INPUTS)
    else:
        extract(ROOT, pins["main"], lab, tuple(k for k in ORIGINAL_INPUTS if k != "frontend"))
        extract(ROOT, pins[FE] + ":rust-frontend", lab / "frontend")
    shutil.copytree(sys.prefix, lab / ".venv", symlinks=True)
    cache = output / "npm"
    shutil.copytree(matrix / ".local/builder/downloads/npm/_cacache", cache / "_cacache")
    with (output / "install.log").open("xb") as log:
        subprocess.run(
            [
                "npm",
                "ci",
                "--prefix",
                "frontend",
                "--offline",
                "--cache",
                cache,
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
            ],
            cwd=lab,
            env=env,
            check=True,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
    dist = lab / "frontend/dist"
    shutil.copytree(target / "frontend/dist", dist)
    require(manifest(dist)["sha256"] == proof["frontendSha256"], "Wrong staged Web")
    require(digest(lab / "scripts/rust_regression.py") == DRIVER, "Wrong staged runner")
    return lab


def command(lab, target, browsers, output, source, suites):
    cmd = [
        lab / ".venv/bin/python",
        "-IB",
        "-c",
        REGISTER,
        target / "backend/codex-rc",
        "--jobs",
        "1",
        "--frontend",
        lab / "frontend",
        "--browsers",
        browsers,
        "--output",
        output / "captures",
        "--matrix-source",
        *source,
    ]
    for name in suites:
        cmd.extend(("--suite", name))
    return cmd


def interrupted(output, suites, reason):
    """Expose a partial run without interpreting a log file or stale capture as success."""
    result = {}
    captures = output / "captures"
    for name in suites:
        files = {}
        for extension in ("log", "json"):
            path = captures / (name + "." + extension)
            if path.is_file() and not path.is_symlink():
                files[extension] = digest(path)
        result[name] = files
    with (output / "interrupted.json").open("x") as stream:
        print(json.dumps(dict(reason=reason, unverified=result)), file=stream)


def run(args):
    require(
        sys.platform == "linux" and os.geteuid() and __debug__, "Require unprivileged Linux with assertions"
    )
    require(sys.version_info[:2] == (3, 13) and sys.prefix != sys.base_prefix, "Use the locked lab venv")
    os.umask(0o077)
    suites = args.suite or SUITES
    pins, ids = reviewed(suites)
    matrix = args.matrix.absolute()
    browsers = args.browsers.resolve(strict=True)
    output = args.output.absolute()
    require(
        output.resolve() == output
        and output.is_relative_to(ROOT / ".local")
        and not any(output.is_relative_to(path) for path in (matrix, Path(sys.prefix), browsers, "/tmp")),
        "Use private scratch outside all inputs",
    )
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, args.pair)
    info = package_info(target, pins, proof, args.pair)
    build = target / "backend/build-evidence.json"
    witness = [pins[BE], info["webCommit"], digest(build)]
    output.mkdir(mode=0o700)
    plan = dict(
        batch=source[0]["batch"],
        pair=args.pair,
        run=proof["run"],
        pins=pins,
        inventory=INVENTORY,
        matrixSource=witness,
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        runner=DRIVER,
        tool=digest(Path(__file__)),
        suites=suites,
    )
    with (output / "plan.json").open("x") as stream:
        print(json.dumps(plan), file=stream)
    try:
        return execute(matrix, target, proof, output, browsers, plan, source, ids)
    except (Exception, KeyboardInterrupt) as error:
        interrupted(output, suites, type(error).__name__)
        raise


def execute(matrix, target, proof, output, browsers, plan, source, ids):
    pair = plan["pair"]
    suites = plan["suites"]
    witness = plan["matrixSource"]
    build = target / "backend/build-evidence.json"
    env = dict(
        PATH="/usr/bin:/bin",
        HOME=str(output),
        TMPDIR=str(output),
        LANG="C.UTF-8",
        PYTHONDONTWRITEBYTECODE="1",
    )
    lab = stage(output, matrix, target, proof, pair, plan["pins"], env)
    cmd = command(lab, target, browsers, output, witness, suites)
    with (output / "result.log").open("xb") as log:
        status = subprocess.run(
            cmd, env=env, cwd=lab, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT
        ).returncode
    require(
        digest(build) == witness[2]
        and digest(target / "backend/codex-rc") == proof["binarySha256"]
        and manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"]
        and checked_group(matrix, source, pair) == (target, proof),
        "Inputs changed",
    )
    rows, observations = attempt(
        output / "captures", output / "result.log", proof["binarySha256"], ids, suites, INVENTORY
    )
    require(
        list(rows) == list(suites) and status == int(any(r["exit"] for r in rows.values())),
        "Incomplete service run",
    )
    with (output / "verify.log").open("xb") as log:
        subprocess.run(
            [
                lab / ".venv/bin/python",
                "-IB",
                "-c",
                VERIFY,
                output / "captures",
                proof["binarySha256"],
                *observations,
            ],
            env=env,
            cwd=lab,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    report = summarize(ids, suites, [("initial", rows, observations)])
    with (output / "service.json").open("x") as stream:
        print(
            json.dumps(
                dict(plan, log=digest(output / "result.log"), exit=status, results=report),
                separators=(",", ":"),
            ),
            file=stream,
        )
    print(pair, report["attempted"], report["initialFailures"])
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", required=True, choices=("C", "D"))
    parser.add_argument("--suite", action="append", choices=SUITES)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
