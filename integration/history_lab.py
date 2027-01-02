"""Isolate FE13's earlier Web tests and added branch assertions from the service archives."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from archive_lab import populate
from batch import FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from paired import ENGINES
from scripts.build.artifacts import manifest
from scripts.build.common import digest

HISTORY = "docs/web-feature-inventory/tests"
LEDGER = "83c6b6f00db62c3a27a66f4dfde7117f82c5dd0f600fbfa18c152cfbd88606d9"


def selections(names, size=12):
    """--match uses substrings. Never schedule a longer name again after its suffix matched."""
    require(
        len(names) == len(set(names)) > 0 and all(re.fullmatch(r"[\w.-]+\.test\.mjs", n) for n in names),
        "Use unique suite filenames",
    )
    roots = [name for name in names if not any(q in name and q != name for q in names)]
    assigned = []
    chunks = []
    for name in sorted(roots, key=lambda n: ("system-update" not in n, n)):
        files = sorted(n for n in names if name in n)
        if (
            not chunks
            or len(chunks[-1]) + len(files) > size
            or ("system-update" not in name and "system-update" in chunks[-1][0])
        ):
            chunks.append([])
        chunks[-1].extend(files)
        assigned.extend(files)
    require(sorted(assigned) == sorted(names), "Overlapping files")
    for chunk in chunks:
        require(sorted(n for n in names if any(q in n for q in chunk)) == sorted(chunk), "Bad selection")
    return chunks


def input_data(pins, matrix, checkout, group):
    require(
        not checkout.is_relative_to(ROOT)
        and not checkout.is_relative_to(matrix)
        and (checkout / ".git").is_dir()
        and git(checkout, "rev-parse", "HEAD").decode().strip() == pins[FE]
        and not git(checkout, "branch", "--show-current")
        and not git(checkout, "status", "--porcelain", "--untracked-files=all"),
        "Use the clean private FE clone",
    )
    src = context(matrix, pins)
    target, proof = checked_group(matrix, src, group)
    version = src[0]
    web = "frontend" if group == "A" else "rust-frontend"
    binding = dict(
        commit=pins[FE],
        main=pins["main"],
        batch=version["batch"],
        group=group,
        web=version["sources"][web]["tree"],
        python=version["sources"]["backend"]["tree"],
        run=proof["run"],
        sha256=proof["frontendSha256"],
    )
    lab = checkout / ".local" / f"history-{group}-{binding['batch']}"
    require(lab.resolve() == lab, "Linked history root")
    return target, lab, binding


def entries(lab, binding):
    rec = lab / ".local"
    require(
        json.loads((rec / "binding.json").read_bytes()) == binding
        and digest(rec / "fe13-history.jsonl") == LEDGER
        and manifest(lab / "frontend/dist")["sha256"] == binding["sha256"],
        "Different Web history lab",
    )
    files = sorted(p.name for p in (lab / HISTORY).rglob("*.test.mjs"))
    require(len(files) == 215, "Review file selection")
    return selections(files)


def plan(batches, requested, label):
    """Keep every file when splitting a red selection. Select substrings together."""
    require(
        requested
        and len(set(requested)) == len(requested)
        and all(1 <= n <= len(batches) for n in requested),
        "Check part list",
    )
    todo = []
    for part in requested:
        files = batches[part - 1]
        if label == "units":
            todo.extend((f"{part}-{i}", chunk) for i, chunk in enumerate(selections(files, 1), 1))
        else:
            todo.append((part, files))
    return todo


def red_parts(lab, engine, batches):
    path = lab / ".local" / f"record-{engine}-first" / "attempts.jsonl"
    first = list(map(json.loads, path.read_bytes().splitlines()))
    require(
        [r["part"] for r in first] == list(range(1, len(batches) + 1))
        and all(r["engine"] == engine and r["status"] in (0, 1) for r in first),
        "Review the entire first selection before repeating",
    )
    return [r["part"] for r in first if r["status"]]


def run(lab, engine, browsers, part, files, out):
    # Each job can write only its own home, cache and new FE13 observation directories.
    with TemporaryDirectory(dir=out) as scratch:
        scratch = Path(scratch)
        (scratch / "home").mkdir(mode=0o700)
        local = scratch / "receipts"
        local.mkdir(mode=0o700)
        cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
        for p in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix, browsers, lab):
            cmd.extend(["--ro-bind", p, p])
        ledger = lab / ".local/fe13-history.jsonl"
        shutil.copyfile(ledger, local / ledger.name)
        cmd.extend(
            [
                "--tmpfs",
                "/etc/ssh",
                "--tmpfs",
                "/tmp",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--bind",
                scratch,
                "/r",
                "--bind",
                local,
                lab / ".local",
                "--chdir",
                lab,
                "--",
                sys.executable,
                "-B",
                "scripts/frontend_acceptance/run_browser.py",
                "--fe13",
                "--suite",
                "history",
                "--conditions",
                "--cases",
                "--jobs",
                "1",
                "--match",
                ",".join(files),
            ]
        )
        env = dict(
            PATH="/usr/bin:/bin",
            HOME="/r/home",
            TMPDIR="/r",
            LANG="C.UTF-8",
            PYTHONDONTWRITEBYTECODE="1",
            PLAYWRIGHT_BROWSER=engine,
            PLAYWRIGHT_BROWSERS_PATH=str(browsers),
        )
        log = out / f"{part}.log"
        with log.open("xb") as stream:
            job = subprocess.run(
                cmd, env=env, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT
            )
        result = list(local.glob("fe-history-*"))
        require(
            len(result) == 1 and result[0].is_dir() and not result[0].is_symlink(), "No unique Web output"
        )
        src = result[0]
        dest = lab / ".local" / src.name
        require(not dest.exists(), "Existing Web receipt")
        src.rename(dest)
        meta = json.loads((dest / "run.json").read_bytes())
        require(
            job.returncode == meta["exitCode"]
            and meta["engine"] == engine
            and meta["match"] == ",".join(files)
            and meta["suite"] == "history"
            and meta["cases"]
            and meta["probes"]
            and sorted(Path(k).name for k in meta["files"]) == sorted(files),
            "Incomplete historical browser run",
        )
        return dict(
            part=part,
            engine=engine,
            run=dest.name,
            status=job.returncode,
            seconds=meta["seconds"],
            files=len(files),
            receipt=digest(dest / "run.json"),
        )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("pins", "matrix", "checkout"):
        cli.add_argument(name, type=Path)
    cli.add_argument("group", choices=("A", "B"))
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--engine", choices=ENGINES)
    cli.add_argument("--label", choices=("first", "repeat", "units"), default="first")
    cli.add_argument("--parts", nargs="+", type=int)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    a = cli.parse_args()
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use a locked private venv")
    os.umask(0o077)
    matrix, checkout = a.matrix.resolve(strict=True), a.checkout.resolve(strict=True)
    target, lab, binding = input_data(read_pins(a.pins), matrix, checkout, a.group)
    if a.prepare:
        with TemporaryDirectory() as tmp:
            os.environ.clear()
            os.environ.update(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME=tmp, TMPDIR=tmp)
            populate(
                lab, checkout, binding, target / "frontend/dist", matrix / ".local/builder/downloads/npm"
            )
        print(a.group, len(entries(lab, binding)), binding["sha256"])
        return 0
    batches = entries(lab, binding)
    requested = list(range(1, len(batches) + 1)) if a.label == "first" else red_parts(lab, a.engine, batches)
    if not requested:
        print(a.group, a.engine, "No failed first selection")
        return 0
    if a.parts:
        require(a.parts == requested[: len(a.parts)], "Use the ordered prefix in a partial lab")
        requested = a.parts
    todo = plan(batches, requested, a.label)
    out = lab / ".local" / ("record-" + a.engine + "-" + a.label)
    out.mkdir(mode=0o700)
    failures = 0
    with (out / "attempts.jsonl").open("x") as results:
        for part, files in todo:
            row = run(lab, a.engine, a.browsers.resolve(strict=True), part, files, out)
            print(json.dumps(row), file=results, flush=True)
            print(
                a.group, a.engine, part, len(batches), row["status"], row["files"], row["seconds"], flush=True
            )
            failures += row["status"] != 0
    entries(lab, binding)
    return int(failures != 0)


if __name__ == "__main__":
    sys.exit(main())
