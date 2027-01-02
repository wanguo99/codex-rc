"""Observe 010 keyboard and rename checks and reuse unchanged 009 response and touch counters."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

from batch import BE, ROOT, git, read_pins, require
from candidate_series import joint_sources
from channel_results import candidate_inputs, fresh_copies
import candidate_timing_order as edge
import candidate_timing_target as rename
from protocol_review_inputs import verify_service
from scripts.build.common import digest
import service_lab
from service_results import attempt, routes, service_catalog
import timing_review as probe

BOOK = ROOT / "docs/acceptance/010"
SOURCE = BOOK.parent / "009/timing.json"
MODES = {
    "late": ("timing", "timing"),
    "chat_controls": ("timing", "timing", "hit", "body", "clear", "stable"),
    "order_keys": ("edge", "edge"),
    "target_browser": ("rename", "rename"),
}
ADDITIONAL = {
    "order_keys": (edge, "68385b68d7ec79a0966486d392c457d8029445590c79bfca0f90814bef8ac3ed"),
    "target_browser": (rename, "4bee5a4bd358eec2169e201303a16f5963228eba8fdc9b91a78be91b749d9762"),
}
STEPS = {
    "late": [
        "PASS " + side + " Chromium delivery, hide, close, timeout, logout and account switch"
        for side in ("Python", "Rust")
    ],
    "chat_controls": [
        "PASS " + side + " " + mode for mode in ("controls", "disabled") for side in ("Python", "Rust")
    ],
}


def schedule(receipt):
    """Only a recorded initial failure followed by an independent original retry is eligible."""
    work = []
    for case, modes in MODES.items():
        if case in receipt["initialFailures"]:
            rows = receipt["attempts"][case]
            require(
                len(rows) >= 2
                and rows[0]["exit"]
                and rows[0]["mode"] == "initial"
                and rows[1]["mode"] == "repeat",
                "Missing original timing failure and repeat",
            )
            work.extend((case, mode, i) for i, mode in enumerate(modes, 1))
    require(work, "No applicable timing failure")
    return work


def script(pins, case, mode):
    require(mode in MODES[case] and pins[BE] == service_lab.BASE08, "Wrong timing measurement")
    if case in ADDITIONAL:
        module, expected = ADDITIONAL[case]
        raw = git(ROOT, "show", pins[BE] + ":" + module.FILE)
        measured = module.script(raw)
        require(sha256(measured).hexdigest() == expected, "Review changed measurement")
        return module.FILE, raw, measured
    require(
        digest(Path(probe.__file__)) == "383aecdac86f9b80a1a83edf7651b775c650fb6a3dc6adf3bf3217d7d4038e01"
        and digest(SOURCE) == "c5d926f7efef2536fa78eae10dfb879137066abf371c8bcf870cce9ae3e45f17",
        "Review changed timing methods",
    )
    path = "scripts/" + probe.SCRIPTS[case][0]
    raw = git(ROOT, "show", pins[BE] + ":" + path)
    data = probe.observe(case, raw, *probe.MODES[mode]).encode()
    # Only use the old probe digests. No prior verdicts or counts are carried over.
    reviewed = {
        row["probe"] for row in json.loads(SOURCE.read_bytes()) if row["case"] == case and row["mode"] == mode
    }
    require(reviewed == {sha256(data).hexdigest()}, "Different diagnostic program")
    return path, raw, data


def counts(case, mode, raw, code):
    if case in ADDITIONAL:
        return ADDITIONAL[case][0].result(raw, code)
    data = probe.evidence(case, raw, code, probe.MODES[mode][0])
    finished = [s for s in raw.splitlines() if s.startswith(("PASS Python ", "PASS Rust "))]
    require(finished == STEPS[case][: data["complete"]], "Incomplete or repeated phase")
    if case == "chat_controls":
        suffix = " synced revisions, no native writes"
        require(
            sum(s.startswith("PASS two Chromium devices, ") and s.endswith(suffix) for s in raw.splitlines())
            == len(finished),
            "Incomplete control checks",
        )
    return data


def execute(matrix, path, group, target, folder, case, measured, browsers):
    opts = SimpleNamespace(
        pins=path,
        matrix=matrix,
        folder=folder,
        pair=group,
        browsers=browsers,
        group=None,
        suite=[case],
        jobs=1,
        stage_only=True,
        adapt=False,
        engine=None,
        legacy_markers=False,
        synthetic_paste=False,
        observe_close=False,
    )
    require(service_lab.run(opts) == 0, "Cannot stage diagnostic")
    lab = folder / "lab"
    name, original, instrumented = measured
    require((lab / name).read_bytes() == original, "Wrong initial timing driver")
    (lab / name).write_bytes(instrumented)
    cmd = [
        lab / ".venv/bin/python",
        "-B",
        "scripts/rust_regression.py",
        target / "backend/codex-rc",
        "--jobs",
        "1",
        "--frontend",
        lab / "frontend",
        "--browsers",
        browsers,
        "--output",
        folder / "captures",
        "--suite",
        case,
    ]
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        HOME=str(folder),
        TMPDIR=str(folder),
        PYTHONDONTWRITEBYTECODE="1",
    )
    with (folder / "result.log").open("xb") as log:
        return subprocess.run(
            cmd, cwd=lab, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        ).returncode


def verify(folder, pins, receipt, proof, case, mode, index, measured):
    name, original, instrumented = measured
    lab = folder / "lab"
    require((lab / name).read_bytes() == instrumented, "Probe changed")
    captures = folder / "captures"
    candidate_inputs(captures, pins, proof, [case], False, {})
    log = folder / "result.log"
    rows, _ = attempt(captures, log, proof["binarySha256"], routes(pins), [case], service_catalog(pins))
    row = rows[case]
    data = counts(case, mode, (captures / (case + ".log")).read_text(), row["exit"])
    return dict(
        batch=receipt["batch"],
        group=receipt["group"],
        run=proof["run"],
        case=case,
        mode=mode,
        index=index,
        original=sha256(original).hexdigest(),
        probe=sha256(instrumented).hexdigest(),
        initial=receipt["attempts"][case][0]["log"],
        repeat=receipt["attempts"][case][1]["log"],
        sequence=digest(log),
        log=row["log"],
        **data,
    )


def original_attempts(matrix, receipt, case, folders):
    """Re-read both original records without projecting any diagnostic counts onto them."""
    require(len(folders) == 2, "Supply original and retry captures")
    fresh_copies(matrix, folders)
    module = ADDITIONAL[case][0]
    rows = receipt["attempts"][case]
    original = []
    for folder, row in zip(folders, rows[:2], strict=True):
        path = folder / "captures" / (case + ".log")
        require(
            digest(path) == row["log"] and digest(folder / "lab" / module.FILE) == module.DRIVER,
            "Different original source",
        )
        original.append(module.result(path.read_text(), row["exit"], measured=False))
    return original


def main(a):
    os.umask(0o077)
    matrix = a.matrix.resolve(strict=True)
    path, batch, _ = joint_sources("010", matrix)
    pins = read_pins(path)
    matrix_doc = json.loads((BOOK / "matrix.json").read_bytes())
    proof = matrix_doc["groups"][a.group]
    target = matrix / "output" / proof["profile"] / "target"
    file = BOOK / ("service-" + a.group + ".json")
    receipt = json.loads(file.read_bytes())
    verify_service(receipt, matrix_doc, pins, a.group, service_lab.suite_names(pins))
    work = schedule(receipt)
    before = {}
    for case, folders in (("order_keys", a.order), ("target_browser", a.rename)):
        if case in receipt["initialFailures"]:
            before[case] = original_attempts(matrix, receipt, case, folders)
        else:
            require(not folders, "Unexpected original capture")
    private = a.folder.absolute()
    require(
        receipt["batch"] == batch
        and private == private.resolve()
        and not private.is_relative_to(ROOT)
        and not private.is_relative_to(matrix)
        and not private.is_relative_to("/tmp"),
        "Use separate private scratch",
    )
    if a.action == "run":
        private.mkdir(mode=0o700)
    else:
        require(a.output and not a.output.exists(), "Choose a fresh output")
    records, folders = [], []
    for case, mode, index in work:
        folder = private / f"{case}-{index}-{mode}"
        measured = script(pins, case, mode)
        if a.action == "run":
            code = execute(
                matrix, path, a.group, target, folder, case, measured, a.browsers.resolve(strict=True)
            )
        fresh_copies(matrix, [*folders, folder])
        folders.append(folder)
        row = verify(folder, pins, receipt, proof, case, mode, index, measured)
        if case in before:
            row["originalAttempts"] = before[case]
        require(digest(target / "backend/codex-rc") == proof["binarySha256"], "Executable changed")
        record = folder / "observation.json"
        if a.action == "run":
            require(row["exit"] == code, "Changed process status")
            with record.open("x") as stream:
                print(json.dumps(row, indent=2, sort_keys=True), file=stream)
        else:
            saved = json.loads(record.read_bytes())
            require(json.dumps(row, sort_keys=True) == json.dumps(saved, sort_keys=True), "Different counts")
        records.append(row)
        print(case, mode, index, row["exit"], row["complete"], row.get("counts"), flush=True)
    require({p.name for p in private.iterdir()} == {p.name for p in folders}, "Different attempt set")
    if a.action == "verify":
        with a.output.open("x") as stream:
            print(json.dumps(records, sort_keys=True, indent=2), file=stream)
        return 0
    return int(any(row["exit"] for row in records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["run", "verify"])
    parser.add_argument("matrix", type=Path)
    parser.add_argument("group", choices=["C", "D"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--order", type=Path, nargs=2, metavar=("FIRST", "RETRY"), default=[])
    parser.add_argument("--rename", type=Path, nargs=2, metavar=("FIRST", "RETRY"), default=[])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(main(parser.parse_args()))
