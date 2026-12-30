"""Independent INT-001 regeneration observations, A only, Chromium desktop, 001 or 007."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import paired
import rollup
from prompt_followup import CLIENTS, check_build
from scripts.build.common import digest, git, read, require

ROOT = paired.ROOT
MATRICES = {
    "001": "50e85cde47bae57445075ea3f1a9763d4107434e02317da89fbd39ebadf30156",
    "007": "59ca50adfe042d10b999dbb90702586a1a637bbe538f25843c8865e282e9c448",
}
VARIANTS = ("invalid", "replacement")
DRIVER = "regenerate_check_pair"
SCRIPTS = Path("scripts/frontend_acceptance")
GAP = "INT.regen.early.gap"
WAIT = "INT.regen.wait"
START = ["INT.regen.initial", "INT.regen.cancel", "INT.regen.receipt"]
TOOLS = (__file__, DRIVER + ".py", DRIVER + ".mjs", "paired.py", "prompt_followup.py", "rollup.py")


def inputs(number):
    require(number in MATRICES, "Unknown assembly")
    archive = ROOT / f"docs/acceptance/{number}/matrix.json"
    require(archive.resolve() == archive and digest(archive) == MATRICES[number], "Changed assembly")
    matrix = read(archive)
    pins = paired.read_pins(ROOT / f"integration/batches/{number}.json")
    require(pins == {k: v["commit"] for k, v in matrix["branches"].items()}, "Wrong revisions")
    return pins, matrix


def metadata(number):
    pins, matrix = inputs(number)
    return {
        "number": number,
        "batch": matrix["batch"],
        "matrix": MATRICES[number],
        "pins": pins,
        "group": "A",
        "run": matrix["groups"]["A"]["run"],
        "web": matrix["groups"]["A"]["frontendSha256"],
        "backend": "python",
        "tools": {Path(f).name: digest(Path(__file__).parent / f) for f in TOOLS},
    }


def install(src, number):
    """Copy only new entries and take the expected regeneration message from the fixed FE11 fixture."""
    pins, _ = inputs(number)
    require(not (src / ".git").exists() and src.resolve() == src, "Private copy required")
    work = src / SCRIPTS
    require(work == work.resolve(), "Invalid test folder")
    for name in (
        "fe11_report_pair.mjs",
        "fe11_report_pair.py",
        "plan_generation_pair.py",
        "plan_target.py",
        "plan_modes_pair.py",
        "plan_fixture.mjs",
        "reader_fixture.mjs",
        "registry_fixture.mjs",
        "single_target.py",
        "runtime_pair.py",
        "runtime_pair_targets.py",
    ):
        path = work / name
        require(
            path.resolve() == path
            and path.read_bytes() == git(ROOT, "show", f"{pins[paired.FE]}:{SCRIPTS}/{name}"),
            "Unexpected FE11 fixture",
        )
    original = (work / "fe11_report_pair.mjs").read_text()
    prompt = original[original.index("function prompt(index)") : original.index("const ids = new Set()")]
    require("重新生成计划" in prompt and "update_plan" in prompt, "Review template")
    for suffix in (".mjs", ".py"):
        script = Path(__file__).with_name(DRIVER + suffix)
        text = script.read_text()
        if suffix == ".mjs":
            require(text.count("// FE11_PROMPT") == 1, "Review browser fixture")
            text = text.replace("// FE11_PROMPT", prompt)
        with (work / script.name).open("x") as out:
            out.write(text)


def launch(src, browser, stage, case):
    require(case in ("clients", *VARIANTS), "Unsupported scenario")
    script = "fe11_clients_pair.py" if case == "clients" else DRIVER + ".py"
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/lib", "/lib64", "/bin", "/etc", browser, src, Path(sys.executable).parents[1]):
        cmd.extend(["--ro-bind", path, path])
    cmd.extend(["--tmpfs", "/tmp", "--tmpfs", "/etc/ssh", "--dev", "/dev", "--proc", "/proc"])
    cmd.extend(
        ["--bind", stage, "/r", "--chdir", src, "--", sys.executable, "-B", "-W", "error", SCRIPTS / script]
    )
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r",
        TMPDIR="/r",
        LANG="C.UTF-8",
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
        PYTHONDONTWRITEBYTECODE="1",
        PLAYWRIGHT_BROWSER="chromium",
        PLAYWRIGHT_BROWSERS_PATH=str(browser),
        RC_REGEN_TEST=case,
    )
    try:
        proc = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=190)
    except subprocess.TimeoutExpired:
        return 124, b""
    return proc.returncode, proc.stdout


def observe(src, browser, case, meta, proof, tls, stage):
    code, raw = launch(src, browser, stage, case)
    try:
        report = json.loads(raw)
    except json.JSONDecodeError:
        report = {}
    row = paired.summarize(report, code, "chromium", "A", case, proof["frontendFiles"], "desktop")
    row.update(group="A", case=case, engine="chromium", view="desktop", batch=meta["batch"], run=meta["run"])
    result = rollup.verify(row, raw, tls, meta["batch"], proof)
    if case != "clients":
        checks = report.get("checks", [])
        require(
            all(c["viewport"] == {"width": 1360, "height": 840} and c["input"] == "mouse" for c in checks),
            "Wrong viewport",
        )
        result["states"] = [c["scope"] for c in checks if isinstance(c["scope"], dict)]
        if (stage / "native.json").is_file():
            result["native"] = read(stage / "native.json")
    return result


def expected_state(label):
    hint = {
        WAIT: "waiting",
        GAP: "ended",
        "INT.regen.invalid": "invalid",
        "INT.regen.replacement": "replacement",
    }.get(label, "none")
    return dict(
        messages=int(hint != "none"),
        toolRequests=0,
        toolClosed=True,
        draft=True,
        requestLocked=label == WAIT,
        regenerateLocked=label == WAIT,
        hint=hint,
    )


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def verify_row(row, case, header):
    require(
        rollup.identity(row) == ("A", case, "chromium", "desktop")
        and row["run"] == header["run"]
        and row["batch"] == header["batch"],
        "Wrong trial",
    )
    ids = row["checks"]
    gap = GAP in ids
    expected = (
        CLIENTS
        if case == "clients"
        else [*START, GAP if gap else WAIT, "INT.regen." + case, "FE3.account.scope"]
    )
    allowed = set("group case engine view passed exit checks assets browser batch run".split())
    if case != "clients":
        allowed.update(("states", "native"))
        snapshots = [expected_state(k) for k in ids if k not in (START[2], "FE3.account.scope")]
        require(same(row["states"], snapshots), "Incorrect UI state")
        if "native" in row or row["exit"] == 0:
            counts = dict.fromkeys(
                (
                    "turn/start",
                    "thread/goal/set",
                    "thread/goal/clear",
                    "thread/settings/update",
                    "config/read",
                    "config/value/write",
                    "update_plan",
                ),
                0,
            )
            counts["turn/steer"] = 1
            require(same(row.get("native"), dict(counts=counts, steers=[0, 0, 0, 1, 1])), "Unexpected write")
    require(
        type(row["exit"]) is int
        and type(row["passed"]) is bool
        and type(row["assets"]) is bool
        and ids == expected[: len(ids)]
        and ("browser" not in row or re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,4}", row["browser"])),
        "Unexpected browser evidence",
    )
    if row["exit"] == 0:
        require(
            ids == expected and row["assets"] and "browser" in row and row["passed"] != gap,
            "Incomplete probe",
        )
    if not row["passed"]:
        allowed.update(("failure", "reason", "boundary", "line"))
        require(
            row["failure"] in {*expected, GAP, WAIT, "start", "login", "unverified"}
            and type(row.get("line", 0)) is int
            and row["reason"] in ("assertion", "timeout", "fixture-or-report", "gap-reproduced")
            and (row["reason"] == "gap-reproduced") == (row["exit"] == 0 and gap)
            and (not gap or row["failure"] == GAP),
            "Invalid failure",
        )
        if "boundary" in row:
            boundary = row["boundary"]
            require(
                set(boundary) == {"errors", "blocked"}
                and set(boundary["errors"]) <= rollup.PAGE_ERRORS
                and all(
                    type(x) is int and x >= 0 for x in [boundary["blocked"], *boundary["errors"].values()]
                ),
                "Invalid browser error counters",
            )
    require(set(row) <= allowed and (not row["passed"] or row["exit"] == 0), "Invalid result")


def verify(data):
    base = metadata(data["number"])
    require(same({k: v for k, v in data.items() if k != "cases"}, base), "Changed inputs")
    rows = data["cases"]
    expected = ("clients", *VARIANTS) if rows and rows[0]["passed"] else ("clients",)
    require(len(rows) == len(expected), "Missing observations")
    for row, case in zip(rows, expected, strict=True):
        verify_row(row, case, base)


def run(args):
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use a non-root private venv")
    os.umask(0o077)
    matrix = args.matrix.resolve(strict=True)
    browser = args.browsers.resolve(strict=True)
    output = args.output.absolute()
    require(
        output == output.resolve()
        and not any(output.is_relative_to(p) for p in (matrix, browser, ROOT, sys.prefix)),
        "Provide a new private directory",
    )
    pins, original = inputs(args.batch)
    meta = metadata(args.batch)
    source = paired.context(matrix, pins)
    target, proof = paired.checked_group(matrix, source, "A")
    version, selected, freeze = source
    require(
        all(version[key] == original[key] for key in ("batch", "branches", "framework"))
        and selected == original["sources"]
        and freeze == {k: original[k] for k in ("batch", "versions", "snapshot")}
        and proof == original["groups"]["A"],
        "Use the published A assembly for this batch",
    )
    output.mkdir(mode=0o700)
    meta["cases"] = []
    with TemporaryDirectory(dir=output) as folder:
        src, _ = paired.prepare(Path(folder), target, version, "A", matrix, browser)
        install(src, args.batch)
        tls = rollup.tls_files(target / "frontend/dist")
        for case in ("clients", *VARIANTS):
            check_build(src, target, proof)
            with TemporaryDirectory(dir=folder) as stage:
                row = observe(src, browser, case, meta, proof, tls, Path(stage))
            check_build(src, target, proof)
            verify_row(row, case, meta)
            meta["cases"].append(row)
            print(case, row["passed"], row.get("failure", ""), flush=True)
            if case == "clients" and not row["passed"]:
                break
    verify(meta)
    with (output / "regenerate-check.json").open("x") as stream:
        print(json.dumps(meta, indent=2, sort_keys=True), file=stream)
    return int(not all(row["passed"] for row in meta["cases"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    replay = modes.add_parser("run")
    replay.add_argument("--batch", choices=tuple(MATRICES), required=True)
    replay.add_argument("matrix", type=Path)
    replay.add_argument("output", type=Path)
    replay.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    modes.add_parser("verify").add_argument("report", type=Path)
    options = parser.parse_args()
    if options.mode == "run":
        sys.exit(run(options))
    result = read(options.report)
    verify(result)
    for row in result["cases"]:
        print(row["case"], row["passed"], row.get("failure", ""))
