"""Run only archived synthetic Rust fixtures, using the Web pair's verified executable."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from archive_lab import populate, retries
from batch import BE, FE, ROOT, git, read_pins
from evidence import context, checked_group
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require
from service_lab import REVIEWED

RUNNER = Path(__file__).with_name("rust_archive_worker.py").resolve()
FRONT = "05ab68e4d84c279560b83102500e9aedc8f54a3a"


def binding(matrix, checkout, pins, group):
    require(
        group in ("C", "D") and pins[FE] == FRONT and pins[BE] == REVIEWED,
        "Review changed Rust archive sources",
    )
    require(
        checkout == checkout.resolve()
        and not checkout.is_relative_to(ROOT)
        and not checkout.is_relative_to(matrix)
        and (checkout / ".git").is_dir()
        and git(checkout, "rev-parse", "HEAD").decode().strip() == pins[FE]
        and not git(checkout, "branch", "--show-current")
        and not git(checkout, "--no-optional-locks", "status", "--porcelain", "--untracked-files=all"),
        "Use a clean detached FE clone",
    )
    ctx = context(matrix, pins)
    target, proof = checked_group(matrix, ctx, group)
    web = "frontend" if group == "C" else "rust-frontend"
    pages = dict(
        commit=pins[FE],
        main=pins["main"],
        batch=ctx[0]["batch"],
        group="A" if group == "C" else "B",
        web=ctx[0]["sources"][web]["tree"],
        python=ctx[0]["sources"]["backend"]["tree"],
        run=proof["run"],
        sha256=proof["frontendSha256"],
    )
    config = dict(
        pageInputs=pages, group=group, rust=pins[BE], binary=proof["binarySha256"], worker=digest(RUNNER)
    )
    lab = checkout / ".local" / ("integration-" + group + "-" + pages["batch"])
    require(lab.resolve() == lab, "Linked sandbox")
    return lab, config, target


def check(lab, cfg, binary):
    import fe13_lab as source

    pages = cfg["pageInputs"]
    require(json.loads((lab / ".local/binding.json").read_bytes()) == pages, "Mismatched page receipt")
    require(json.loads((lab / ".local/service.json").read_bytes()) == cfg, "Mismatched service receipt")
    require(
        manifest(lab / "frontend/dist")["sha256"] == pages["sha256"] and digest(binary) == cfg["binary"],
        "Service or UI changed",
    )
    info = source.verify(lab)
    require(
        info["group"] == pages["group"]
        and info["checkout"] == pages["commit"]
        and info["tree"] == pages["web"]
        and info["backendTree"] == pages["python"]
        and info["backend"] == pages["main"],
        "Unexpected FE projection",
    )


def execute(lab, binary, browsers, cfg, workers, selection):
    python = Path(sys.executable)
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/usr", "/lib", "/lib64", "/etc", lab, browsers, python.parents[1]):
        cmd.extend(["--ro-bind", p, p])
    with TemporaryDirectory(dir=lab / ".local") as tmp:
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
                tmp,
                "/r",
                "--bind",
                lab / ".local",
                lab / ".local",
                "--ro-bind",
                binary,
                "/codex-rc",
                "--ro-bind",
                RUNNER,
                "/audit.py",
                "--chdir",
                lab,
                "--",
                python,
                "-B",
                "/audit.py",
            ]
        )
        env = dict(
            PATH=str(python.parent) + ":/usr/bin:/bin",
            HOME="/r",
            TMPDIR="/r",
            LANG="C.UTF-8",
            PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
            PYTHONDONTWRITEBYTECODE="1",
            PLAYWRIGHT_BROWSERS_PATH=str(browsers),
        )
        return subprocess.run(
            cmd, env=env, text=True, input=json.dumps(dict(config=cfg, workers=workers, names=selection))
        ).returncode


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("pins", "matrix", "checkout"):
        p.add_argument(key, type=Path)
    p.add_argument("group", choices=("C", "D"))
    p.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    opts = p.add_mutually_exclusive_group()
    opts.add_argument("--prepare", action="store_true")
    opts.add_argument("--jobs-file", type=Path)
    a = p.parse_args()
    os.umask(0o077)
    require(os.geteuid() != 0 and __debug__ and sys.prefix != sys.base_prefix, "Use locked lab environment")
    matrix = a.matrix.resolve(strict=True)
    checkout = a.checkout.resolve(strict=True)
    lab, cfg, target = binding(matrix, checkout, read_pins(a.pins), a.group)
    sys.path.insert(0, str(checkout / "scripts/frontend_acceptance"))
    binary = target / "backend/codex-rc"
    if a.prepare:
        with TemporaryDirectory() as tmp:
            os.environ.clear()
            os.environ.update(PATH="/usr/bin:/bin", HOME=tmp, TMPDIR=tmp, LANG="C.UTF-8")
            populate(
                lab,
                checkout,
                cfg["pageInputs"],
                target / "frontend/dist",
                matrix / ".local/builder/downloads/npm",
            )
            with (lab / ".local/service.json").open("x") as f:
                json.dump(cfg, f, sort_keys=True)
            check(lab, cfg, binary)
        print(a.group, cfg["binary"], cfg["pageInputs"]["sha256"])
        return 0
    check(lab, cfg, binary)
    selection = retries(a.jobs_file)[1::2] if a.jobs_file else []
    try:
        return execute(lab, binary, a.browsers.resolve(strict=True), cfg, a.jobs, selection)
    finally:
        check(lab, cfg, binary)


if __name__ == "__main__":
    sys.exit(main())
