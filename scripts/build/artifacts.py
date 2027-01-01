"""Content-addressed inputs and immutable per-invocation evidence for RC."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager

from .common import digest, key, private, read, require, write


def manifest(root):
    require(root.is_dir() and root == root.resolve(), "Missing or linked resource directory")
    files = {}
    tree = hashlib.sha256()
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        require(not path.is_symlink(), "Linked public asset")
        if path.is_dir():
            continue
        require(path.is_file(), "Unexpected public asset")
        name = path.relative_to(root).as_posix()
        files[name] = digest(path)
        tree.update(name.encode() + b"\0" + bytes.fromhex(files[name]))
    require("index.html" in files and "sw.js" in files, "Incomplete Web application")
    return {"files": files, "sha256": tree.hexdigest()}


def verify_web(folder):
    actual = manifest(folder / "dist")
    require(actual == read(folder / "assets-manifest.json"), "Frontend resource checksum mismatch")
    return actual


def frontend(task):
    folder = task.target / "frontend"
    evidence = task.current(folder / "build-evidence.json")
    require(evidence["frontend"] == task.data["sources"][task.frontend], "Wrong frontend source")
    require(evidence["frontendSha256"] == verify_web(folder)["sha256"], "Wrong frontend artifact")
    return folder


def copy_assets(task, root):
    folder = frontend(task)
    shutil.copytree(folder / "dist", root / "dist")
    require(
        manifest(root / "dist") == read(folder / "assets-manifest.json"), "Frontend changed during assembly"
    )


def output_path(task):
    if not os.environ.get("OUT"):
        return None
    path = Path(os.environ["OUT"])
    if not path.is_absolute():
        path = task.root / path
    require(path == path.resolve() and not path.exists(), "OUT must be a new non-linked directory")
    require(
        not path.is_relative_to(task.root / "output") and not path.is_relative_to(task.root / ".git"),
        "OUT conflicts with Devtool or Git",
    )
    return path


def export(task, folder):
    path = output_path(task)
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "result"
        shutil.copytree(folder, stage)
        subprocess.run(["mv", "-T", "--no-clobber", "--", stage, path], check=True)
        require(not stage.exists(), "Output appeared during export")
    print(f"Output: {path}")


class IncompleteAudit(SystemExit):
    """An explicit audit prerequisite was unavailable. The run must not pass."""

    def __init__(self):
        super().__init__(2)


@contextmanager
def receipt(task):
    """Write fresh records outside Devtool's cleanable latest-task output."""
    directory = private(task.reports)
    record = directory / (task.name + ".json")
    require(not os.path.lexists(record), "Refusing to replace an existing receipt")
    # A process group may exit before Python can handle SIGINT. Never infer success
    # from a previous publication or an empty directory after such a cancellation.
    write(record, task.record(task=task.name, status="incomplete", reason="started"))
    start = time.monotonic()
    fields = {}
    try:
        yield fields
    except BaseException as exc:
        write(
            record,
            task.record(
                task=task.name,
                status="incomplete" if isinstance(exc, IncompleteAudit) else "failed",
                error=type(exc).__name__,
                exitCode=getattr(exc, "returncode", getattr(exc, "code", 1)),
                seconds=round(time.monotonic() - start, 3),
            ),
        )
        raise
    else:
        write(
            record,
            task.record(
                task=task.name, status="verified", seconds=round(time.monotonic() - start, 3), **fields
            ),
        )


def web_key(task, builder):
    web = task.data["sources"][task.frontend]
    return key(
        task.frontend,
        web,
        builder,
        {p: v for p, v in task.data["locks"].items() if p.startswith(task.frontend + "/")},
        {
            p.name: digest(p)
            for p in sorted((task.src / "scripts/build").glob("*.py"))
            if p.stem
            in {
                "artifacts",
                "_container",
                "containers",
                "frontend",
                "dependencies",
                "dependency_checks",
                "common",
                "snapshot",
            }
        },
        digest(task.src / "configs/build/build-baseline.toml"),
    )
