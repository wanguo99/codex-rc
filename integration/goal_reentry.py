"""Replay a single read-only goal re-entry on verified synthetic local targets, serially."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import paired
from current_goals import EDITING, PREFIX
from goal_reentry_fixture import DETAIL, DRAFT, OPENED, SCENARIO, TAIL, WRITES, install
from rust_archive import MATRIX_007
from scripts.build.common import digest, require

OBSERVATIONS = ("row", "dialog", "editor", "warning", "dialogErrors", "pageErrors", "draftInDOM")
CONTROL = "goalcheck-proposal"


def decode(ids, group, native, *, details=False):
    """Require the same order and fixed set of observations, without assuming a recovered draft."""
    original = group in "AC"
    expected = [*PREFIX, *EDITING, "INT.reentry.distinct", "INT.reentry.denied"]
    expected += ["INT.reentry.retained" if original else "INT.reentry.dismissed", "during"]
    if original:
        expected += ["FE8.limits.restored.permission", "live"]
    expected += ["INT.reentry.restored", "after", "INT.reentry.noAutomaticGoal", "INT.reentry.sameRow"]
    if details:
        expected += ["FE8.H088.goal", "INT.reentry.sameDetails"]
    else:
        expected += [*OPENED, "INT.reentry.sameProposal"]
    expected += ["value", "opened", *TAIL]
    result = {}
    for kind, check in zip(expected, ids, strict=True):
        if kind == "value":
            value = check.removeprefix("INT.reentry.value.")
            allowed = {"absent", "edit", "other"} if details else DRAFT
            require(value in allowed and check != value, "Invalid classification")
            result[kind] = value
        elif kind in ("during", "live", "after", "opened"):
            pattern = rf"INT\.reentry\.{kind}\.([01]\.[01]\.[01]\.\d+\.\d+\.\d+\.[01])"
            match = re.fullmatch(pattern, check)
            require(match, "Missing scoped UI observation")
            result[kind] = dict(zip(OBSERVATIONS, map(int, match[1].split(".")), strict=True))
        else:
            require(kind == check, "Missing re-entry check")
    require(
        set(native) == {*WRITES, "thread/goal/get", "thread/resume"}
        and all(type(n) is int and n >= 0 for n in native.values())
        and native["thread/goal/get"] == 2
        and not any(native[k] for k in WRITES),
        "Unexpected native operations",
    )
    require(
        result["during"]["dialog"] == int(original)
        and result["during"]["editor"] == int(original)
        and not result["after"]["dialog"]
        and result["opened"]["dialog"]
        and result["opened"]["editor"] == int(not details),
        "Unconfirmed transition",
    )
    return result


def probe(src, browser, target, folder, group, name, count):
    """Run the same local pairs with no host network, writable home or external account."""
    stage = folder / name
    stage.mkdir(mode=0o700)
    command = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/lib", "/lib64", "/bin", "/etc", browser, src, Path(sys.executable).parents[1]):
        command.extend(["--ro-bind", path, path])
    binary = target / "backend/codex-rc"
    if group in "CD":
        command.extend(["--ro-bind", binary, binary])
    command.extend(["--tmpfs", "/tmp", "--tmpfs", "/etc/ssh", "--dev", "/dev", "--proc", "/proc"])
    script = "scripts/frontend_acceptance/" + (
        "fe11_clients_pair.py" if name == "clients" else "goal_limits_pair.py"
    )
    command.extend(["--bind", stage, "/r", "--chdir", src, "--", sys.executable, "-B", "-W", "error", script])
    if name != "clients":
        command.extend(["--case", "proposal" if name == CONTROL else "permission"])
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
        RC_REENTRY_WEB="original" if group in "AC" else "new",
    )
    output = folder / f"{name}.out"
    with output.open("xb") as log, (folder / f"{name}.err").open("xb") as err:
        job = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log, stderr=err, env=env)
    try:
        report = json.loads(output.read_bytes())
    except json.JSONDecodeError:
        report = {}
    row = paired.summarize(report, job.returncode, "chromium", group, name, count)
    row["case"] = name
    if not row["passed"]:
        if report.get("kind") in ("timeout", "assertion", "exception") and type(report.get("line")) is int:
            row.update(kind=report["kind"], line=report["line"])
        return row
    if name in (SCENARIO, DETAIL):
        native = json.loads((stage / "native.json").read_bytes())
        row.update(observed=decode(row["checks"], group, native, details=name == DETAIL), native=native)
    return row


def run(args):
    os.umask(0o077)
    require(
        os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Private unprivileged venv required"
    )
    matrix = args.matrix.absolute()
    output = args.output.absolute()
    require(
        output == output.resolve()
        and not output.is_relative_to(matrix)
        and not output.is_relative_to(paired.ROOT),
        "Use a new private evidence folder",
    )
    require(len(set(args.groups)) == len(args.groups), "Duplicate group")
    require(args.batch in ("001", "007") or set(args.groups) <= set("CD"), "Only C/D built in 006")
    pins = paired.read_pins(paired.ROOT / "integration" / "batches" / (args.batch + ".json"))
    source = paired.context(matrix, pins)
    if args.batch == "007":
        path = paired.ROOT / "docs/acceptance/007/matrix.json"
        require(path == path.resolve() and digest(path) == MATRIX_007, "Review new goal matrix")
        receipt = json.loads(path.read_bytes())
        require(
            source[0]["branches"] == receipt["branches"]
            and source[1] == receipt["sources"]
            and source[2] == {key: receipt[key] for key in ("batch", "snapshot", "versions")},
            "Different 007 source",
        )
    browser = args.browsers.resolve(strict=True)
    output.mkdir(mode=0o700)
    results = {
        "batch": source[0]["batch"],
        "number": args.batch,
        "pins": pins,
        "engine": "chromium",
        "view": "desktop",
        "groups": {},
        "tools": {
            f: digest(Path(__file__).with_name(f))
            for f in ("goal_reentry.py", "goal_reentry_fixture.py", "paired.py", "current_goals.py")
        },
    }
    failed = False
    for group in args.groups:
        folder = output / group
        folder.mkdir(mode=0o700)
        target, proof = paired.checked_group(matrix, source, group)
        if args.batch == "007":
            require(proof == receipt["groups"][group], "Check 007 goal build")
        result = {k: proof[k] for k in ("run", "frontendSha256", "binarySha256", "frontendFiles")}
        results["groups"][group] = result
        result["cases"] = []
        with TemporaryDirectory(dir=folder) as tmp:
            src, _ = paired.prepare(Path(tmp), target, source[0], group, matrix, browser)
            result["fixtures"] = install(src, group, details=args.details)
            cases = ("clients", DETAIL) if args.details else ("clients", CONTROL, SCENARIO)
            for name in cases:
                web = paired.manifest(src / "frontend/dist")
                require(web["sha256"] == proof["frontendSha256"], "Web drift")
                require(digest(target / "backend/codex-rc") == proof["binarySha256"], "Service drift")
                row = probe(src, browser, target, folder, group, name, proof["frontendFiles"])
                result["cases"].append(row)
                failed |= not row["passed"]
                print(group, name, row["exit"], len(row["checks"]), flush=True)
                if name == "clients" and not row["passed"]:
                    break
        (output / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=("001", "006", "007"))
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--groups", nargs="+", choices=list("ABCD"), required=True)
    parser.add_argument("--details", action="store_true", help="Re-enter the ordinary task goal directly")
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    sys.exit(run(parser.parse_args()))
