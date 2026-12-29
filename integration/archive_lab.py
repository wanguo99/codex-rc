"""Run the archived FE13 A/B browser jobs on a pinned, already verified matrix build."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, read_pins
from evidence import checked_group, context
from scripts.build.artifacts import manifest
from scripts.build.common import require


def populate(lab, checkout, cfg, dist, cache):
    """Use upstream's own projection and historical index checks. Never rebuild Web in this job."""
    sys.path.insert(0, str(checkout / "scripts/frontend_acceptance"))
    import fe13_lab as source

    require(source.ROOT == checkout, "Wrong FE13 toolkit")
    version = cfg["commit"]
    info = source.inputs(version, "origin" if cfg["group"] == "A" else "rust")
    require(info["backend"] == cfg["main"] and info["group"] == cfg["group"], "Wrong original baseline")
    require(info["tree"] == cfg["web"] and info["backendTree"] == cfg["python"], "Unmatched code")
    lab.mkdir(mode=0o700, parents=True)
    local = lab / ".local"
    local.mkdir()
    source.export(version, lab, (*source.FOLDERS, info["source"]))
    if info["source"] != "frontend":
        (lab / info["source"]).rename(lab / "frontend")
    with TemporaryDirectory(dir=local) as temp:
        source.export(source.BASE, temp, ())
        with (local / "fe13-history.jsonl").open("xb") as out:
            subprocess.run(
                [sys.executable, "-B", "scripts/frontend_acceptance/matrix.py", "--jsonl"],
                cwd=temp,
                env=os.environ | {"PYTHONHASHSEED": "0"},
                stdout=out,
                check=True,
            )
    source.ledger(lab)
    npm = local / "npm"
    shutil.copytree(cache / "_cacache", npm / "_cacache")
    subprocess.run(
        ["npm", "ci", "--prefix", "frontend", "--offline", "--no-audit", "--no-fund", "--cache", npm],
        cwd=lab,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    shutil.copytree(dist, lab / "frontend/dist")
    info.update(source.resources(lab / "frontend/dist"))
    with (lab / "fe13-source.json").open("x") as stream:
        json.dump(info, stream, indent=2, sort_keys=True)
    require(source.verify(lab) == info, "Different archive lab")
    with (local / "binding.json").open("x") as stream:
        json.dump(cfg, stream, indent=2, sort_keys=True)


def isolated(lab, checkout, browsers, config, jobs, selection):
    """Run local-only synthetic services. Make source, browsers and interpreter read-only."""
    local = lab / ".local"
    python = Path(sys.executable)
    prefix = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/usr", "/lib", "/lib64", "/etc", checkout, browsers, python.parents[1]):
        prefix.extend(["--ro-bind", p, p])
    with TemporaryDirectory(dir=local) as temp:
        command = [
            *prefix,
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--bind",
            temp,
            "/r",
            "--bind",
            local,
            local,
            "--chdir",
            checkout,
            "--",
            python,
            "-B",
            "scripts/frontend_acceptance/fe13_replay.py",
            "--lab",
            lab,
            "--commit",
            config["commit"],
            "--jobs",
            str(jobs),
            *selection,
        ]
        env = dict(
            PATH="/usr/bin:/bin",
            HOME="/r",
            TMPDIR="/r",
            LANG="C.UTF-8",
            PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
            PYTHONDONTWRITEBYTECODE="1",
            PLAYWRIGHT_BROWSERS_PATH=str(browsers),
        )
        return subprocess.run(command, env=env, stdin=subprocess.DEVNULL).returncode


def retries(file):
    names = file.read_text().splitlines()
    require(
        bool(names)
        and len(names) == len(set(names)) <= 2556
        and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,99}", s) for s in names),
        "Expected a list of unique FE13 job names",
    )
    return [arg for name in names for arg in ("--job", name)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("checkout", type=Path, help="Private clean detached clone of the frontend pin")
    p.add_argument("group", choices=("A", "B"))
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    p.add_argument("--shard")
    p.add_argument("--jobs-file", type=Path)
    p.add_argument("--limit", type=int)
    p.add_argument("--prepare", action="store_true")
    a = p.parse_args()
    require(not a.jobs_file or not (a.prepare or a.shard or a.limit is not None), "Keep retries explicit")
    os.umask(0o077)
    require(os.geteuid() and __debug__, "Use a non-root test account with assertions")
    pins = read_pins(a.pins)
    checkout = a.checkout.resolve(strict=True)
    matrix = a.matrix.resolve(strict=True)
    require(not checkout.is_relative_to(ROOT) and not checkout.is_relative_to(matrix), "Private clone needed")
    require((checkout / ".git").is_dir(), "Expected independent clone")
    for args, expected in (
        (["rev-parse", "HEAD"], pins[FE]),
        (["status", "--porcelain", "--untracked-files=all"], ""),
        (["branch", "--show-current"], ""),
    ):
        require(
            subprocess.check_output(["git", *args], cwd=checkout).decode().strip() == expected, "Check clone"
        )
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, a.group)
    web = "frontend" if a.group == "A" else "rust-frontend"
    cfg = dict(
        commit=pins[FE],
        main=pins["main"],
        batch=source[0]["batch"],
        group=a.group,
        web=source[0]["sources"][web]["tree"],
        python=source[0]["sources"]["backend"]["tree"],
        run=proof["run"],
        sha256=proof["frontendSha256"],
    )
    lab = checkout / ".local" / ("integration-" + a.group + "-" + cfg["batch"])
    require(lab.resolve() == lab, "Linked lab")
    if a.prepare:
        with TemporaryDirectory() as tmp:
            os.environ.clear()
            os.environ.update(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME=tmp, TMPDIR=tmp)
            populate(lab, checkout, cfg, target / "frontend/dist", matrix / ".local/builder/downloads/npm")
        print(lab.name, cfg["sha256"])
        return 0
    require(json.loads((lab / ".local/binding.json").read_bytes()) == cfg, "Wrong binding")
    selection = []
    if a.jobs_file:
        selection.extend(retries(a.jobs_file))
    if a.shard:
        selection.extend(["--shard", a.shard])
    if a.limit is not None:
        selection.extend(["--limit", str(a.limit)])
    require(manifest(lab / "frontend/dist")["sha256"] == cfg["sha256"], "Web changed")
    return isolated(lab, checkout, a.browsers.resolve(strict=True), cfg, a.jobs, selection)


if __name__ == "__main__":
    sys.exit(main())
