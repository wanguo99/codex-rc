"""Exercise E04 with verified A/B pages and synthetic fixture messages. Defaults to batch 001."""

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
from scripts.build.common import digest, key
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
        RC_CATALOG_VERSION="001",  # Fixed fixture revision, independent of the selected Web build.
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


# The same fixture and seven main-branch modules are used with both page pairs.
SCRIPT = "3bbb1eea8e1c18f2d46a8b1373fb8cab05f67896e10ede3e0fda1a8f12d90fd8"
MODULES = "22429f4ba56d7aca1ad39961404c934986eec551daa52bdca7c426de2f462730"
MATRICES = {
    "001": (BATCH, "50e85cde47bae57445075ea3f1a9763d4107434e02317da89fbd39ebadf30156"),
    "007": (
        "0758f07e88b04e8ab9c79280b0d73ac0",
        "59ca50adfe042d10b999dbb90702586a1a637bbe538f25843c8865e282e9c448",
    ),
}


def frozen(number):
    require(number in MATRICES, "Unreviewed E04 batch")
    batch, checksum = MATRICES[number]
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    path = ROOT / f"docs/acceptance/{number}/matrix.json"
    require(path == path.resolve() and digest(path) == checksum, "Changed E04 matrix")
    published = json.loads(path.read_bytes())
    require(
        published["batch"] == batch and {k: v["commit"] for k, v in published["branches"].items()} == pins,
        "Wrong E04 commits",
    )
    return pins, published


def page_inputs(matrix, history, source, published, group):
    require(group in ("A", "B"), "Expected a Web fixture group")
    target, proof = checked_group(matrix, source, group)
    require(proof == published["groups"][group], "Different E04 build")
    version = source[0]
    frontend = "frontend" if group == "A" else "rust-frontend"
    web = target / "frontend/dist"
    lab = history / f"history-{group}-{published['batch']}"
    binding = lab / ".local/binding.json"
    expected_binding = dict(
        group=group,
        batch=published["batch"],
        run=proof["run"],
        sha256=proof["frontendSha256"],
        main=published["branches"]["main"]["commit"],
        commit=published["branches"][FE]["commit"],
        web=published["sources"][frontend]["tree"],
        python=published["sources"]["backend"]["tree"],
    )
    require(
        binding == binding.resolve()
        and json.loads(binding.read_bytes()) == expected_binding
        and manifest(web)["sha256"] == manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"]
        and digest(lab / "frontend/package-lock.json") == version["locks"][f"{frontend}/package-lock.json"],
        "Wrong fixture dependency lab or Web deployment",
    )
    modules = lab / "frontend/node_modules"
    playwright = json.loads((modules / "playwright/package.json").read_bytes())["version"]
    require(playwright == "1.65.0", "Review changed Playwright")
    return web, modules, playwright


def pages(matrix, history, pins, published):
    # Verify both groups before launching the first browser. A's files alone cannot
    # distinguish these batches because A is bit-identical across the two builds.
    source = context(matrix, pins)
    version, selected, freeze = source
    require(
        version["batch"] == published["batch"]
        and version["branches"] == published["branches"]
        and selected == published["sources"]
        and freeze == {k: published[k] for k in ("batch", "snapshot", "versions")},
        "Wrong E04 source or snapshot",
    )
    return {group: page_inputs(matrix, history, source, published, group) for group in "AB"}


def run(matrix, history, browsers, output, batch="001"):
    require(os.geteuid() and __debug__ and sys.platform == "linux", "Use a non-root Linux account")
    require(
        output == output.resolve()
        and not any(output.is_relative_to(p) for p in (ROOT, matrix, history, browsers)),
        "Use a new private location",
    )
    pins, published = frozen(batch)
    inputs = pages(matrix, history, pins, published)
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
    require(digest(script) == SCRIPT and key(files) == MODULES, "Changed E04 script or fixtures")
    report = dict(
        batch=published["batch"],
        engine="chromium",
        main=pins["main"],
        frontend=pins[FE],
        fixtures=files,
        runner=digest(Path(__file__)),
        script=SCRIPT,
        groups={},
    )
    passed = True
    for group, (web, modules, version) in inputs.items():
        proof = published["groups"][group]
        sha = proof["frontendSha256"]
        rows = []
        report["groups"][group] = dict(run=proof["run"], webSha256=sha, playwright=version, cases=rows)
        for case in CASES:
            row = observe(case, app, web, modules, browsers, output)
            passed &= row["passed"]
            rows.append(row)
            print(group, case, row["passed"], row.get("stage"), row.get("line"), flush=True)
            with (output / f"{group}-{case}.json").open("x") as f:
                print(json.dumps(row), file=f)
        require(
            manifest(web)["sha256"] == sha
            and digest(script) == SCRIPT
            and digest(Path(__file__)) == report["runner"]
            and all(digest(app / path) == checksum for path, checksum in files.items()),
            "Input changed",
        )
    with (output / "report.json").open("x") as f:
        print(json.dumps(report, indent=2), file=f)
    return int(not passed)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--batch", choices=MATRICES, default="001")
    for name in ("matrix", "history", "browsers", "output"):
        parser.add_argument(name, type=Path)
    options = parser.parse_args()
    sys.exit(
        run(
            options.matrix.resolve(strict=True),
            options.history.resolve(strict=True),
            options.browsers.resolve(strict=True),
            options.output.absolute(),
            batch=options.batch,
        )
    )
