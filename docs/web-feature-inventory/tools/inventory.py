"""Rebuild and verify the Web inventory against the immutable product commit."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import venv

from contracts import TOOLS, require
from snapshot import check_area, prepare


def invoke(*args, cwd=None, **options):
    subprocess.run(list(map(str, args)), cwd=cwd, check=True, **options)


def node(lab, tool, **options):
    invoke("node", TOOLS / (tool + ".mjs"), lab, **options)


def setup(lab, offline=False):
    work = lab / "run"
    args = ["npm", "ci", "--prefix", "frontend", "--no-audit", "--no-fund"]
    if offline:
        args.append("--offline")
    invoke(*args, cwd=work)
    node(lab, "scan")
    invoke("npm", "--prefix", "frontend", "run", "build", cwd=work)
    venv.EnvBuilder(with_pip=True).create(lab / "venv")
    invoke(
        lab / "venv/bin/python",
        "-B",
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "-q",
        "-r",
        "requirements.lock",
        "-r",
        "requirements-test.txt",
        cwd=work,
    )
    check_area(lab)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "snapshot",
            "setup",
            "scan",
            "observe",
            "capture-observations",
            "compare-observations",
            "test",
            "capture",
            "render",
            "compare",
            "check",
            "replay",
        ],
    )
    parser.add_argument("lab", nargs="?", type=Path)
    parser.add_argument("suites", nargs="*")
    parser.add_argument(
        "--npm-offline", action="store_true", help="Install npm dependencies using the local cache"
    )
    args = parser.parse_args()
    action = args.command
    if action == "snapshot":
        require(not args.suites, "Extra arguments")
        print(prepare(args.lab))
        return
    if not args.lab:
        parser.error("Specify an isolated directory returned by snapshot")
    lab = check_area(args.lab)
    require(not args.suites or action in {"test", "observe"}, "Unexpected suites")
    if action == "setup":
        require(not (lab / "observation-only").exists(), "Use a clean verification area")
        setup(lab, args.npm_offline)
    elif action == "scan":
        node(lab, "scan")
    elif action in ("capture-observations", "compare-observations"):
        from observations import save_or_compare

        node(lab, "scan", stdout=subprocess.DEVNULL)
        save_or_compare(lab, write=action == "capture-observations")
    elif action == "observe":
        require(
            (lab / "observation-only").exists() or not (lab / "coverage").exists(),
            "Keep marked builds separate",
        )
        if not (lab / "observation-only").exists():
            built = lab / "run/frontend/dist"
            if built.exists():
                require(
                    built.resolve() == built and built.is_dir() and not (lab / "unmarked-dist").exists(),
                    built,
                )
                built.rename(lab / "unmarked-dist")
            node(lab, "probe", cwd=lab / "run/frontend")
        invoke("bash", TOOLS / "regress.sh", lab, *args.suites)
        invoke(sys.executable, "-B", TOOLS / "observations.py", lab)
    else:
        require(not (lab / "observation-only").exists(), "Use a clean verification area")
        if action == "test":
            if not args.suites or "cross" in args.suites:
                from crosscheck import perform

                perform(lab)
            requested = [k for k in args.suites if k not in {"cross", "paths", "review"}]
            if not args.suites or requested:
                invoke("bash", TOOLS / "regress.sh", lab, *requested)
            if not args.suites or "paths" in args.suites:
                from paths import perform

                perform(lab)
            if not args.suites or "review" in args.suites:
                from review import perform

                perform(lab)
            if not args.suites or requested or "paths" in args.suites or "review" in args.suites:
                node(lab, "evidence")
            check_area(lab)
        else:
            if action in {"capture", "compare"}:
                node(lab, "evidence", stdout=subprocess.DEVNULL)
            from report import execute

            node(lab, "scan", stdout=subprocess.DEVNULL)
            execute(action, lab)


if __name__ == "__main__":
    main()
