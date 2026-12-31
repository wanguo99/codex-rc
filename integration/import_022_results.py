"""Reconcile 022 UI results, Rust capture provenance and ordered checkpoint cases."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, ROOT, git, require
from decision_service_results import load
from evidence import checked_group, context
from import_021_results import EXPECTED
import import_022 as probe
import import_022_diagnose as diagnosis
import import_022_trigger as triggers
import import_022_window as window
from scripts.build.common import digest
import service_results

CONTRASTS = {
    "window": ("temporary_check", window, window.observe, "window"),
    "login": ("pending_check", triggers, triggers.login, "triggers/login"),
    "stop": ("pending_check", triggers, triggers.stop, "triggers/stop"),
}


def exact(value, expected):
    require(
        json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True), "Different import evidence"
    )


def verify_ui(row, group, proof):
    require(
        row["accepted"] is True
        and row["batch"] == probe.BATCH
        and row["group" if group == "B" else "pair"] == group,
        "Wrong UI input",
    )
    exact(row["exit"], 0)
    exact(row["observation"], EXPECTED)
    exact(row["browser"], sha256(probe.browser.first_read().encode()).hexdigest())
    for k, v in (("binary", "binarySha256"), ("web", "frontendSha256"), ("run", "run")):
        exact(row[k], proof[v])
    if group == "B":
        exact(row["phases"], ["upgraded", "offline", "verified"])
        summary = dict(row["summary"])
        summary.pop("assets")
        exact(
            summary,
            dict(
                before=24,
                after=25,
                backup=24,
                initialAuth=0,
                manualAuth=1,
                afterRestart=2,
                epochs=2,
                unchangedPassword=True,
                oldSessionRevoked=True,
            ),
        )
    else:
        exact(row["fixture"], probe.VERIFY)


def verify_markers(log, case, status):
    cases = re.findall(r"^PASS import recovery (.+)$", log, re.M)
    ui = re.findall(r"^INT import-ui (.+)$", log, re.M)
    exact(cases, [] if status else [case or "legacy"])
    exact(ui, [] if case else ["6 1 1 0 1 0 0"])
    return cases


def failure(log):
    reasons = {
        "an incomplete operation or pending checkpoint blocks login, WSS and delayed recovery": "revalidate",
        "owner and binding checkpoint": "checkpoint",
        "no attempt before new authentication": "startup",
        "H075 cannot transfer the original grant": "transfer",
    }
    matches = [code for label, code in reasons.items() if log.rstrip().endswith("CheckFailed: " + label)]
    if (
        log.rstrip().endswith("\nTimeoutError")
        and 'second = await settled(fresh, base, "online")' in log
        and "in legacy" in log
        and "in eventually" in log
    ):
        matches.append("restartWorkspace")
    require(len(matches) == 1, "Review first failing checkpoint")
    lines = re.findall(r'test_rust_import_recovery\.py", line (\d+), in [a-z_]+', log)
    require(lines, "Missing failing line")
    return dict(point=matches[0], line=int(lines[-1]))


def observations(log):
    slots = {
        "startup": 1,
        "checkpoint": 2,
        "status": 8,
        "temporary": 2,
        "beforeLegacy": 2,
        "afterLegacy": 2,
        "legacyLogin": 2,
        "legacyWorkspace": 2,
        "afterSaved": 3,
        "publicRead": 2,
        "loginOnly": 2,
        "stopped": 2,
        "window": 5,
        "timeout": 5,
        "login": 2,
        "workspace": 2,
    }
    markers = []
    for line in log.splitlines():
        if not line.startswith("IMPORT "):
            continue
        _, step, *values = line.split()
        require(
            step in slots
            and len(values) == slots[step]
            and all(v in "01234" and len(v) == 1 for v in values),
            "Unexpected checkpoint values",
        )
        if step == "status":
            require(
                all(v in ("0", "1") for v in values[:6])
                and values[:2] != ["1", "1"]
                and values[2:4] != ["1", "1"],
                "Invalid status flags",
            )
        if step == "timeout":
            require(all(v in ("0", "1") for v in values), "Invalid timeout flags")
        markers.append([step, *map(int, values)])
    require(markers, "No checkpoint observation")
    return markers


def verify_sequence(markers, case, observe, failure):
    """Keep the event order and distinguish the three independent diagnostic branches."""
    sequence = [m[0] for m in markers]
    if observe == "stop":
        expected = ["checkpoint", "startup", "stopped"]
    elif observe == "login":
        expected = ["checkpoint", "startup", "publicRead", "login", "loginOnly", "status"]
    else:
        expected = ["startup", "login", "workspace", "status"]
        if case in ("pending_check", "temporary_check"):
            expected.insert(0, "checkpoint")
        if case == "temporary_check" and failure != "revalidate":
            expected.extend(
                [
                    "checkpoint",
                    "temporary",
                    "checkpoint",
                    "beforeLegacy",
                    "legacyLogin",
                    "afterSaved",
                    "legacyWorkspace",
                ]
            )
            if failure == "restartWorkspace" and observe == "window":
                expected.extend(["window", "timeout"])
            elif failure != "restartWorkspace":
                expected.extend(["afterLegacy", "checkpoint"])
        elif case == "pending_check" and not failure:
            expected.extend(["checkpoint", "checkpoint", "checkpoint"])
    exact(sequence, expected)


def rust(folder, pins, proof, target, manifest, case, observe):
    _, ids = probe.reviewed(["import_recovery"])
    lab = folder / "lab"
    source = git(ROOT, "show", pins[BE] + ":" + probe.FILE)
    script = lab / probe.FILE
    expected = source if case else probe.DRIVER(source).encode()
    if observe in CONTRASTS:
        expected = CONTRASTS[observe][2](source).encode()
    elif observe:
        expected = diagnosis.observe(source).encode()
    require(script.read_bytes() == expected, "Changed import suite")
    verifier = git(ROOT, "show", pins[BE] + ":scripts/rust_matrix.py")
    exact(manifest["sourceVerifier"], probe.original.VERIFIER)
    exact(
        digest(lab / "scripts/rust_matrix.py"), sha256(probe.original.verifier(verifier).encode()).hexdigest()
    )
    exact(manifest["verifier"], digest(lab / "scripts/rust_matrix.py"))
    exact(digest(lab / probe.service.CONTRACT), probe.original.CURRENT)
    if case:
        require(not (lab / "scripts/import-ui.mjs").exists(), "Unexpected browser driver")
    else:
        exact(digest(lab / "scripts/import-ui.mjs"), sha256(probe.browser.first_read().encode()).hexdigest())
    names = ["import_recovery"]
    captures = folder / "captures"
    result = folder / "result.log"
    rows, facts = service_results.attempt(
        captures, result, proof["binarySha256"], ids, names, probe.service.INVENTORY
    )
    exact(list(rows), names)
    status = manifest["exit"]
    exact(rows["import_recovery"]["exit"], status)
    summary = service_results.summarize(ids, names, [("initial", rows, facts)])
    data = load(folder / "service.json")
    exact(data["pins"], pins)
    exact(data["batch"], probe.BATCH)
    exact(data["pair"], "D")
    exact(data["suites"], names)
    exact(data["matrixSource"], [pins[BE], pins[FE], digest(target / "backend/build-evidence.json")])
    exact(data["exit"], status)
    exact(data["log"], digest(result))
    exact(data["results"], summary)
    for k, v in (("binary", "binarySha256"), ("web", "frontendSha256"), ("run", "run")):
        exact(data[k], proof[v])
    text = (captures / "import_recovery.log").read_text()
    cases = verify_markers(text, "stop" if observe == "stop" else case, status)
    codes = facts.get("import_recovery", [])
    extra = {}
    if status:
        require(not codes and case, "Unexpected capture or UI failure")
        extra["failure"] = failure(text)
    else:
        require(
            ["H079", "rust", "checked", 200] in codes
            or (case == "revoked" and ["H079", "rust", "rejected", 404] in codes),
            "Missing status check",
        )
    if observe:
        extra["events"] = observations(text)
        verify_sequence(extra["events"], case, observe, extra.get("failure", {}).get("point"))
    else:
        require(not re.search(r"^IMPORT ", text, re.M), "Unexpected diagnostic markers")
    if not case:
        ui = load(folder / "import-ui.json")
        exact(ui["driver"], digest(script))
        exact(ui["detail"], rows["import_recovery"]["log"])
        exact(ui["pins"], pins)
        exact(ui["log"], data["log"])
    return dict(
        cases=cases,
        fixture=digest(script),
        verifier=manifest["verifier"],
        statuses=codes,
        output=digest(result),
        **extra,
        **rows["import_recovery"],
    )


def read(folder, group, case, proof, target, pins, observe=False):
    record = load(folder / "022.json")
    attempt = record["attempt"]
    require(re.fullmatch("[0-9a-f]{32}", attempt), "Invalid attempt")
    mode = "upgrade" if group == "B" else "import"
    file = folder / "019.json"
    manifest = load(file)
    require(case in (None, *probe.CASES) and (not observe or case in probe.NEW), "Unknown case")
    entry = diagnosis if observe else probe
    if observe in CONTRASTS:
        require(case == CONTRASTS[observe][0], "Wrong contrast")
        entry = CONTRASTS[observe][1]
    else:
        require(type(observe) is bool, "Unknown observation")
    status = record["exit"]
    require(type(status) is int and status in ((0, 1) if case else (0,)), "Review case result")
    exact(
        record,
        dict(
            attempt=attempt,
            batch=probe.BATCH,
            group=group,
            scenarios=[case or mode],
            inventory=probe.original.CURRENT,
            fixture=probe.VERIFY,
            selector=sha256(
                (probe.register(case) if case else probe.browser.first_read()).encode()
            ).hexdigest(),
            manifest=digest(file),
            entry=digest(Path(entry.__file__)),
            exit=status,
        ),
    )
    exact(manifest["batch"], probe.BATCH)
    exact(manifest["pins"], pins)
    exact(manifest["groups"], [group])
    exact(manifest["exit"], status)
    exact(manifest["mode"], mode)
    exact(manifest["contract"], probe.original.CURRENT)
    files = ["upgrade.json"] if group == "B" else ["service.json"] + ([] if case else ["import-ui.json"])
    exact(manifest["evidence"], {name: digest(folder / name) for name in files})
    item = dict(
        attempt=attempt,
        group=group,
        run=proof["run"],
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        manifest=digest(file),
        record=digest(folder / "022.json"),
        files=manifest["evidence"],
        selector=record["selector"],
        case=case or mode,
        diagnostic=bool(observe),
        exit=status,
    )
    if not case:
        row = load(folder / files[-1])
        verify_ui(row, group, proof)
        item.update(observation=row["observation"])
    if group == "B":
        stem = folder / "B-upgrade-chromium-desktop"
        output = stem.with_suffix(".out")
        errors = stem.with_suffix(".err")
        exact(row["log"], digest(output))
        exact(row["errors"], digest(errors))
        exact(row["client"], digest(ROOT / "integration/target_019_service_upgrade.py"))
        exact(row["summary"]["assets"], probe.original.sandbox.tls_files(target / "frontend/dist"))
        text = output.read_text()
        exact(re.findall(r"^PHASE (.*)$", text, re.M), row["phases"])
        for marker, field in (("UI", "observation"), ("MIGRATION", "summary")):
            exact([json.loads(s) for s in re.findall(r"^" + marker + r" (.*)$", text, re.M)], [row[field]])
        item.update(
            phases=row["phases"],
            summary=row["summary"],
            client=row["client"],
            output=digest(output),
            errors=digest(errors),
        )
    else:
        item.update(service=rust(folder, pins, proof, target, manifest, case, observe))
    return item


def archive(matrix, root):
    pins, _ = probe.reviewed(probe.original.IDENTITY)
    src = context(matrix, pins)
    require(src[0]["batch"] == probe.BATCH, "Wrong freeze")
    groups = {g: checked_group(matrix, src, g) for g in "BD"}
    rows = [read(root / g, g, None, groups[g][1], groups[g][0], pins) for g in "BD"]
    target, proof = groups["D"]
    for case in probe.CASES:
        rows.append(read(root / "checks" / case, "D", case, proof, target, pins))
    failures = [r for r in rows if r["case"] in probe.NEW and r["exit"]]
    for prior in failures:
        case = prior["case"]
        diagnostic = read(root / "probes" / case, "D", case, proof, target, pins, True)
        rows.append(dict(diagnostic, first=prior["attempt"]))
    contrasts = []
    for name, (case, module, _, folder) in CONTRASTS.items():
        prior = next((r for r in rows if r["case"] == case and r["diagnostic"]), None)
        if not prior or not prior["exit"]:
            continue
        row = read(root / folder / case, "D", case, proof, target, pins, name)
        contrasts.append(
            dict(
                row,
                contrast=name,
                first=prior["first"],
                prior=prior["attempt"],
                entry=digest(Path(module.__file__)),
            )
        )
    interrupted = []
    first_stage = root / "diagnose" / "stale_operation"
    if first_stage.exists():
        retry = root / "probes" / "stale_operation"
        error = first_stage / "interrupted.json"
        plan = first_stage / "plan.json"
        exact(load(error), {"reason": "ValueError", "unverified": {"import_recovery": {}}})
        exact(digest(plan), digest(retry / "plan.json"))
        exact(digest(first_stage / "lab" / probe.FILE), digest(retry / "lab" / probe.FILE))
        for name in ("result.log", "captures", "service.json", "022.json"):
            require(not (first_stage / name).exists(), "Unexpected prior execution")
        interrupted.append(
            dict(
                group="D",
                case="stale_operation",
                stage="diagnosticPreparation",
                launched=False,
                plan=digest(plan),
                record=digest(error),
                fixture=digest(first_stage / "lab" / probe.FILE),
            )
        )
    require(len({r["attempt"] for r in rows + contrasts}) == len(rows + contrasts), "Duplicate run")
    return dict(
        batch=probe.BATCH,
        pins=pins,
        entry=digest(Path(probe.__file__)),
        diagnostic=digest(Path(diagnosis.__file__)),
        contract=probe.original.CURRENT,
        originalFixture=probe.VERIFY,
        originalVerifier=probe.original.VERIFIER,
        interrupted=interrupted,
        contrasts=contrasts,
        rows=rows,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "root", "output"):
        cli.add_argument(name, type=Path)
    a = cli.parse_args()
    record = archive(a.matrix.absolute(), a.root.absolute())
    with a.output.open("x") as stream:
        print(json.dumps(record, indent=2), file=stream)
    raise SystemExit(int(any(r["exit"] for r in record["rows"] + record["contrasts"])))
