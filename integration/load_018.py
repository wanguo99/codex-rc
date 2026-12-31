"""Run a bounded, non-release workload against the common Python source or each Rust build."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

from batch import BE, ROOT, read_pins, require
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_018 import PINS, PIN_SHA, package_info, stage
from service_018_retry import patch_short_probe
from verify_matrix import checked

LOAD = dict(
    seconds=600, users=5, threads=100, interval=1.5, slow_target_ms=250, fault_interval=60, restart_every=3
)


def identify(matrix, group):
    require(digest(PINS) == PIN_SHA, "Review 018")
    pins = read_pins(PINS)
    src = context(matrix, pins)
    if group == "python":
        first, second = [checked_group(matrix, src, g) for g in "AB"]
        target, info = first
        jobs = [info["run"], second[1]["run"]]
        witness = None
    else:
        target, info = checked_group(matrix, src, group)
        web = package_info(target, pins, info, group)["webCommit"]
        witness = [pins[BE], web, digest(target / "backend/build-evidence.json")]
        jobs = [info["run"]]
    identity = dict(
        group=group,
        batch=src[0]["batch"],
        runs=jobs,
        pins=pins,
        load=LOAD,
        driver=digest(Path(__file__)),
        matrixSource=witness,
        binary=info["binarySha256"] if witness else None,
        bundle=info["frontendSha256"] if witness else None,
    )
    return identity, target, info


def run(matrix, group, output):
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Private venv required")
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix)
        and not output.is_relative_to(Path(sys.prefix))
        and output.parent.stat().st_mode & 0o077 == 0,
        "Private empty output required",
    )
    os.umask(0o077)
    identity, target, info = identify(matrix, group)
    output.mkdir()
    (output / "inputs.json").write_text(json.dumps(identity))
    env = dict(
        PATH="/usr/bin:/bin",
        HOME=str(output),
        TMPDIR=str(output),
        LANG="C.UTF-8",
        PYTHONDONTWRITEBYTECODE="1",
    )
    pins = identity["pins"]
    report = output / "report.json"
    if group == "python":
        lab = output / "lab"
        extract(ROOT, pins["main"], lab, ("backend", "scripts", "requirements.lock"))
        env["PYTHONPATH"] = str(lab / "backend")
        env["GIT_CEILING_DIRECTORIES"] = str(output)
        cmd = [sys.executable, "-B", "scripts/soak-asgi.py"]
    else:
        lab = stage(output, matrix, target, info, group, pins, env)
        patch_short_probe(lab / "scripts", identity["matrixSource"])
        cmd = [
            lab / ".venv/bin/python",
            "-B",
            "scripts/test_rust_soak.py",
            target / "backend/codex-rc",
            "--dist",
            lab / "frontend/dist",
        ]
    flags = [arg for k, v in LOAD.items() for arg in ("--" + k.replace("_", "-"), str(v))]
    start = monotonic()
    with (output / "work.log").open("xb") as log:
        result = subprocess.run(
            [*cmd, *flags, "--result", report],
            cwd=lab,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            timeout=LOAD["seconds"] + 220,
        )
    duration = monotonic() - start
    stamp = dict(
        exit=result.returncode,
        seconds=duration,
        log=digest(output / "work.log"),
        report=digest(report) if report.exists() else None,
    )
    (output / "exit.json").write_text(json.dumps(stamp))
    require(identify(matrix, group)[0] == identity, "Changed candidate")
    if group != "python":
        require(manifest(lab / "frontend/dist")["sha256"] == identity["bundle"], "Changed dist")
    if result.returncode:
        return result.returncode
    data = checked(report)
    require(
        data["complete"] is True
        and not data["errors"]
        and duration >= data["elapsedSeconds"] >= LOAD["seconds"],
        "Incomplete workload",
    )
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("matrix", type=Path)
    p.add_argument("group", choices=["python", "C", "D"])
    p.add_argument("directory", type=Path)
    a = p.parse_args()
    raise SystemExit(run(a.matrix.resolve(strict=True), a.group, a.directory.absolute()))
