"""Run the same synthetic model catalog through all four private single-file services."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, ROOT, read_pins, require
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.common import digest
from service_lab import BASE08, REFRESH_MAIN, REVIEWED

MODELS = "51a53ce71ed9e69afee3d42e3b2ea8d60117dc484d5eb3392e4ced9f1ad6421e"
VARIANTS = ("normal", "empty", "cycle")
MODEL_WEB = "b302558d2a668e7209625077e6f33e460dc6140b"


def reviewed_sources(pins):
    # The two reviewed snapshots have the same model provider and target helpers.
    # A new service catalog alone does not approve new model fixtures.
    require(
        pins[BE] == REVIEWED or (pins[BE], pins[FE], pins["main"]) == (BASE08, MODEL_WEB, REFRESH_MAIN),
        "Review new fixtures",
    )


def validate(record, group, variant):
    require(group in ("A", "B", "C", "D") and variant in VARIANTS, "Unknown catalog scenario")
    require(
        record.keys() == {"group", "variant", "models"}
        and record["group"] == group
        and record["variant"] == variant
        and record["models"].keys() == {"H065", "H097"},
        "Wrong scenario",
    )
    passed = True
    for row in record["models"].values():
        require(all(type(v) is int for v in row.values()), "Non-numeric model output")
        expected = (
            dict(status=409, native=2) if variant == "cycle" else dict(status=200, native=2, items=2, empty=0)
        )
        if variant == "empty" and row == dict(status=200, native=2, items=3, empty=1):
            passed = False
        else:
            require(row == expected, "Unexpected model projection")
    return passed


def sandbox(src, folder, program, group, variant):
    args = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        args.extend(["--ro-bind", p, p])
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r/home",
        TMPDIR="/r",
        LANG="C.UTF-8",
        CODEX_RC_UPDATE_CHECKS="0",
        PYTHONPATH="/lab/backend:/lab/tests:/lab/scripts:/lab/fe/scripts:/lab/fe/scripts/frontend_acceptance",
        PYTHONDONTWRITEBYTECODE="1",
    )
    with TemporaryDirectory(dir=folder) as scratch:
        (Path(scratch) / "home").mkdir(mode=0o700)
        cmd = [
            *args,
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--ro-bind",
            src,
            "/lab",
            "--ro-bind",
            program,
            "/rc/" + group,
            "--bind",
            scratch,
            "/r",
            "--chdir",
            "/lab",
            "--",
            sys.executable,
            "-B",
            "models_probe.py",
            group,
            variant,
        ]
        job = subprocess.run(cmd, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
    base = folder / (group + "-" + variant)
    base.with_suffix(".err").write_bytes(job.stderr)
    log = base.with_suffix(".out")
    log.write_bytes(job.stdout)
    require(job.returncode == 0, "Incomplete local fixture " + base.name)
    record = json.loads(job.stdout)
    return dict(passed=validate(record, group, variant), digest=digest(log), **record)


def run(a):
    os.umask(0o077)
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use a private lab")
    matrix = a.matrix.resolve(strict=True)
    folder = a.private.absolute()
    require(
        folder == folder.resolve() and not any(folder.is_relative_to(p) for p in (ROOT, matrix, sys.prefix)),
        "Keep private",
    )
    pins = read_pins(a.pins)
    context_info = context(matrix, pins)
    reviewed_sources(pins)
    folder.mkdir(mode=0o700)
    src = folder / "source"
    extract(ROOT, pins["main"], src, ("backend", "tests", "docs/product-inventory"))
    extract(ROOT, pins[BE], src, ("scripts",))
    extract(ROOT, pins[FE], src / "fe", ("scripts",))
    require(digest(src / "scripts/test_rust_models.py") == MODELS, "Different provider")
    probes = {}
    for script in ("rollback_probe.py", "models_probe.py"):
        shutil.copyfile(Path(__file__).with_name(script), src / script)
        probes[script] = digest(src / script)
    groups = {}
    for group in "ABCD":
        target, proof = checked_group(matrix, context_info, group)
        binary = target / "backend/codex-rc"
        items = []
        for variant in VARIANTS:
            row = sandbox(src, folder, binary, group, variant)
            print(group, variant, row["passed"], flush=True)
            items.append(row)
        require(digest(binary) == proof["binarySha256"], "Program changed")
        groups[group] = dict(binary=proof["binarySha256"], run=proof["run"], cases=items)
    with a.output.open("x") as stream:
        report = dict(batch=context_info[0]["batch"], fixture=MODELS, probes=probes, groups=groups)
        print(json.dumps(report, indent=2, sort_keys=True), file=stream)
    return int(any(not r["passed"] for pair in groups.values() for r in pair["cases"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("pins", "matrix", "private", "output"):
        cli.add_argument(key, type=Path)
    sys.exit(run(cli.parse_args()))
