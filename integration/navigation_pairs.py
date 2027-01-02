"""Replay the new 011 FE13 pairs using the Python fixture each driver actually supports."""

import argparse
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys

from batch import FE, ROOT, git, require
from evidence import checked_group, context
from frontend_increment import reviewed
from paired import ENGINES, summarize
from rollup import tls_files, verify
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

N = "011"
FE_COMMIT = "64dd52132c04d59bf0239ffd1b07c19b9d74737a"
VIEWS = ("desktop", "touch")
FILES = {
    "binding": "fe13_binding_pair",
    "focus": "fe13_settings_focus_pair",
    "status": "fe13_status_pair",
    "expiry": "fe13_upload_expiry_pair",
    "catalog": "fe13_upload_catalog_pair",
}
ACTIONS = ("overflow", "confirmed", "picker")
VARIANTS = ("changed", "stable", "silent", "late", "same", "batch", "native", "late-same")
CASES = {
    **{f"binding-{k}": ("binding", "--case", k) for k in ("account", "config")},
    "settings-focus": ("focus",),
    "status": ("status",),
    **{f"expiry-{k}": ("expiry", "--case", k) for k in ("control", "transfer")},
    **{
        f"upload-{k}-{action}": ("catalog", "--case", k, "--action", action)
        for k in VARIANTS
        for action in (ACTIONS if k in ("changed", "stable") else ("overflow",))
    },
}
PREFIX = "scripts/frontend_acceptance/"


def sources(matrix):
    pins, receipt = reviewed(N)
    require(pins[FE] == FE_COMMIT, "Different FE13 fixtures")
    src = context(matrix, pins)
    target, build = checked_group(matrix, src, "B")
    require(
        receipt["batch"] == src[0]["batch"]
        and receipt["sources"] == src[1]
        and receipt["groups"]["B"] == build,
        "Different B service or assets",
    )
    drivers = {}
    for stem in FILES.values():
        for suffix in (".py", ".mjs"):
            name = PREFIX + stem + suffix
            drivers[name] = sha256(git(ROOT, "show", pins[FE] + ":" + name)).hexdigest()
    return (
        pins,
        target,
        build,
        dict(
            number=N,
            batch=receipt["batch"],
            group="B",
            run=build["run"],
            web=build["frontendSha256"],
            source=pins[FE],
            drivers=drivers,
            tool=digest(Path(__file__)),
            scope="python-fixture",
        ),
    )


def command(case, view):
    require(case in CASES and view in VIEWS, "Unknown case or device")
    name, *args = CASES[case]
    return [
        sys.executable,
        "-B",
        "-W",
        "error",
        PREFIX + FILES[name] + ".py",
        *args,
        *(["--narrow"] if view == "touch" else []),
    ]


def run(a):
    matrix = a.matrix.resolve(strict=True)
    directory = a.folder.absolute()
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    require(
        directory.resolve() == directory
        and not any(directory.is_relative_to(p) for p in (matrix, browsers, ROOT, sys.prefix)),
        "New private directory required",
    )
    pins, target, proof, binding = sources(matrix)
    # setup_web supplies main scripts. Use the approved FE fixtures for all Python scenarios.
    from tempfile import TemporaryDirectory
    from paired import prepare

    directory.mkdir(mode=0o700)
    selected = list(product(a.cases, a.engines, a.views))
    require(len(selected) == len(set(selected)), "Repeated case")
    bad = 0
    with TemporaryDirectory(dir=directory) as tmp:
        src, _ = prepare(Path(tmp), target, context(matrix, pins)[0], "B", matrix, browsers)

        def check():
            require(
                manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"]
                and all(digest(src / path) == value for path, value in binding["drivers"].items()),
                "Projection changed",
            )

        check()
        (directory / "inputs.json").write_text(json.dumps(binding))
        with (directory / "attempts.jsonl").open("x") as index:
            for name, engine, view in selected:
                tag = "-".join((name, engine, view))
                result = run_browser(src, browsers, directory, engine, tag, command(name, view))
                row = dict(
                    case=name,
                    engine=engine,
                    view=view,
                    exit=result.returncode,
                    log=digest(directory / (tag + ".log")),
                )
                print(json.dumps(row), file=index, flush=True)
                print(tag, result.returncode, flush=True)
                bad += bool(result.returncode)
        check()
    return int(bool(bad))


