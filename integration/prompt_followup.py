"""Separate 007 Chromium desktop observation of both explicit follow-up prompt saves."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import paired
import rollup
from scripts.build.common import digest, git, read, require

ROOT = paired.ROOT
PINS = ROOT / "integration/batches/007.json"
ARCHIVE = ROOT / "docs/acceptance/007"
MATRIX = "59ca50adfe042d10b999dbb90702586a1a637bbe538f25843c8865e282e9c448"
SCRIPT = "scripts/frontend_acceptance/fe13_prompt_pair.mjs"
SERVER = "473d933df806847c0b87bd6a81ad5534328922fabc6adfbb349cc0bba6e4f03d"
CASES = ("clients", "prompt-server")
PREFIX = [
    "INT.prompt.first.1",
    "INT.prompt.first.2",
    "INT.prompt.replies",
    "W15-158.direct",
    "W15-131.recheck",
]
SCOPE = ["FE3.account.scope"] * 2
CLIENTS = (
    "FE7-devices W18-660 FE7-replay W18-272 FE7-read FE7-reconnect W18-764 W18-631 "
    "W18-765 W18-647 W18-768 FE7-cancel FE7-expired"
).split() + SCOPE
TRACE = "INT.prompt.followup."
CHECK = "W15-165.followup"
EXPECTED = [
    *PREFIX,
    TRACE + "1",
    CHECK + "1",
    TRACE + "2",
    CHECK + "2",
    *SCOPE,
]
REQUESTS = {
    1: ["GET", "GET", "PUT", "PUT"],
    2: ["GET", "GET", "PUT", "GET", "GET", "PUT"],
}
BASE_FIELDS = set("group case engine view passed exit checks assets browser batch run".split())
FAIL_FIELDS = {"reason", "failure", "line", "boundary"}
DERIVED = {"device", "get", "put", "editorClosed", "editorAfterShortCircuit"}

# Keep the original wait, response assertions, server order and W15-165 verdict.
# If the first predicate fails, freeze the traffic before observing the skipped editor.
ORIGINAL = """        check(
          'W15-165.followup' + index,
          same(await choices.allTextContents(), items) &&
            !(await editor.count()) &&
            same(
              traffic,
              index === 1 ? ['GET', 'GET', 'PUT', 'PUT'] : ['GET', 'GET', 'PUT', 'GET', 'GET', 'PUT'],
            ),"""
OBSERVE = """        const list = same(await choices.allTextContents(), items)
        const editors = list ? await editor.count() : null
        const methods = traffic.map(m => m === 'GET' || m === 'PUT' ? m : 'other')
        const order = same(
          traffic, index === 1 ? ['GET', 'GET', 'PUT', 'PUT'] : ['GET', 'GET', 'PUT', 'GET', 'GET', 'PUT']
        )
        check('INT.prompt.followup.' + index, true, {
          list, editors: editors ?? await editor.count(), order, methods, beforeSave, beforeSubmit
        })
        check(
          'W15-165.followup' + index,
          list && !editors && order,"""


def install(src):
    require(not (src / ".git").exists(), "Expected an isolated test copy")
    paired.additional_observation(src, CASES)
    path = src / SCRIPT
    require(digest(path) == SERVER, "Review changed prompt-server probe")
    text = path.read_text()
    save = "      async function save() {"
    submit = "        const [result] = await Promise.all([response('PUT'), activate(submit)])"
    for before, after in (
        (save, save + "\n        const beforeSave = traffic.length"),
        (submit, "        const beforeSubmit = traffic.length\n" + submit),
        (ORIGINAL, OBSERVE),
    ):
        require(text.count(before) == 1, "Unknown follow-up assertion")
        text = text.replace(before, after)
    path.write_text(text)
    return digest(path)


def detail(index, raw):
    require(set(raw) == {"list", "editors", "order", "methods", "beforeSave", "beforeSubmit"}, "Extra sample")
    methods = raw["methods"]
    require(
        type(methods) is list
        and all(m in ("GET", "PUT", "other") for m in methods)
        and type(raw["list"]) is bool
        and raw["order"] is (methods == REQUESTS[index])
        and all(type(raw[k]) is int and raw[k] >= 0 for k in ("editors", "beforeSave", "beforeSubmit"))
        and raw["beforeSave"] <= raw["beforeSubmit"] <= len(methods),
        "Invalid follow-up observation",
    )
    return dict(
        **raw,
        device=index,
        get=methods.count("GET"),
        put=methods.count("PUT"),
        editorClosed=raw["editors"] == 0,
        editorAfterShortCircuit=not raw["list"],
    )


def inspect(row, samples):
    """Check the original stage and the three predicates independently, also after a failure."""
    ids = row["checks"]
    require(
        len(samples) <= 2
        and [s for s in ids if s.startswith(TRACE)] == [TRACE + str(i + 1) for i in range(len(samples))],
        "Missing or repeated follow-up",
    )
    if not samples and not row["passed"]:
        require(
            not any(i.startswith(CHECK) for i in [*ids, row.get("failure", "")]), "Missing follow-up sample"
        )
        return []
    require(
        ids == EXPECTED[: len(ids)] and (not row["passed"] or ids == EXPECTED), "Mixed follow-up sequence"
    )
    result = []
    for index, raw in enumerate(samples, 1):
        item = detail(index, raw)
        stage = CHECK + str(index)
        passed = item["list"] and item["editorClosed"] and item["order"]
        require(passed == (stage in ids), "Observation contradicts W15-165")
        if not passed:
            require(row.get("failure") == stage and not row["passed"], "Missing original failure")
        result.append(item)
    if row.get("failure", "").startswith(CHECK):
        require(TRACE + row["failure"][-1] in ids, "Missing W15-165 observation")
    return result


def metadata():
    path = ARCHIVE / "matrix.json"
    require(digest(path) == MATRIX, "Expected the frozen 007 matrix")
    matrix = read(path)
    pins = paired.read_pins(PINS)
    require(pins == {k: v["commit"] for k, v in matrix["branches"].items()}, "Changed 007 inputs")
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / SCRIPT
        script.parent.mkdir(parents=True)
        script.write_bytes(git(ROOT, "show", pins[paired.FE] + ":" + SCRIPT))
        diagnostic = install(Path(tmp))
    return dict(
        number="007",
        batch=matrix["batch"],
        matrix=MATRIX,
        engine="chromium",
        view="desktop",
        purpose="prompt-followup",
        promptServer=SERVER,
        diagnostic=diagnostic,
        tools={
            f: digest(Path(__file__).with_name(f))
            for f in ("prompt_followup.py", "paired.py", "explain.py", "current_pairs.py", "rollup.py")
        },
        builds={
            g: {k: matrix["groups"][g][k] for k in ("run", "frontendSha256", "binarySha256")} for g in "BD"
        },
    )


def observe(src, env, raw, group, target, proof, case, batch):
    binary = target / "backend/codex-rc"
    row = paired.probe(src, env, binary, raw, group, case, "chromium", "desktop", proof["frontendFiles"])
    row.update(batch=batch, run=proof["run"])
    body = (raw / f"{group}-{case}-chromium-desktop.out").read_bytes()
    result = rollup.verify(row, body, rollup.tls_files(target / "frontend/dist"), batch, proof)
    if case == CASES[1]:
        checks = json.loads(body)["checks"] if result["assets"] else []
        require(
            all(c["viewport"] == {"width": 1360, "height": 840} and c["input"] == "mouse" for c in checks),
            "Expected desktop input",
        )
        result["followups"] = inspect(row, [c["scope"] for c in checks if c["id"].startswith(TRACE)])
    return result


def check_build(src, target, proof):
    require(
        paired.manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"]
        and digest(target / "backend/codex-rc") == proof["binarySha256"],
        "Modified program",
    )


def run(args):
    require(__debug__ and os.geteuid() and sys.platform == "linux", "Use an unprivileged Linux account")
    os.umask(0o077)
    output = args.directory.absolute()
    root = args.matrix.absolute()
    require(
        output == output.resolve() and not any(output.is_relative_to(p) for p in (ROOT, root, sys.prefix)),
        "Use a fresh private directory",
    )
    data = metadata()
    source = paired.context(root, paired.read_pins(PINS))
    require(source[0]["batch"] == data["batch"], "Wrong batch")
    output.mkdir(mode=0o700)
    rows = data["observations"] = []
    for group in "BD":
        target, proof = paired.checked_group(root, source, group)
        require(all(proof[k] == v for k, v in data["builds"][group].items()), "Changed 007 build")
        with TemporaryDirectory(dir=output) as tmp:
            src, env = paired.prepare(Path(tmp), target, source[0], group, root, args.browsers)
            require(install(src) == data["diagnostic"], "Changed diagnostic")
            raw = paired.private(Path(tmp) / "raw")
            for case in CASES:
                check_build(src, target, proof)
                row = observe(src, env, raw, group, target, proof, case, data["batch"])
                rows.append(row)
                if not row["passed"]:
                    break
            check_build(src, target, proof)
    verify(data)
    with (output / "prompt-followup.json").open("x") as stream:
        print(json.dumps(data, sort_keys=True, indent=2), file=stream)
    return int(not all(row["passed"] for row in rows))


def verify(data):
    """Recompute the saved counters and original verdicts without starting a service."""
    header = metadata()
    require({k: v for k, v in data.items() if k != "observations"} == header, "Mixed diagnostic or build")
    rows = iter(data["observations"])
    for group in "BD":
        for case in CASES:
            row = next(rows, None)
            require(
                row
                and rollup.identity(row) == (group, case, "chromium", "desktop")
                and row["batch"] == header["batch"]
                and row["run"] == header["builds"][group]["run"],
                "Missing or mixed attempt",
            )
            require(
                type(row["passed"]) is bool
                and type(row["exit"]) is int
                and type(row["assets"]) is bool
                and (not row["assets"] or re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,4}", row.get("browser", "")))
                and (
                    (row["assets"] and row["exit"] == 0 and "failure" not in row)
                    if row["passed"]
                    else row.get("reason") in ("assertion", "timeout", "fixture-or-report")
                    and "failure" in row
                ),
                "Invalid verdict",
            )
            fields = BASE_FIELDS | (set() if row["passed"] else FAIL_FIELDS)
            if case == CASES[1]:
                fields.add("followups")
            require(set(row) <= fields and type(row.get("line", 0)) is int, "Unexpected report fields")
            if "boundary" in row:
                boundary = row["boundary"]
                require(
                    set(boundary) == {"blocked", "errors"}
                    and set(boundary["errors"]) <= rollup.PAGE_ERRORS
                    and all(
                        type(n) is int and n >= 0 for n in (boundary["blocked"], *boundary["errors"].values())
                    ),
                    "Unexpected page boundary",
                )
            labels = CLIENTS if case == "clients" else EXPECTED
            for label in row["checks"] + [row.get("failure", "unverified")]:
                require(
                    label in labels
                    or label in ("start", "login", "unverified")
                    or re.fullmatch(
                        r"INT\.prompt\.(?:(?:lost|seed|chat|reopened)\.[12]|reads\.[12]\.[0-9]+)", label
                    ),
                    "Unexpected check label",
                )
            if case == "clients":
                require(not row["passed"] or row["checks"] == CLIENTS, "Invalid client check")
            else:
                samples = [{k: v for k, v in s.items() if k not in DERIVED} for s in row["followups"]]
                expected = inspect(row, samples)
                require(
                    json.dumps(expected, sort_keys=True) == json.dumps(row["followups"], sort_keys=True),
                    "Changed diagnostic counts",
                )
            if not row["passed"]:
                break
    require(next(rows, None) is None, "Unexpected attempts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    run_parser = modes.add_parser("run")
    run_parser.add_argument("matrix", type=Path)
    run_parser.add_argument("directory", type=Path)
    run_parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    modes.add_parser("verify").add_argument("result", type=Path)
    args = parser.parse_args()
    if args.mode == "run":
        sys.exit(run(args))
    report = read(args.result)
    verify(report)
    for record in report["observations"]:
        print(record["group"], record["case"], record["passed"], record.get("followups", []))
