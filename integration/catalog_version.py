"""Exercise E04 compatibility with verified 001 A/B pages and synthetic local fixture messages."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from version_probe import BATCH, FIXTURES

CASES = ("legacy", "mixed", "unversioned", "current")
PHASES = ("first", "poll", "current", "nextPoll", "change", "selection")
LABELS = {"targets", "other", "writes"} | {
    f"{group}.{operation}"
    for group in ("east", "west")
    for operation in ("active-threads", "threads", "preferences", "pending")
}


def expected(case):
    """The current-format control sets the read budget for both Web implementations."""
    require(case in CASES, "Unsupported input")
    rows = {}
    missing = case in ("legacy", "mixed")
    # A forced read without an event marker uses zero. The HTTP account revision
    # does not replace the marker. The later E04 transition to one requires one
    # east read even when the forced read already showed the same pin.
    for label, east, west, pinned in (
        ("first", False, False, False),
        ("poll", missing, case == "legacy", missing),
        ("current", True, False, True),
        ("nextPoll", False, False, True),
        ("change", True, False, False),
    ):
        ticks = 2 if label in ("poll", "nextPoll") else int(label == "current")
        counts = dict(writes=0, targets=1 + ticks)
        if ticks:
            counts["other"] = ticks * 3
        for target, pref in (("east", east), ("west", west)):
            counts[target + ".pending"] = 2 if label == "current" else 1
            counts[target + ".active-threads"] = 1
            counts[target + ".threads"] = 1
            if pref:
                counts[target + ".preferences"] = 1
        rows[label] = dict(counts=counts, eastPinned=pinned, scopedRows=3)
    rows["selection"] = dict(recovery=case in ("mixed", "current"), writes=0)
    return rows


def parse(case, code, raw):
    require(case in CASES, "Unsupported input")
    if code and not raw:
        return dict(name=case, passed=False, exit=code)
    obj = json.loads(raw)
    require(set(obj) == {"name", "stages", "stage", "line"} and obj["name"] == case, "Bad shape")
    stage, line, rows = obj["stage"], obj["line"], obj["stages"]
    require(stage in ("setup", *PHASES), "Unknown stage")
    require(line is None or (type(line) is int and 0 <= line <= 1000), "Unexpected diagnostic")
    require(isinstance(rows, dict) and tuple(rows) == PHASES[: len(rows)], "Out of order")
    for label, row in rows.items():
        if label == "selection":
            require(
                set(row) == {"recovery", "writes"} and type(row["recovery"]) is bool, "Unexpected selection"
            )
            counts = {"writes": row["writes"]}
        else:
            require(
                set(row) == {"counts", "eastPinned", "scopedRows"}
                and type(row["scopedRows"]) is int
                and row["scopedRows"] == 3
                and type(row["eastPinned"]) is bool,
                "Unexpected observation",
            )
            counts = row["counts"]
        require(
            set(counts) <= LABELS and all(type(v) is int and 0 <= v <= 100 for v in counts.values()),
            "Only bounded counters permitted",
        )
    valid = code == 0 and line is None and stage == "selection" and rows == expected(case)
    return dict(obj, exit=code, passed=valid)


def observe(case, app, web, modules, browsers, scratch):
    args = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc"):
        args.extend(("--ro-bind", path, path))
    for source, target in (
        (app, "/app"),
        (web, "/app/dist"),
        (modules, "/app/node_modules"),
        (browsers, "/browsers"),
    ):
        require(source == source.resolve(strict=True), "Unexpected linked input")
        args.extend(("--ro-bind", source, target))
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r",
        TMPDIR="/r",
        LANG="C.UTF-8",
        RC_CATALOG_VERSION="001",
        PLAYWRIGHT_BROWSER="chromium",
        PLAYWRIGHT_BROWSERS_PATH="/browsers",
    )
    with TemporaryDirectory(dir=scratch) as tmp:
        args.extend(
            (
                "--tmpfs",
                "/etc/ssh",
                "--tmpfs",
                "/tmp",
                "--proc",
                "/proc",
                "--dev",
                "/dev",
                "--bind",
                tmp,
                "/r",
                "--chdir",
                "/app",
                "--",
                "node",
                "catalog_version.mjs",
                case,
            )
        )
        try:
            proc = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
        except subprocess.TimeoutExpired:
            return parse(case, 124, b"")
    if proc.stderr:
        return parse(case, proc.returncode or 1, b"")
    return parse(case, proc.returncode, proc.stdout)


def run(matrix, history, browsers, output):
    require(os.geteuid() and __debug__ and sys.platform == "linux", "Use a non-root Linux account")
    require(
        output == output.resolve()
        and not any(output.is_relative_to(p) for p in (ROOT, matrix, history, browsers)),
        "Use a new private location",
    )
    pins = read_pins(ROOT / "integration/batches/001.json")
    published = json.loads((ROOT / "docs/acceptance/001/matrix.json").read_bytes())
    source = context(matrix, pins)
    require(
        source[0]["batch"] == published["batch"] == BATCH
        and all(published["branches"][k]["commit"] == v for k, v in pins.items()),
        "Expected frozen 001",
    )
    output.mkdir(mode=0o700)
    app = output / "app"
    (app / "tests/workspace").mkdir(parents=True)
    (app / "node_modules").mkdir()
    (app / "dist").mkdir()
    script = app / "catalog_version.mjs"
    script.write_bytes(Path(__file__).with_suffix(".mjs").read_bytes())
    files = {}
    for fixture in FIXTURES:
        path = f"tests/{fixture}.mjs"
        (app / path).write_bytes(git(ROOT, "show", f"{pins['main']}:frontend/{path}"))
        files[path] = digest(app / path)
    report = dict(
        batch=BATCH,
        engine="chromium",
        main=pins["main"],
        frontend=pins[FE],
        fixtures=files,
        runner=digest(Path(__file__)),
        script=digest(script),
        groups={},
    )
    passed = True
    for group in "AB":
        target, proof = checked_group(matrix, source, group)
        web = target / "frontend/dist"
        sha = proof["frontendSha256"]
        require(
            proof["run"] == published["groups"][group]["run"]
            and manifest(web)["sha256"] == sha == published["groups"][group]["frontendSha256"],
            "Expected unchanged 001 Web assets",
        )
        lab = history / f"history-{group}-{BATCH}"
        binding = json.loads((lab / ".local/binding.json").read_bytes())
        require(
            all(
                binding[k] == v
                for k, v in dict(
                    group=group, batch=BATCH, run=proof["run"], sha256=sha, main=pins["main"], commit=pins[FE]
                ).items()
            ),
            "Wrong fixture dependency lab",
        )
        modules = lab / "frontend/node_modules"
        version = json.loads((modules / "playwright/package.json").read_bytes())["version"]
        require(version == "1.65.0", "Review changed Playwright")
        rows = []
        report["groups"][group] = dict(run=proof["run"], webSha256=sha, playwright=version, cases=rows)
        for case in CASES:
            row = observe(case, app, web, modules, browsers, output)
            passed &= row["passed"]
            rows.append(row)
            print(group, case, row["passed"], row.get("stage"), row.get("line"), flush=True)
            with (output / f"{group}-{case}.json").open("x") as f:
                print(json.dumps(row), file=f)
        require(manifest(web)["sha256"] == sha and digest(script) == report["script"], "Input changed")
    with (output / "report.json").open("x") as f:
        print(json.dumps(report, indent=2), file=f)
    return int(not passed)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "history", "browsers", "output"):
        parser.add_argument(name, type=Path)
    options = parser.parse_args()
    sys.exit(
        run(
            options.matrix.resolve(strict=True),
            options.history.resolve(strict=True),
            options.browsers.resolve(strict=True),
            options.output.absolute(),
        )
    )
