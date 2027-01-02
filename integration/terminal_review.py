"""Strict offline terminal review on verified B and D builds only."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, INT, ROOT, read_pins, require
from engineering import tap
from evidence import checked_group, context
from increment import validate
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from verify_matrix import checked, verify

HERE = Path(__file__).resolve().parent
PINS = {
    FE: "bc0d0f8f1c55007b7058ba116819f177deac218f",
    BE: "cae2643a52434faa51f41bb3566dc2fc7e86dab3",
    "main": "315a1e8b986f4692015035fe19a591ed0c86f46a",
}
BASE = "43bf05076b42063df40865fd1aaa6d0db490c90c"
BATCH = "7f234386af5246a787172b059a2b4fe1"
NEXT_FE = "a0256061903a6db8ed6e66d5c29db73d3b49f4f3"
INCREMENTS = {
    "008": (PINS[FE], BASE, BATCH),
    "009": (NEXT_FE, "bf3c0fc36889bc28b160a6bc9555bed2411bd810", "379405bc89bb4cb18ccf9836a9aca5b5"),
}
SCRIPT = "frontend/tests/fe13/access-terminal.test.mjs"
SCRIPT_SHA = "c07d5a7ea874a2ec9c49c96bfb5d8131db8bf90bba88984a8527c5e8ff318c19"
ENGINES = ("chromium", "firefox", "webkit")
VIEWS = ("desktop", "touch")
PROBE = ("terminal_review_probe.py", "terminal_review_pair.mjs")
MOCK_CASES = {
    68: ("restricted", "epoch", "revoked", "logout"),
    123: ("",),
    159: ("",),
    184: ("",),
    218: ("",),
    264: ("",),
    290: ("active", "ended", "absent", "invalid"),
    322: ("offline", "unmanaged", "epoch", "configuration", "same grant"),
    381: ("epoch", "configuration", "account", "regrant"),
    446: ("close", "restricted", "failed", "ready"),
}


def frozen(number, pins, record):
    require(
        re.fullmatch(r"[0-9]{3}", number)
        and int(number) >= 8
        and pins.get(FE) in (PINS[FE], NEXT_FE)
        and INT in pins
        and pins == PINS | {INT: pins[INT], FE: pins[FE]},
        "Review changed product and test sources before extending coverage",
    )
    require(pins == {k: v["commit"] for k, v in record["branches"].items()}, "Wrong source manifest")
    if number in INCREMENTS:
        require(
            (pins[FE], pins[INT], record["batch"]) == INCREMENTS[number]
            and record.get("kind") == "incremental"
            and set(record["groups"]) == set("BD"),
            "Not the reviewed B/D increment",
        )
    else:
        require(
            record["batch"] not in {item[2] for item in INCREMENTS.values()}
            and "kind" not in record
            and set(record["groups"]) == set("ABCD"),
            "Use a new full matrix for a later candidate",
        )


def inputs(number, matrix):
    require(re.fullmatch(r"[0-9]{3}", number), "Invalid batch")
    pins = read_pins(HERE / f"batches/{number}.json")
    folder = ROOT / "docs/acceptance" / number
    partial = number in INCREMENTS
    file = folder / ("increment.json" if partial else "matrix.json")
    record = checked(file)
    frozen(number, pins, record)
    require(
        not (folder / ("matrix.json" if partial else "increment.json")).exists()
        and digest(folder / "versions.json") == record["versions"],
        "Conflicting or missing published evidence",
    )
    if partial:
        src = context(matrix, pins)
        version, selected, freeze = src
        groups = {g: checked_group(matrix, src, g)[1] for g in "BD"}
        validate(groups, {p.name for p in (matrix / ".local/acceptance").iterdir()})
        local = dict(
            **freeze,
            groups=groups,
            branches=version["branches"],
            sources=selected,
            framework=version["framework"],
            kind="incremental",
        )
    else:
        local = verify(matrix, pins=pins)
    require(local == record, "Private matrix does not reproduce the published build")
    return pins, record, digest(file)


def mock_names(script):
    require(digest(script) == SCRIPT_SHA, "Review new terminal mock first")
    lines = script.read_text().splitlines()
    result = {}
    for line, variants in MOCK_CASES.items():
        title = re.search(r"test\('([^']+)'", lines[line - 1])[1]
        for suffix in variants:
            case = f"{line}" + ("-" + suffix.replace(" ", "-") if suffix else "")
            result[title + suffix] = case
    require(len(result) == 26, "Review terminal mock selection")
    return result


def mock_result(proc, names):
    text = proc.stdout.decode()
    rows = re.findall(r"^(not ok|ok) ([0-9]+) - (.*)$", text, re.M)
    stats = tap(text, failed=proc.returncode == 1)
    require(
        proc.returncode in (0, 1)
        and not proc.stderr
        and stats["tests"] == len(names)
        and stats["cancelled"] == stats["todo"] == stats["skipped"] == 0
        and re.findall(r"^TAP version (.*)$", text, re.M) == ["13"]
        and re.findall(r"^1\.\.(.*)$", text, re.M) == [str(len(names))]
        and re.findall(r"^# Subtest: (.*)$", text, re.M) == list(names)
        and [(int(n), title) for _, n, title in rows] == list(enumerate(names, 1)),
        "Incomplete or altered mock run",
    )
    cases = {names[title]: status == "ok" for status, _, title in rows}
    bad = {}
    for i in stats.get("failedTests", []):
        block = text.split(f"not ok {i} - ", 1)[1].split("\n# Subtest:", 1)[0]
        bad[names[rows[i - 1][2]]] = sorted(
            {int(n) for n in re.findall(r"/access-terminal.test.mjs:(\d{1,3}):\d+", block)}
        )
    return dict(passed=all(cases.values()), counts=stats, cases=cases, failedLines=bad)


STEPS = {
    "switch": (
        "seed",
        "visible",
        "loading",
        "other",
        "discard",
        "reselected",
        "inventory",
        "pending",
        "cancel",
        "settled",
        "verified",
    ),
    "epoch": (
        "seed",
        "visible",
        "loading",
        "offline",
        "cleared",
        "online",
        "discard",
        "reselected",
        "inventory",
        "verified",
    ),
}


def service_result(proc, checksum, condition):
    data = [json.loads(row) for row in proc.stdout.splitlines()]
    result = {}
    if data and "failure" in data[-1]:
        reason = data.pop()
        require(
            proc.returncode == 1 and reason.get("failure") in ("driver", "browser", "timeout"), "Bad failure"
        )
        result = dict(reason=reason["failure"])
        for key in ("nodeLine", "pythonLine"):
            if key in reason:
                require(type(reason[key]) is int and 0 <= reason[key] <= 999, "Bad stack location")
                result[key] = reason[key]
    labels = [row["step"] for row in data]
    require(tuple(labels) == STEPS[condition][: len(data)], "Inconsistent stage order")
    complete = len(labels) == len(STEPS[condition])
    late = None
    for row in data:
        expected = {"step": row["step"]}
        if row["step"] == "discard":
            expected.update(inspectSha256=checksum, terminalSockets=0)
        if row["step"] == "inventory":
            expected.update(inspections=1, matchedScope=True, replacement=True)
        if row["step"] == "settled":
            late = row.get("lateInventoryFrames")
            require(type(late) is int and late in (0, 1), "Unexpected delayed inventory")
            expected.update(lateMessages=0, lateInventoryFrames=late)
        if row["step"] == "verified":
            total = 2 if condition == "switch" else 1
            expected.update(
                inspections=total,
                terminalSockets=total,
                opens=0,
                inputBytes=0,
                ptys=0,
                resumes=0,
                terminalPaneLoads=0,
                changedEpoch=condition == "epoch",
            )
        require(
            json.dumps(row, sort_keys=True) == json.dumps(expected, sort_keys=True), "Bad terminal counters"
        )
    if complete:
        require(not result and not proc.stderr and proc.returncode == (late or 0), "Bad exit")
        if late:
            result["reason"] = "late-inventory"
    else:
        require(proc.returncode, "Unfinished service check")
    return dict(
        passed=complete and not late,
        pageVerified=complete,
        wireQuiet=None if late is None else late == 0,
        stage=labels[-1] if labels else "setup",
        events=data,
        **result,
    )


def sandbox(folder, mounts, command, *, engine="chromium", timeout=120, writable=()):
    prefix = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid", "--new-session"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc"):
        prefix.extend(["--ro-bind", path, path])
    for src, dest in mounts:
        require(src == src.resolve(strict=True), "Unverified mount")
        prefix.extend(["--bind" if dest in writable else "--ro-bind", src, dest])
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        HOME="/r",
        TMPDIR="/r",
        PLAYWRIGHT_BROWSERS_PATH="/browsers",
        PLAYWRIGHT_BROWSER=engine,
        PYTHONPATH="backend:scripts:tests",
        PYTHONDONTWRITEBYTECODE="1",
        CODEX_RC_UPDATE_CHECKS="0",
    )
    with TemporaryDirectory(dir=folder) as scratch:
        prefix.extend(["--tmpfs", "/etc/ssh", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"])
        prefix.extend(["--bind", scratch, "/r", "--chdir", "/app", "--"])
        try:
            return subprocess.run(
                prefix + command, env=env, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL
            )
        except subprocess.TimeoutExpired as exc:
            return subprocess.CompletedProcess([], 124, exc.stdout or b"", exc.stderr or b"")


def project(app, matrix, record, web):
    extract(ROOT, record["branches"][FE]["commit"] + ":rust-frontend", app / "frontend")
    cache = matrix / ".local/builder/downloads/npm/_cacache"
    modules = app / "frontend/node_modules"
    modules.mkdir(mode=0o700)
    local = app.parent / "npm"
    shutil.copytree(cache, local / "_cacache")
    proc = sandbox(
        app.parent,
        [(app, "/app"), (local, "/npm"), (modules, "/app/frontend/node_modules")],
        [
            "npm",
            "ci",
            "--prefix",
            "frontend",
            "--offline",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--cache",
            "/npm",
        ],
        writable=("/npm", "/app/frontend/node_modules"),
    )
    require(not proc.returncode, "Need the pinned offline npm cache")
    shutil.copytree(web, app / "frontend/dist")
    lock = checked(app / "frontend/package-lock.json")["packages"]["node_modules/playwright"]["version"]
    require(checked(app / "frontend/node_modules/playwright/package.json")["version"] == lock, "Playwright")
    require(
        manifest(app / "frontend/dist")["sha256"] == record["groups"]["B"]["frontendSha256"],
        "Changed Web projection",
    )
    return lock


def selected_tools(mode):
    files = (Path(__file__).name,) + (() if mode == "mock" else PROBE)
    return {name: digest(HERE / name) for name in files}


def run(args):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use ordinary isolated venv")
    output = args.output.absolute()
    matrix = args.matrix.resolve(strict=True)
    browsers = args.browsers.resolve(strict=True)
    require(
        output == output.resolve()
        and not any(output.is_relative_to(x) for x in (ROOT, matrix, browsers, Path(sys.prefix))),
        "Use a private fresh output",
    )
    for selected in (args.engines, args.views, args.groups, args.conditions):
        require(len(set(selected)) == len(selected), "Repeated case")
    pins, record, evidence = inputs(args.number, matrix)
    proofs = {g: record["groups"][g] for g in "BD"}
    targets = {g: matrix / "output" / item["profile"] / "target" for g, item in proofs.items()}
    web = targets["B"] / "frontend/dist"
    web_sha = proofs["B"]["frontendSha256"]
    require(web_sha == proofs["D"]["frontendSha256"], "Need one common Web build")
    report = dict(
        number=args.number,
        batch=record["batch"],
        source=record.get("kind", "full"),
        pins=pins,
        evidenceSha256=evidence,
        tools=selected_tools(args.mode),
        webSha256=web_sha,
        groups={g: dict(run=i["run"], binary=i["binarySha256"]) for g, i in proofs.items()},
        scope=args.mode,
        cases=[],
    )
    output.mkdir(mode=0o700)
    with TemporaryDirectory(dir=output) as temp:
        app = Path(temp) / "app"
        report["playwright"] = project(app, matrix, record, web)
        mounts = [(app, "/app"), (browsers, "/browsers")]
        names = mock_names(app / SCRIPT)
        if args.mode == "mock":
            report.update(serviceTested=False, scriptSha256=SCRIPT_SHA)
            jobs = [(None, e, "desktop", "mock") for e in args.engines]
        else:
            extract(ROOT, pins[BE], app, ("scripts",))
            extract(ROOT, pins["main"], app, ("backend", "tests"))
            for name in PROBE:
                dest = app / "scripts" / name
                require(not dest.exists(), "Name collision")
                shutil.copyfile(HERE / name, dest)
            mounts.append((Path(sys.prefix), "/lab-venv"))
            chunks = list((app / "frontend/dist/assets").glob("inspect-*.js"))
            require(len(chunks) == 1, "Expected one lazy inspector")
            report.update(serviceTested=True, inspectSha256=digest(chunks[0]))
            jobs = [
                (g, e, v, c)
                for e in args.engines
                for v in args.views
                for g in args.groups
                for c in args.conditions
            ]
        for group, engine, view, condition in jobs:
            label = f"{group or 'web'}-{engine}-{view}-{condition}"
            if group:
                binary = targets[group] / "backend/codex-rc"
                require(digest(binary) == proofs[group]["binarySha256"], "Service changed")
                spec = mounts + ([(binary, "/service")] if group == "D" else [])
                cmd = [
                    "/lab-venv/bin/python",
                    "-B",
                    "scripts/terminal_review_probe.py",
                    group,
                    engine,
                    view,
                    condition,
                ]
            else:
                spec = mounts
                cmd = ["node", "--test", "--test-concurrency=1", "--test-reporter=tap", SCRIPT]
            proc = sandbox(output, spec, cmd, engine=engine, timeout=120 if group else 240)
            row = dict(
                group=group,
                condition=condition,
                engine=engine,
                view=view,
                exit=proc.returncode,
                stdout=sha256(proc.stdout).hexdigest(),
                stderr=sha256(proc.stderr).hexdigest(),
            )
            try:
                if group:
                    row.update(service_result(proc, report["inspectSha256"], condition))
                else:
                    row.update(mock_result(proc, names))
            except (ValueError, KeyError, TypeError):
                row.update(passed=False, reason="timeout" if proc.returncode == 124 else "incomplete")
            require(row["passed"] == (proc.returncode == 0) or row.get("reason"), "Inconsistent result")
            with (output / (label + ".json")).open("x") as f:
                print(json.dumps(row, sort_keys=True), file=f)
            report["cases"].append(row)
            print(label, row["exit"], row["passed"], row.get("reason", row.get("stage", "")), flush=True)
        require(
            selected_tools(args.mode) == report["tools"]
            and manifest(app / "frontend/dist")["sha256"] == web_sha
            and all(manifest(t / "frontend/dist")["sha256"] == web_sha for t in targets.values())
            and all(digest(t / "backend/codex-rc") == proofs[g]["binarySha256"] for g, t in targets.items()),
            "Changed input",
        )
    with (output / "report.json").open("x") as file:
        print(json.dumps(report, sort_keys=True, indent=2), file=file)
    return int(any(not row["passed"] for row in report["cases"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("number")
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("mode", choices=("mock", "service"))
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--engines", choices=ENGINES, nargs="+", default=ENGINES)
    parser.add_argument("--views", choices=VIEWS, nargs="+", default=VIEWS)
    parser.add_argument("--groups", choices=("B", "D"), nargs="+", default=("B", "D"))
    parser.add_argument("--conditions", choices=tuple(STEPS), nargs="+", default=tuple(STEPS))
    sys.exit(run(parser.parse_args()))
