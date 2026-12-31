"""Replay only the failed 018 container checks. Bind the short soak to the same two-source proof."""

import argparse
from pathlib import Path
import shutil

from batch import require
from candidate_controls import bound
from scripts.build.common import digest
import service_018 as service
from verify_matrix import checked

BROWSERS = ("chromium_headless_shell-1254", "ffmpeg-1013")
TASKS = ("update_flows", "update_polling", "update_binding", "platform_package", "soak")


def patch_short_probe(scripts, witness):
    # Both comparisons inside the read-only worker use the stock matrix_package checker.
    path = scripts / "rust_soak.py"
    require(
        digest(path) == "5794ab23ec19e800355760f21db4cc5a609a671ffef88b8aacf437b4462bbbbe", "Review worker"
    )
    call = "build_context(args.binary, args.dist)"
    original = path.read_text()
    require(original.count(call) == 2, "Changed build check")
    path.write_text(
        original.replace(call, f"build_context(args.binary, args.dist, matrix_source={witness!r})")
    )
    launch = scripts / "rust_soak_container.py"
    require(
        digest(launch) == "cd1522425c8cfe6acae6d6f4f9aaa8232b0ec40e4a2a1c3cf429f83824af96c2", "Review mounts"
    )
    marker = '            *mount(args.binary, "/candidate"),'
    mounts = """            *mount(args.binary.with_name("build-evidence.json"), "/build-evidence.json"),
            *mount(args.binary.with_name("package-info.json"), "/package-info.json"),"""
    body = launch.read_text()
    require(body.count(marker) == 1, "Unknown container boundary")
    launch.write_text(body.replace(marker, marker + "\n" + mounts))


def run(args):
    first = checked(args.first / "service.json")
    require(
        first["pair"] == args.pair and set(first["results"]["initialFailures"]) == set(TASKS),
        "Review first failures",
    )
    # The package probe mounts its own evidence using the shared launcher.
    # Apply the soak-only adapter in a separate workspace.
    args.suite = args.suite or TASKS[:-1]
    require("soak" not in args.suite or tuple(args.suite) == ("soak",), "Run soak separately")

    def setup(output, matrix, target, proof, pair, pins, env):
        lab = service.stage(output, matrix, target, proof, pair, pins, env)
        plan = checked(output / "plan.json")
        require(
            all(
                plan[k] == first[k]
                for k in ("batch", "pins", "matrixSource", "binary", "run", "web", "runner")
            ),
            "Not the same first attempt",
        )
        if "soak" in args.suite:
            patch_short_probe(lab / "scripts", plan["matrixSource"])
        else:
            for browser in BROWSERS:
                shutil.copytree(args.browsers / browser, lab / ".local/verify/browser" / browser)
        return lab

    execute = bound(service.execute, stage=setup)
    return bound(service.run, reviewed=bound(service.reviewed, SUITES=TASKS), execute=execute)(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for k in ("matrix", "first", "output"):
        parser.add_argument(k, type=Path)
    parser.add_argument("--pair", required=True, choices=("C", "D"))
    parser.add_argument("--suite", choices=TASKS, action="append")
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
