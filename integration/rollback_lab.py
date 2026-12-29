"""Verify a complete pre-import state copy using the original and replacement single-file programs."""

import argparse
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
from scripts.build.artifacts import manifest
from scripts.build.common import require, digest
from service_lab import REVIEWED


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
    require(pins[BE] == REVIEWED, "Review import and reconciliation first")
    src = context(matrix, pins)
    programs, proofs = {}, {}
    for values in (a.groups, a.views, a.engines):
        require(len(values) == len(set(values)), "Repeated recovery case")
    pair = "AC" if a.groups[0] in "AC" else "BD"
    require(set(a.groups) <= set(pair), "Separate Web builds")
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
    require(
        not (a.manual or a.restart) or list(a.groups) == [pair[1]],
        "Manual trial is only for the imported service",
    )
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
                pair = record.pop("pair")
                job = summarize(
                    pair,
                    int(bool(pair.get("failed"))),
                    engine,
                    group,
                    "clients",
                    proofs[group]["frontendFiles"],
                )
                require(
                    job["assets"]
                    and record["restored"] == group
                    and job["passed"] == (not pair.get("failed")),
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