def read(folder, build, binding, web):
    require(json.loads((folder / "inputs.json").read_bytes()) == binding, "Unrelated fixture inputs")
    for line in (folder / "attempts.jsonl").read_text().splitlines():
        item = json.loads(line)
        name, engine, view = (item[k] for k in ("case", "engine", "view"))
        require(
            name in CASES and engine in ENGINES and view in VIEWS and type(item["exit"]) is int,
            "Unknown inputs",
        )
        path = folder / ("-".join((name, engine, view)) + ".log")
        raw = path.read_bytes()
        require(path.resolve() == path and sha256(raw).hexdigest() == item["log"], "Wrong local log")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {}
        observations = summarize(data, item["exit"], engine, "B", name, build["frontendFiles"], view)
        row = dict(
            group="B",
            case=name,
            engine=engine,
            view=view,
            batch=binding["batch"],
            run=build["run"],
            **observations,
        )
        safe = verify(row, raw, web, binding["batch"], build)
        safe["log"] = item["log"]
        if CASES[name][0] == "catalog" and data:
            _, _, variant, _, action = CASES[name]
            require(data["case"] == variant and data["action"] == action, "Wrong upload variant")
            found = data.get("files", {})
            if found:
                require(
                    set(found) == {"original", "replacement", "extra", "turns", "complete"}
                    and all(type(v) is int and 0 <= v <= 4 for v in found.values()),
                    "Unexpected upload counters",
                )
                safe["files"] = found
            if safe["passed"]:
                expected = {"stable": 1, "same": 1, "late-same": 1, "batch": 2}.get(variant, 0)
                require(
                    found == dict(original=expected, replacement=0, extra=0, turns=0, complete=expected)
                    and {"FE13.upload.trace", "FE13.upload.native"} <= set(safe["checks"]),
                    "Unconfirmed destination",
                )
        yield (name, engine, view), safe


def audit(a):
    _, target, build, binding = sources(a.matrix.resolve(strict=True))
    web = tls_files(target / "frontend/dist")
    expected = set(product(CASES, ENGINES, VIEWS))
    reports = []
    for i, folder in enumerate([a.folder, *a.retry]):
        rows = {}
        for key, row in read(folder.resolve(strict=True), build, binding, web):
            require(key in expected and key not in rows, "Out-of-scope or duplicate attempts")
            rows[key] = row
        require(set(rows) == expected and rows, "Missing input")
        reports.append(list(rows.values()))
        expected = {k for k, r in rows.items() if not r["passed"]}
        print(i + 1, len(rows), len(expected))
    with a.out.open("x") as f:
        print(json.dumps(dict(**binding, attempts=reports), sort_keys=True, indent=2), file=f)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    cli = parser.add_subparsers(required=True)
    execute = cli.add_parser("run")
    execute.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    execute.add_argument("--engines", nargs="+", choices=ENGINES, default=ENGINES)
    execute.add_argument("--views", nargs="+", choices=VIEWS, default=VIEWS)
    execute.set_defaults(target=run)
    export = cli.add_parser("audit")
    export.add_argument("out", type=Path)
    export.add_argument("--retry", action="append", type=Path, default=[])
    export.set_defaults(target=audit)
    a = parser.parse_args()
    require(sys.prefix != sys.base_prefix and __debug__ and os.geteuid(), "Use private non-root venv")
    return a.target(a)


if __name__ == "__main__":
    sys.exit(main())
