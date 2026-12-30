"""Replay the unchanged FE11 selection mock on the 007 A/B Web builds. No backend is involved."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, require
from catalog_version import frozen, pages
from engineering import tap
from paired import ENGINES
from scripts.build.artifacts import manifest
from scripts.build.common import digest, key
from version_probe import FIXTURES

SCRIPT = "scripts/frontend_acceptance/fe11_catalog_highlight.mjs"
SCRIPT_SHA = "3dd64538ac71b0197002ca561eb0662fd819570bc5d15649b0703e7a130b00f2"
# Use the same frontend/ projection as the FE13 lab, including each group's own mock.
MOCKS = {
    "A": ("frontend", "22429f4ba56d7aca1ad39961404c934986eec551daa52bdca7c426de2f462730"),
    "B": ("rust-frontend", "5f67d23af3ad54699657618e6821397925c532d93397923ac2ec63429d7d3d7c"),
}
VIEWS = {
    "desktop": "W08-071/073/074/130/131 W09-061/063/068/069/071",
    "touch": "W08-072/132/133 W09-062/064/070/071",
}


def project(app, group, commit):
    origin, checksum = MOCKS[group]
    files = {SCRIPT: git(ROOT, "show", f"{commit}:{SCRIPT}")}
    fixtures = {}
    for name in FIXTURES:
        rel = f"tests/{name}.mjs"
        data = git(ROOT, "show", f"{commit}:{origin}/{rel}")
        files["frontend/" + rel] = data
        fixtures[rel] = sha256(data).hexdigest()
    require(
        sha256(files[SCRIPT]).hexdigest() == SCRIPT_SHA and key(fixtures) == checksum,
        "Review changed selection script or mock",
    )
    app.mkdir(mode=0o700)
    for rel, data in files.items():
        path = app / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(data)
    for path in ("frontend/dist", "frontend/node_modules"):
        (app / path).mkdir()
    return fixtures


def outcomes(engine, code, text):
    """A skipped, cancelled, truncated or unexpected test cannot qualify either view."""
    titles = [s + " · quick actions and selected chat · " + engine for s in VIEWS.values()]
    counts = tap(text, failed=code == 1)
    rows = list(re.finditer(r"^(not ok|ok) (\d+) - (.*)$", text, re.M))
    require(
        code in (0, 1)
        and re.findall(r"^TAP version (.*)$", text, re.M) == ["13"]
        and re.findall(r"^1\.\.(.*)$", text, re.M) == ["2"]
        and re.findall(r"^# Subtest: (.*)$", text, re.M) == titles
        and [(m[2], m[3]) for m in rows] == list(zip(("1", "2"), titles, strict=True))
        and counts["tests"] == 2
        and counts["skipped"] == counts["todo"] == counts["cancelled"] == 0,
        "Expected both original selection cases",
    )
    results = {}
    for view, match in zip(VIEWS, rows, strict=True):
        item = results[view] = dict(passed=match[1] == "ok")
        if not item["passed"]:
            # A stack location can be the caller of a helper. Never export error text or paths.
            section = text[match.end() :].split("\n# Subtest: ", 1)[0]
            lines = re.findall(r"/fe11_catalog_highlight[.]mjs:(\d{1,3}):\d+", section.partition("stack:")[2])
            item["stackLines"] = sorted({int(n) for n in lines if 1 <= int(n) <= 186})
    return results


def receipt(engine, proc):
    require(engine in ENGINES, "Unknown browser")
    row = dict(
        engine=engine,
        exit=proc.returncode,
        tapSha256=sha256(proc.stdout).hexdigest(),
        stderrSha256=sha256(proc.stderr).hexdigest(),
        complete=False,
        passed=False,
    )
    if proc.returncode == 124:
        return dict(row, reason="timeout")
    if proc.stderr:
        return dict(row, reason="stderr")
    try:
        views = outcomes(engine, proc.returncode, proc.stdout.decode())
    except ValueError:
        return dict(row, reason="incomplete-tap")
    return dict(row, complete=True, passed=proc.returncode == 0, views=views)


def observe(app, web, modules, browsers, output, engine):
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc"):
        cmd.extend(("--ro-bind", path, path))
    for source, target in (
        (app, "/app"),
        (web, "/app/frontend/dist"),
        (modules, "/app/frontend/node_modules"),
        (browsers, "/browsers"),
    ):
        require(source == source.resolve(strict=True), "Unexpected linked input")
        cmd.extend(("--ro-bind", source, target))
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        HOME="/r",
        TMPDIR="/r",
        PLAYWRIGHT_BROWSER=engine,
        PLAYWRIGHT_BROWSERS_PATH="/browsers",
    )
    with TemporaryDirectory(dir=output) as scratch:
        cmd.extend(("--tmpfs", "/etc/ssh", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"))
        cmd.extend(("--bind", scratch, "/r", "--chdir", "/app", "--"))
        cmd.extend(("node", "--test", "--test-concurrency=1", "--test-reporter=tap", SCRIPT))
        try:
            # Each of the two unchanged tests has its own 40 s limit.
            proc = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=100)
        except subprocess.TimeoutExpired as exc:
            proc = subprocess.CompletedProcess([], 124, exc.stdout or b"", exc.stderr or b"")
        return receipt(engine, proc)


def run(matrix, history, browsers, output, engines):
    require(os.geteuid() and __debug__ and sys.platform == "linux", "Use a non-root Linux account")
    require(engines and len(set(engines)) == len(engines) and set(engines) <= set(ENGINES), "Check engines")
    require(
        output == output.resolve()
        and not any(output.is_relative_to(p) for p in (ROOT, matrix, history, browsers)),
        "Use a new private directory",
    )
    pins, published = frozen("007")
    inputs = pages(matrix, history, pins, published)
    output.mkdir(mode=0o700)
    fixtures = {g: project(output / g, g, pins[FE]) for g in "AB"}
    report = dict(
        batch=published["batch"],
        pins=pins,
        script=SCRIPT_SHA,
        runner=digest(Path(__file__)),
        scope="browser-mock",
        serviceTested=False,
        cases=VIEWS,
        groups={},
    )
    passed = True
    for group, (web, modules, version) in inputs.items():
        proof = published["groups"][group]
        app = output / group
        results = []
        report["groups"][group] = dict(
            run=proof["run"],
            webSha256=proof["frontendSha256"],
            playwright=version,
            fixtures=fixtures[group],
            results=results,
        )
        for engine in engines:
            row = observe(app, web, modules, browsers, output, engine)
            with (output / f"{group}-{engine}.json").open("x") as file:
                print(json.dumps(row, sort_keys=True), file=file)
            results.append(row)
            passed &= row["passed"]
            print(group, engine, row["exit"], row.get("views", row.get("reason")), flush=True)
        require(
            digest(app / SCRIPT) == SCRIPT_SHA
            and digest(Path(__file__)) == report["runner"]
            and manifest(web)["sha256"] == proof["frontendSha256"]
            and all(digest(app / "frontend" / path) == sha for path, sha in fixtures[group].items()),
            "Selection inputs changed",
        )
    with (output / "report.json").open("x") as file:
        print(json.dumps(report, sort_keys=True, indent=2), file=file)
    return int(not passed)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "history", "browsers", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--engines", choices=ENGINES, nargs="+", default=ENGINES)
    args = parser.parse_args()
    sys.exit(
        run(
            args.matrix.resolve(strict=True),
            args.history.resolve(strict=True),
            args.browsers.resolve(strict=True),
            args.output.absolute(),
            args.engines,
        )
    )
