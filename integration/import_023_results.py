"""Revalidate each 023 D service receipt, without counting the old fifth attempt as a passing case."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, ROOT, git, require
from decision_service_results import load
from evidence import checked_group, context
import import_023 as probe
import import_023_controls as diagnostic
from import_022_results import exact
from scripts.build.common import digest
import service_results

PUBLIC = ROOT / "docs/acceptance/023/matrix.json"
PRIOR = ROOT / "docs/acceptance/022"
EXPECTED = {
    "login": [
        ["checkpoint", 1, 1],
        ["startup", 0],
        ["publicRead", 0, 0],
        ["login", 0, 0],
        ["loginOnly", 0, 0],
        ["status", 1, 0, 1, 0, 0, 0, 0, 0],
        ["checkpoint", 1, 1],
        ["checkpoint", 0, 0],
        ["checkpoint", 0, 0],
    ],
    "stop": [["checkpoint", 1, 1], ["startup", 0], ["stopped", 0, 0]],
    "account": [["initial", 1, 0, 0], ["changed", 1, 1, 1, 1], ["restart", 1, 1, 1]],
    "spare": [
        ["manual", 3, 3, 0, 2, 2],
        ["before", 3, 3, 0, 2, 2],
        ["after", 4, 4, 0, 3, 3],
        ["recovered", 1, 1, 1],
    ],
    "exhausted": [
        ["checkpoint", 1, 1],
        ["startup", 0],
        ["login", 0, 0],
        ["workspace", 0, 0],
        ["status", 1, 0, 1, 0, 0, 0, 0, 0],
        ["checkpoint", 1, 1],
        ["temporary", 1, 1],
        ["checkpoint", 1, 1],
        ["beforeLegacy", 1, 1],
        ["legacyLogin", 2, 2],
        ["afterSaved", 0, 3, 3],
        ["legacyWorkspace", 3, 3],
        ["window", 4, 4, 0, 3, 3],
        ["timeout", 1, 0, 1, 0, 0],
    ],
}


def observed(log, mode):
    events = []
    for line in log.splitlines():
        if not line.startswith(("IMPORT ", "MARGIN ")):
            continue
        prefix, name, *values = line.split()
        require(
            prefix == ("MARGIN" if mode == "spare" else "IMPORT")
            and name in {event[0] for event in EXPECTED.get(mode, [])}
            and all(len(v) == 1 and v in "01234" for v in values),
            "Unrecognized marker",
        )
        events.append([name, *map(int, values)])
    return events


def verify_case(log, mode, case, status, codes):
    markers = re.findall(r"^PASS import recovery (.+)$", log, re.M)
    exact(markers, [] if status else ["stop" if mode == "stop" else case])
    events = observed(log, mode)
    outcome = dict(events=events, cases=markers, statuses=codes)
    if status:
        require(not codes, "Unexpected successful capture")
        lines = re.findall(r'test_rust_import_recovery\.py", line (\d+), in [a-z_]+', log)
        why = "timeout" if log.rstrip().endswith("\nTimeoutError") else "failed"
        if mode == "exhausted" and why == "timeout":
            require(
                'second = await settled(fresh, base, "online")' in log and "in eventually" in log,
                "Different failing step",
            )
            exact(events, EXPECTED[mode])
            why = "restartWorkspace"
        outcome["failure"] = dict(point=why, line=int(lines[-1]) if lines else None)
        return outcome
    exact(events, EXPECTED.get(mode, []))
    require(mode != "exhausted", "Review unexpected fifth ordinary connection")
    for op in ("H020", "H027", "H079"):
        wanted = ["rejected", 404] if case == "revoked" and op == "H079" else ["checked", 200]
        require([op, "rust", *wanted] in codes, "Missing login or status")
    if case == "revoked":
        require(["H079", "python", "rejected", 404] in codes, "Missing revoked rollback")
    if case == "legacy_stop" or mode == "stop":
        require(["H063", "python", "checked", 200] in codes, "Missing explicit stop")
    manual = case not in (*probe.previous.CONTROLS, "cleared_check") and mode != "stop"
    exact(
        [row for row in codes if row[:2] == ["H075", "rust"]],
        [["H075", "rust", "checked", 202]] if manual else [],
    )
    return outcome


def origin(mode, fingerprint):
    if mode not in ("exhausted", "spare"):
        return {}
    if mode == "exhausted":
        source = load(PRIOR / "import.json")
        (previous,) = [r for r in source["contrasts"] if r["contrast"] == "window"]
    else:
        source = load(PRIOR / "import-margin.json")
        (previous,) = [r for r in source["rows"] if r["case"] == "temporary_check"]
    exact(source["pins"][BE], diagnostic.HISTORICAL)
    exact(previous["service"]["fixture"], fingerprint)
    exact(previous["exit"], 1)
    return dict(previousInput=previous["attempt"], fixtureCommit=diagnostic.HISTORICAL)


def read(folder, mode, descriptor, pins, ids, target, proof):
    case, adapt = descriptor
    raw = git(ROOT, "show", pins[BE] + ":" + probe.FILE)
    script = adapt(raw).encode() if adapt else raw
    fingerprint = sha256(script).hexdigest()
    probe.checked(folder / "lab", fingerprint)
    info = load(folder / "023.json")
    attempt = info["attempt"]
    status = info["exit"]
    require(re.fullmatch("[0-9a-f]{32}", attempt) and type(status) is int and status in (0, 1), "Bad receipt")
    manifest = folder / "service.json"
    exact(
        info,
        dict(
            batch=probe.BATCH,
            group="D",
            attempt=attempt,
            case=case,
            mode=mode,
            diagnostic=bool(adapt),
            fixture=fingerprint,
            verifier=probe.VERIFIER,
            selector=sha256(probe.REGISTER(case).encode()).hexdigest(),
            entry=digest(Path(diagnostic.__file__ if adapt else probe.__file__)),
            runner=digest(Path(probe.__file__)),
            manifest=digest(manifest),
            exit=status,
        ),
    )
    plan = load(folder / "plan.json")
    names = [probe.SUITE]
    exact(
        plan,
        dict(
            batch=probe.BATCH,
            pins=pins,
            pair="D",
            run=proof["run"],
            binary=proof["binarySha256"],
            web=proof["frontendSha256"],
            inventory=probe.INVENTORY,
            matrixSource=[pins[BE], pins[FE], digest(target / "backend/build-evidence.json")],
            runner=probe.service.DRIVER,
            tool=digest(Path(probe.service.__file__)),
            suites=names,
        ),
    )
    captures = folder / "captures"
    log = folder / "result.log"
    rows, facts = service_results.attempt(captures, log, plan["binary"], ids, names, probe.INVENTORY)
    summary = service_results.summarize(ids, names, [("initial", rows, facts)])
    exact(load(manifest), dict(plan, log=digest(log), results=summary, exit=status))
    row = rows[probe.SUITE]
    exact(row["exit"], status)
    transcript = (captures / "import_recovery.log").read_text()
    detail = verify_case(transcript, mode, case, status, facts.get(probe.SUITE, []))
    return dict(
        info,
        **origin(mode, fingerprint),
        record=digest(folder / "023.json"),
        output=digest(log),
        service=dict(row, **detail),
    )


def archive(matrix, root):
    pins, ids = probe.reviewed()
    src = context(matrix, pins)
    require(src[0]["batch"] == probe.BATCH, "Wrong freeze")
    target, proof = checked_group(matrix, src, "D")
    receipt = load(PUBLIC)
    require(
        receipt["partial"] is True
        and set(receipt["groups"]) == {"B", "D"}
        and receipt["batch"] == probe.BATCH,
        "Review scope",
    )
    exact(receipt["groups"]["D"], proof)
    rows = []
    first = {}
    for section, jobs in (("stock", probe.STOCK), ("controls", diagnostic.CONTROLS)):
        base = root / section
        exact(sorted(p.name for p in base.iterdir()), sorted(jobs))
        for mode, descriptor in jobs.items():
            row = read(base / mode, mode, descriptor, pins, ids, target, proof)
            if section == "stock":
                first[row["case"]] = row["attempt"]
            else:
                row["stock"] = first[row["case"]]
            rows.append(row)
    require(len(set(row["attempt"] for row in rows)) == len(rows), "Duplicate attempt")
    return dict(
        partial=True,
        group="D",
        batch=probe.BATCH,
        pins=pins,
        matrix=digest(PUBLIC),
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        run=proof["run"],
        inventory=probe.INVENTORY,
        contract=probe.CONTRACT,
        verifier=probe.VERIFIER,
        fixture=probe.VERIFY,
        rows=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "root", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    data = archive(args.matrix.absolute(), args.root.absolute())
    with args.output.open("x") as output:
        print(json.dumps(data, indent=2), file=output)
    raise SystemExit(int(any(row["exit"] for row in data["rows"])))
