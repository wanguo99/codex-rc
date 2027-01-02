"""Serial desktop H100 checks on build 001 or 007 with isolated, disposable synthetic targets only."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import paired
from plan_apply_fixture import INPUTS, METHODS, ORDER, WRITES, install
from scripts.build.common import digest, require

MATRIX_007 = "59ca50adfe042d10b999dbb90702586a1a637bbe538f25843c8865e282e9c448"
ENTRIES = {
    "clients": ("fe11_clients_pair.py",),
    "immediate": ("plan_return_pair.py", "--case", "immediate"),
    "retry": ("plan_return_pair.py", "--case", "retry"),
    "release": ("plan_release_pair.py",),
    "lost": ("plan_release_pair.py",),
    "review": ("plan_review_pair.py",),
}
SCENARIOS = ("immediate", "review", "release", "retry", "lost")
FIRST = ("FE8.thread", "FE8.H088.plan", "INT.apply.H071")
LAST = ("FE8.intents", "FE3.account.scope")
RELEASE = (
    "W19-435",
    *(label for k in (440, 436, 441, 438, 437) for label in (f"W19-{k}.reply", f"W19-{k}")),
    "FE8.H099.ready.0",
    "W19-450",
    "W19-445.confirm.false",
    "W19-451.false",
    "W19-442",
    "FE8.H071.again",
    "W19-443",
    "W19-444",
    "FE8.H099.ready.0",
    "W19-449",
    "W19-445.confirm.true",
    "W19-451.true",
    "FE8.H099.ready.0",
    "W19-454",
    "FE8.H099.ready.1",
    "W19-452",
)


def expected(name):
    if name == "review":
        checks = (
            "FE8.review.ready",
            "FE8.review.unknown",
            "FE8.H088.plan",
            "W19-457",
            "INT.apply.sameUnknown",
        )
    elif name in ("immediate", "retry"):
        found = ("FE8.return.retry", "W19-464") if name == "retry" else ("W19-463",)
        checks = ("FE8.return.ready", "FE8.return.confirmed", *found, "W19-465")
    elif name in ("release", "lost"):
        lookup = ("W19-456", "W19-458") if name == "lost" else ()
        checks = (*RELEASE, *lookup, "W19-453", "W19-459", "W19-460")
    else:
        raise ValueError("Unknown application scenario")
    return [*FIRST, *checks, *LAST]


def verified(name, labels, native):
    """Decode only approved counters, bind to full browser assertions and native sequence."""
    resume, goal, unsubscribe = ORDER
    returning = name in ("immediate", "retry")
    negative_controls = name in ("release", "lost")
    fields = {"counts", "trace"}
    if returning:
        fields.update(("front", "searches"))
    if negative_controls:
        fields.add("savedChecks")
    counts = native["counts"]
    require(
        set(native) == fields
        and set(counts) == set(METHODS)
        and all(type(x) is int and x >= 0 for x in counts.values())
        and all(type(native[k]) is int and native[k] >= 0 for k in fields - {"counts", "trace"})
        and isinstance(native["trace"], list)
        and all(k in ORDER for k in native["trace"]),
        "Unexpected evidence fields",
    )
    trace = [resume, *([goal] * (12 if negative_controls else 2)), unsubscribe]
    if returning:
        trace.append(resume)
    return (
        labels == expected(name)
        and native["trace"] == trace
        and all(counts[k] == trace.count(k) for k in ORDER)
        and not any(counts[k] for k in WRITES)
        and counts["thread/queue/list"] > 0
        and counts["config/read"] > 0
        and (not negative_controls or (counts["thread/queue/list"] == 10 and counts["config/read"] == 11))
        and (not returning or (native["front"] >= 1 and native["searches"] >= (2 if name == "retry" else 1)))
    )


def execute(src, browser, target, folder, group, name, count):
    stage = folder / name
    stage.mkdir(mode=0o700)
    command = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/lib", "/lib64", "/bin", "/etc", browser, src, Path(sys.executable).parents[1]):
        command.extend(["--ro-bind", path, path])
    binary = target / "backend/codex-rc"
    if group in "CD":
        command.extend(["--ro-bind", binary, binary])
    command.extend(["--tmpfs", "/tmp", "--tmpfs", "/etc/ssh", "--dev", "/dev", "--proc", "/proc"])
    script, *options = ENTRIES[name]
    command.extend(
        [
            "--bind",
            stage,
            "/r",
            "--chdir",
            src,
            "--",
            sys.executable,
            "-B",
            "-W",
            "error",
            "scripts/frontend_acceptance/" + script,
            *options,
        ]
    )
    if group in "CD":
        command.extend(["--rust-binary", binary])
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r",
        TMPDIR="/r",
        LANG="C.UTF-8",
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
        PYTHONDONTWRITEBYTECODE="1",
        PLAYWRIGHT_BROWSER="chromium",
        PLAYWRIGHT_BROWSERS_PATH=str(browser),
        RC_APPLY_CASE=name,
    )
    output = folder / f"{name}.out"
    with output.open("xb") as log, (folder / f"{name}.err").open("xb") as err:
        job = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log, stderr=err, env=env)
    try:
        report = json.loads(output.read_bytes())
    except json.JSONDecodeError:
        report = {}
    row = paired.summarize(report, job.returncode, "chromium", group, name, count, "desktop")
    row["case"] = name
    if not row["passed"]:
        if report.get("kind") in ("timeout", "assertion", "exception") and type(report.get("line")) is int:
            row.update(kind=report["kind"], line=report["line"])
    elif name != "clients":
        native = json.loads((stage / "native.json").read_bytes())
        if verified(name, row["checks"], native):
            row["native"] = native
        else:
            row.update(passed=False, failure="incomplete")
    return row


def assembly(batch, matrix, groups):
    """Keep the original 001 replay. Require the published full 007 build for every selected group."""
    require(batch in INPUTS, "Review H100 sources")
    pins = paired.read_pins(paired.ROOT / f"integration/batches/{batch}.json")
    source = paired.context(matrix, pins)
    programs = {group: paired.checked_group(matrix, source, group) for group in groups}
    if batch == "007":
        path = paired.ROOT / "docs/acceptance/007/matrix.json"
        require(path == path.resolve() and digest(path) == MATRIX_007, "Review changed H100 matrix")
        published = json.loads(path.read_bytes())
        version, selected, freeze = source
        require(
            pins == {name: branch["commit"] for name, branch in published["branches"].items()}
            and version["batch"] == published["batch"]
            and version["branches"] == published["branches"]
            and version["framework"] == published["framework"]
            and selected == published["sources"]
            and freeze == {key: published[key] for key in ("batch", "snapshot", "versions")}
            and all(proof == published["groups"][group] for group, (_, proof) in programs.items()),
            "Different 007 H100 assembly",
        )
    return pins, source[0], programs


def run(args):
    os.umask(0o077)
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Need a private, non-root venv")
    output, matrix = args.output.absolute(), args.matrix.absolute()
    require(
        output == output.resolve()
        and not output.is_relative_to(matrix)
        and not output.is_relative_to(paired.ROOT),
        "Use a new private evidence folder",
    )
    require(len(set(args.groups)) == len(args.groups), "Duplicate group")
    require(len(set(args.cases)) == len(args.cases), "Duplicate scenario")
    pins, version, programs = assembly(args.batch, matrix, args.groups)
    browser = args.browsers.resolve(strict=True)
    output.mkdir(mode=0o700)
    results = {
        "batch": version["batch"],
        "number": args.batch,
        "pins": pins,
        "engine": "chromium",
        "view": "desktop",
        "groups": {},
        "tools": {
            f: digest(Path(__file__).with_name(f))
            for f in (
                "plan_apply.py",
                "plan_apply_fixture.py",
                "paired.py",
                "current_contract.py",
                "current_goals.py",
            )
        },
    }
    failed = False
    for group in args.groups:
        folder = output / group
        folder.mkdir(mode=0o700)
        target, proof = programs[group]
        result = {k: proof[k] for k in ("run", "frontendSha256", "binarySha256", "frontendFiles")}
        results["groups"][group] = result
        result["cases"] = []
        with TemporaryDirectory(dir=folder) as tmp:
            src, _ = paired.prepare(Path(tmp), target, version, group, matrix, browser)
            result["fixtures"] = install(src, group, args.batch)
            for name in ("clients", *args.cases):
                web = paired.manifest(src / "frontend/dist")
                require(web["sha256"] == proof["frontendSha256"], "Web drift")
                require(digest(target / "backend/codex-rc") == proof["binarySha256"], "Service drift")
                row = execute(src, browser, target, folder, group, name, proof["frontendFiles"])
                result["cases"].append(row)
                failed |= not row["passed"]
                print(group, name, row["passed"], row["exit"], len(row["checks"]), flush=True)
                (output / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
                if name == "clients" and not row["passed"]:
                    break
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--batch", choices=INPUTS, default="001")
    parser.add_argument("--groups", nargs="+", choices=list("ABCD"), required=True)
    parser.add_argument("--cases", nargs="+", choices=SCENARIOS, default=SCENARIOS)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    sys.exit(run(parser.parse_args()))
