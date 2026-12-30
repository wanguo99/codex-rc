"""Run one approved stage 09 task in a new private directory. Keep diagnosis separate from the first run."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from types import SimpleNamespace

import candidate_migration as candidate
from batch import ROOT, require
from scripts.build.common import digest, read

TASKS = candidate.TASKS
PAIRS = candidate.PAIRS


def selection(task, focus=None):
    pair, mode = PAIRS[task]
    groups = pair if mode == "auto" else pair[1]
    profiles = list(product(groups, candidate.rollback.ENGINES, ("desktop", "touch")))
    if focus:
        profiles = [p for p in profiles if "-".join(p) == focus]
        require(len(profiles) == 1, "Unexpected browser profile")
    return profiles


def invoke(a, stamp):
    """Only called in a network-isolated process after all four build receipts were checked."""
    require({dev for _, dev in socket.if_nameindex()} == {"lo"}, "Missing isolated network")
    task, number = a.task, a.number
    lab = candidate.adapter(stamp, task)
    folder = a.folder / "attempt"
    args = SimpleNamespace(
        pins=candidate.TOOLS / f"batches/{number}.json",
        batch=number,
        matrix=a.matrix,
        output=folder,
        private=folder,
        browsers=a.browsers,
        groups=list("CD"),
    )
    if task in PAIRS:
        rows = selection(task, a.focus)
        args.groups, args.engines, args.views = [list(dict.fromkeys(col)) for col in zip(*rows)]
        args.manual, args.restart = PAIRS[task][1] == "manual", PAIRS[task][1] == "restart"
    elif task in ("settings", "integrity"):
        args.groups = list("ABCD")
    elif task == "personal":
        args.cases, args.report = lab.CASES, folder / "report.json"
    elif task in ("authority", "offline"):
        return lab.run(a.matrix, folder, number)
    elif task == "extra":
        return lab.run(a.matrix, folder)
    return lab.run(args)


def evidence(task, directory, batch, focus=None):
    """Read only task IDs, counts and receipt digests here. Full semantic review remains separate."""
    if task in PAIRS:
        expected = {"-".join(p) for p in selection(task, focus)}
        path = directory / "results.jsonl"
    elif task in ("settings", "integrity"):
        expected, path = set("ABCD"), directory / "results.json"
    else:
        path = directory / "report.json"
        names = {
            "personal": ("copy", "missing", "corrupt", "future", "occupied", "readonly", "interrupt"),
            "offline": candidate.offline_checks.CASES,
            "extra": candidate.extra.CASES,
            "triggers": candidate.triggers.CASES,
        }
        expected = {f"{g}-{k}" for g in "CD" for k in names[task]} if task in names else set("CD")
    require(path == path.resolve(), "Linked receipt")
    rows = []
    if path.is_file():
        if task in PAIRS:
            for raw in path.read_text().splitlines():
                r = json.loads(raw)
                require(r["batch"] == batch, "Wrong browser batch")
                rows.append(("-".join(r[k] for k in ("restored", "engine", "view")), r))
        else:
            data = read(path)
            require(data["batch"] == batch, "Wrong service batch")
            items = data[
                "groups"
                if task in ("settings", "integrity")
                else "cases"
                if task == "personal"
                else "results"
            ]
            if isinstance(items, dict):
                rows = list(items.items())
            else:
                rows = [
                    (r["group"] if task == "inheritance" else r["group"] + "-" + r["case"], r) for r in items
                ]
    found, seen = {}, set()
    for label, row in rows:
        ok = row["matchesExpectedReads" if task == "integrity" else "passed"]
        require(type(ok) is bool and label in expected and label not in seen, "Invalid or duplicate result")
        seen.add(label)
        if not row.get("incomplete"):
            found[label] = ok
    return dict(
        report=digest(path) if path.exists() else None,
        missing=sorted(expected - found.keys()),
        failed=sorted(k for k, v in found.items() if not v),
        passed=sorted(k for k, v in found.items() if v),
    )


def record(stamp, folder, task, code, parent=None, focus=None):
    data = evidence(task, folder / "attempt", stamp["freeze"]["batch"], focus)
    require(type(code) is int, "Invalid process result")
    complete = not data["missing"] and code == int(bool(data["failed"]))
    return dict(
        source=stamp,
        task=task,
        phase="recheck" if parent else "first",
        first=parent,
        focus=focus,
        exit=code,
        complete=complete,
        outcome=data,
        drivers={
            name: digest(candidate.TOOLS / name)
            for name in ("candidate_migration.py", "candidate_migration_lab.py")
        },
    )


def previous(a, stamp):
    if not a.recheck:
        require(not a.focus, "A first run must cover the complete task")
        return None
    first = a.recheck.absolute()
    path = first / "attempt.json"
    require(path == path.resolve() and not first.is_relative_to(ROOT), "Use a private first attempt")
    data = read(path)
    require(
        candidate.checksum(data) == candidate.checksum(record(stamp, first, a.task, data["exit"])),
        "Wrong or changed first run",
    )
    if a.task in PAIRS:
        require(
            a.focus and a.focus in data["outcome"]["missing"] + data["outcome"]["failed"],
            "Recheck one missing or failing browser input",
        )
    else:
        require(not a.focus, "Browser focus only")
    return digest(path)


def run(a):
    os.umask(0o077)
    stamp = candidate.authorized(a.number)
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use a private unprivileged venv")
    a.matrix = a.matrix.resolve(strict=True)
    a.browsers = a.browsers.resolve(strict=True)
    a.folder = folder = a.folder.absolute()
    private = folder if a.action == "worker" else folder.parent
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, a.matrix, a.browsers, Path(sys.prefix)))
        and private.stat().st_uid == os.geteuid()
        and not private.stat().st_mode & 0o077,
        "Use a private directory outside storage and builds",
    )
    candidate.verify(a.matrix, stamp)
    if a.recheck:
        require(not folder.is_relative_to(a.recheck.resolve()), "Keep the first attempt read-only")
    parent = previous(a, stamp)
    if a.action == "worker":
        return invoke(a, stamp)
    folder.mkdir(mode=0o700)
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    paths = ["/bin", "/usr", "/lib", "/lib64", "/etc", ROOT, a.matrix, a.browsers, Path(sys.prefix)]
    if parent:
        paths.append(a.recheck.absolute())
    for path in paths:
        cmd.extend(["--ro-bind", path, path])
    cmd += ["--tmpfs", "/etc/ssh", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"]
    cmd += [
        "--bind",
        folder,
        folder,
        "--chdir",
        ROOT,
        "--",
        sys.executable,
        "-EsB",
        Path(__file__).resolve(),
        "worker",
        a.number,
        a.matrix,
        folder,
        a.task,
        "--browsers",
        a.browsers,
    ]
    if parent:
        cmd += ["--recheck", a.recheck.absolute()]
    if a.focus:
        cmd += ["--focus", a.focus]
    with (folder / "driver.private").open("xb") as log:
        proc = subprocess.run(
            cmd,
            env=dict(PATH="/usr/bin:/bin", HOME="/tmp", TMPDIR="/tmp", LANG="C.UTF-8"),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    summary = record(stamp, folder, a.task, proc.returncode, parent, a.focus)
    with (folder / "attempt.json").open("x") as out:
        print(json.dumps(summary, sort_keys=True, indent=2), file=out)
    print(
        a.task,
        summary["phase"],
        summary["complete"],
        {k: len(v) for k, v in summary["outcome"].items() if k != "report"},
    )
    return proc.returncode if summary["complete"] else 2


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = p.add_subparsers(dest="action", required=True)
    commands.add_parser("inspect").add_argument("number")
    for name in ("run", "worker"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("number")
        cmd.add_argument("matrix", type=Path)
        cmd.add_argument("folder", type=Path)
        cmd.add_argument("task", choices=TASKS)
        cmd.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
        cmd.add_argument("--recheck", type=Path)
        cmd.add_argument("--focus")
    a = p.parse_args()
    if a.action == "inspect":
        stamp = candidate.inspect(a.number)
        print(json.dumps(stamp, sort_keys=True, indent=2))
        print("Review", candidate.checksum(stamp))
        return 0
    return run(a)


if __name__ == "__main__":
    sys.exit(main())
