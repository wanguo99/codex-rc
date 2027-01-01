"""024 A/B navigation, H064 dispatch clocks and H006 polling on isolated Web assets."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import sys

from batch import FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from fe13_review_results import parse
from navigation_019 import CASES, assess
from paired import CLIENTS
from prepare_matrix import extract
from quota_023 import FIXTURES
import quota_limit_023 as double
from quota_rule_023 import evaluate, rule_exit
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read
from web_lab import run_browser

PINS = ROOT / "integration/batches/024.json"
LOCK = "d63eec4600697ddbd452815a096af46e4384bf15d022c1137f3ec7d4d71cc977"
TEST = "7c4a4cc2920620dfca1c40301699d59e27944de5"
PRODUCT = "952f45a8bbd427c349880fcb5db3833b169d740c"
ENGINES = ("chromium", "firefox", "webkit")
POLICY = {
    "updates": ["--test-name-pattern=INT-104", "tests/workspace/ref024updates.mjs"],
    "poll": ["fe13_review_poll.mjs"],
    "races": ["--test-name-pattern=INT-104", "tests/fe13/update-races.test.mjs"],
}


def scenarios(group, controls=False):
    if controls:
        for case in ("nav-cancel", "nav-body", "nav-fast"):
            for view in ("desktop", "touch"):
                yield group, "firefox", view, case
        return
    for case in ("clients", "double", "reconnect", "nav-disconnect", "nav-cut", "body", "steady"):
        for engine in (
            ENGINES if case == "nav-cut" else ("webkit" if case in ("body", "steady") else "firefox",)
        ):
            for view in ("desktop", "touch"):
                yield group, engine, view, case
    yield group, "chromium", "desktop", "poll"
    for engine in ENGINES:
        yield group, engine, "desktop", "updates"
        if group == "B":
            yield group, engine, "desktop", "races"


def files():
    yield "frontend/fe13_review_poll.mjs", Path(__file__).with_name("fe13_review_poll.mjs").read_bytes()
    yield (
        "frontend/tests/fe13/update-fixture.mjs",
        git(ROOT, "show", TEST + ":rust-frontend/tests/fe13/update-fixture.mjs"),
    )
    yield from double.fixtures().items()


def stage(src, web, target, pins, modules):
    extract(ROOT, pins["main"], src, ("backend",))
    extract(ROOT, TEST, src, ("scripts", "tests"))
    extract(ROOT, web, src / "frontend")
    shutil.copytree(target / "dist", src / "frontend/dist")
    require(
        digest(modules / "package-lock.json") == digest(src / "frontend/package-lock.json"),
        "Wrong dependency lock",
    )
    shutil.copytree(
        modules / "node_modules",
        src / "frontend/node_modules",
        symlinks=True,
        ignore=shutil.ignore_patterns(".vite", ".vite-temp"),
    )
    for name, data in files():
        path = src / name
        path.parent.mkdir(exist_ok=True, parents=True)
        if path.exists():
            require(path.read_bytes() == data, "Fixture collision")
        else:
            path.write_bytes(data)
    (src / "frontend/tests/workspace/ref024updates.mjs").write_bytes(
        git(ROOT, "show", pins["main"] + ":frontend/tests/workspace/service-updates.mjs")
    )


def check_source(src, pins):
    for path, data in files():
        require((src / path).read_bytes() == data, "Changed derived input")
    for path, expected in double.body.FIXTURES.items():
        require(digest(src / path) == expected, "Changed quota test")
    for ext, expected in FIXTURES.items():
        require(
            digest(src / "scripts/frontend_acceptance" / ("fe13_blank_pair." + ext)) == expected,
            "Changed navigation test",
        )
    require(
        (src / "frontend/tests/workspace/ref024updates.mjs").read_bytes()
        == git(ROOT, "show", pins["main"] + ":frontend/tests/workspace/service-updates.mjs"),
        "Changed main test",
    )


def check_page(case, text, code, engine, view, assets):
    if case in POLICY:
        if case == "poll":
            rows = parse("poll", text, code)["samples"]
            return all(row["inFlight"] == row["after"] == [False, True, False] for row in rows)
        return (
            code == 0
            and re.findall(r"^ok (\d+) - .*INT-104", text, re.M) == ["1", "2", "3"]
            and "\n1..3\n" in text
            and "\n# skipped 0\n" in text
        )
    (report,) = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    require(
        all(report[k] == v for k, v in assets.items()) and report["engine"] == engine,
        "Mismatched Web assets or browser",
    )
    require(
        [c["input"] for c in report["checks"]]
        == (
            ["touch" if view == "touch" else "mouse"] * 14 + ["mouse"]
            if case == "clients"
            else ["touch" if view == "touch" else "mouse"] * len(report["checks"])
        ),
        "Unexpected viewport",
    )
    if code or report.get("failed"):
        return False
    checks = [c["id"] for c in report["checks"]]
    if case in CASES:
        return assess(dict(case=case, checks=checks), report)
    if case == "clients":
        return len(checks) == 15 and CLIENTS.issubset(checks) and checks.count("FE3.account.scope") == 2
    events = report["events"]
    if case == "double":
        return checks == ["W20-057.double-cut", "FE3.account.scope"] and not rule_exit(
            evaluate(events, gated=True)
        )
    times = [events[k] for k in ("elapsed", "dispatchInterval", "networkInterval")]
    timing = (
        all(30000 <= ms < 43000 for ms in times)
        if case == "reconnect"
        else all(0 < ms < 12000 for ms in times)
    )
    return (
        timing
        and events["dispatches"] == events["serviceReads"] == 2
        and events["held"] == 1
        and "FE3.account.scope" in checks
    )


def command(case, view):
    if case in POLICY:
        return ["node", "--test-reporter=tap", *POLICY[case]]
    if case in CASES:
        entry, *options = CASES[case].split()
    elif case == "clients":
        entry, options = "fe11_clients_pair", []
    else:
        entry = "quota_limit_023_pair" if case == "double" else "fe13_quota_navigation_pair"
        options = ["--case", "body" if case == "double" else case]
    if view == "touch":
        options.append("--narrow")
    return [sys.executable, "-B", "-W", "error", "scripts/frontend_acceptance/" + entry + ".py", *options]


def run(args):
    require(
        __debug__ and os.geteuid() and sys.prefix != sys.base_prefix and digest(PINS) == LOCK,
        "Use 024 inputs and private non-root Python",
    )
    pins = read_pins(PINS)
    require(
        len({git(ROOT, "rev-parse", v + ":rust-frontend") for v in (TEST, PRODUCT, pins[FE])}) == 1,
        "Changed frontend",
    )
    frozen = context(args.matrix, pins)
    public = read(ROOT / "docs/acceptance/024/matrix.json")
    require(public["batch"] == frozen[0]["batch"] == "607cbdfa3bd34190974181cecfcc5796", "Wrong batch")
    if not args.read:
        require(
            args.deps
            and args.output.is_relative_to(ROOT / ".local")
            and not args.output.is_relative_to(args.matrix),
            "Use private scratch and prepared dependencies",
        )
        args.output.mkdir(mode=0o700)
    assets = {}
    for i, group in enumerate("AB"):
        target, proof = checked_group(args.matrix, frozen, group)
        require(proof == public["groups"][group], "Different candidate")
        src = args.output / group / "src"
        if not args.read:
            tree = (
                git(
                    ROOT,
                    "rev-parse",
                    pins["main"] + ":frontend" if group == "A" else PRODUCT + ":rust-frontend",
                )
                .decode()
                .strip()
            )
            stage(src, tree, target / "frontend", pins, args.deps[i])
        check_source(src, pins)
        require(manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"], "Changed dist")
        assets[group] = tls_files(src / "frontend/dist")

    def attempt(inputs):
        group, engine, view, case = inputs
        name = ".".join(inputs)
        out = args.output / group
        source = out / "src"
        if case in POLICY:
            source /= "frontend"
        result = out / (name + ".json")
        cmd = command(case, view)
        if not args.read:
            code = run_browser(
                source, Path.home() / ".cache/ms-playwright", out, engine, name, cmd
            ).returncode
            result.write_text(json.dumps(dict(code=code, command=cmd)) + "\n")
        row = read(result)
        require(row["command"][1:] == cmd[1:], "Wrong case options")
        ok = check_page(case, (out / (name + ".log")).read_text(), row["code"], engine, view, assets[group])
        print(name, row["code"], "pass" if ok else "review", flush=True)
        return ok

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(attempt, [x for g in "AB" for x in scenarios(g, args.navigation_controls)]))
    return int(not all(outcomes))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--deps", type=Path, nargs=2, metavar=("A", "B"))
    cli.add_argument("--navigation-controls", action="store_true", help="019 navigation without forced cuts")
    cli.add_argument("--read", action="store_true")
    opt = cli.parse_args()
    opt.matrix = opt.matrix.resolve(strict=True)
    opt.output = opt.output.resolve()
    raise SystemExit(run(opt))
