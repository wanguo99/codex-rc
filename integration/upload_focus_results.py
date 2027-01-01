"""Recompute 015 upload evidence. Never start browsers or services from the collector."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
import check_014_results as previous
from engineering import tap
from historical_collectors import check_collector
from scripts.build.common import digest, read
import scope_012_results as receipt
import upload_focus as run
import upload_focus_delay as late
import upload_focus_delay_results as delayed
import upload_focus_dialog as dialog
import upload_focus_inline as inline
import upload_focus_paste as paste
import upload_focus_reads as reads
import upload_focus_reads_results as observed

BOOKS = {
    "upload-controls": ("mock", "dialog", "inline", "paste"),
    "upload-destination": ("directory", "delay", "reads"),
}
DRIVERS = {
    "directory": run,
    "mock": run,
    "dialog": dialog,
    "inline": inline,
    "paste": paste,
    "delay": late,
    "reads": reads,
}
TOOLS = {
    "upload_focus_reads.py": "4ff5ea6dc91624b9ada3e372dbb31a482c126860f7490374a95b29c4e2a8a662",
    "upload_focus_reads_results.py": "d9c3e4cdd39e928b450a46c790859b3a39472c6588079e66438e7a56108ea64a",
    "upload_focus_inline.py": "22fe7f0d642c667ef485fc3afbc91102416c19fb7c7308b1b829046bdf7b08d4",
    "upload_focus_paste.py": "8b3fa4787ea34aa72a32d7de7f5f24f1910b9ac38e6f0b4849492265dd30c763",
    "upload_focus.py": "81f9e8e9cbc0fe63d99eeea4c3dc2f8eccc796b06c0d5b6d5bd4bb38559a6789",
    "upload_focus_delay.py": "b29930eb1f08b966fb2b2982277fb74685b7faf0048b6c0db4c74b4159e02164",
    "upload_focus_dialog.py": "99b9dff7871c73a0d20ef9fee0d93709b180048915cef52a5b5aa8f41a670c10",
    "upload_focus_delay_results.py": "4fc5b7044bec2bcab1cddbf6b8360ffec00b8136be8fb46025f4e00874493127",
    "check_014_results.py": "0e82273d6591f659ca2e8def3ba01a757ddc47d2d494c9d9a76a3ec2ebbbb61a",
}
SERVE = dict(
    publicFiles=115,
    compressedFiles={"br": 83, "gzip": 83},
    manifestSha256="1eb7936f54e70dc14bd5c3263f090a4f5b2df4a646c2e3c31137dd3d392e402c",
    compressedSha256="c86ed3b261cf8e67adb952044c5fa3c99f88ac6b4e7b64f55324df7ba76a1aa3",
)
SUITES = {
    "catalog": previous.PUBLISHED + previous.SILENT,
    "composer": [
        "overflow offers only excess originals, respects cancel and uploads in order without sending",
        "project multi-select stops at the first failed upload",
        "configured limits reach the composer and Escape dismisses the overflow prompt",
        "file paste via button keeps named text files and native items-only overflow needs confirmation",
    ],
    "project": [
        "W16-160,162,179: direct file selection cannot cross a work-directory update",
        "W16-186,189,202: stub upload receipts cannot confirm a file or advance the batch",
        *[
            "W16-154/162/180 catalog replacement invalidates prior control, checking=" + v
            for v in ("false", "true")
        ],
    ],
    "transfer": [
        *[
            "W16-185,193,201 changing to " + title + " aborts the old batch and preserves each draft"
            for title in ("辅助项目", "项目 B")
        ],
        "W16-196 replacing the account on a live target aborts the batch and retires the old draft",
        "W16-194 a replacement connection retires both upload and attachments, only an explicit recovery restores text",
        "W16-197 signing out aborts the original upload without showing files on the next device",
        "W16-197 closing the window during the first upload cannot dispatch any later item",
    ],
}
FLAGS = set(
    "touch correctBody launchedFocused disabledBefore blurredDisabled mounted triggerAtMount bodyAtMount bodyAfter initialCancel hadConfirm disabled cancelFocused retained restored stopped draft attachment recovered complete".split()
)
COUNTS = set("posts wire status errors cycles writes drags".split())
STATUS = {"stable": 201, "conflict": 409, "gateway": 503, "malformed": 201, "mismatch": 201}


def exact(a, b):
    require(json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), "Unexpected fields or values")


def tools():
    require(
        all((run.HERE / k).resolve() == run.HERE / k and digest(run.HERE / k) == v for k, v in TOOLS.items()),
        "Different launcher or classifier",
    )
    return TOOLS | previous.tools() | {Path(__file__).name: digest(Path(__file__))}


def profiles(lane):
    return DRIVERS[lane].profiles(lane)


def titles(lane, label):
    require(lane in BOOKS["upload-controls"] and label in profiles(lane), "Unknown selection")
    if lane == "mock":
        return SUITES[label.split("-")[2]]
    cases = paste.CASES if lane == "paste" else dialog.CASES
    return ["INT.focus " + case for case in cases]


def observation(lane, label, kind, data, failed):
    require(
        kind in dialog.CASES
        and data["kind"] == kind
        and data["touch"] is label.endswith("-touch")
        and set(data) <= FLAGS | COUNTS | {"kind", "clicks"}
        and all(type(data[k]) is bool for k in FLAGS & data.keys())
        and all(type(data[k]) is int and 0 <= data[k] <= 1000 for k in COUNTS & data.keys())
        and (
            "clicks" not in data
            or isinstance(data["clicks"], list)
            and len(data["clicks"]) == 2
            and all(type(n) is int and 0 <= n < 4 for n in data["clicks"])
        ),
        "Unsupported focus evidence",
    )
    if lane == "dialog":
        # Invalid pilot: both test files exceeded the combined text/name budget.
        exact(
            data,
            dict(
                kind=kind,
                touch=label.endswith("-touch"),
                posts=0,
                wire=0,
                status=0,
                correctBody=False,
                errors=0,
                cycles=0,
                launchedFocused=True,
            ),
        )
        require(failed, "An invalid selection cannot prove focus")
        return
    submit = kind in STATUS
    clicks = [int(kind in ("cancel", "enter")), int(submit)]
    expected = dict(
        kind=kind,
        touch=label.endswith("-touch"),
        posts=int(submit),
        wire=int(submit),
        status=STATUS.get(kind, 0),
        correctBody=submit,
        errors=0,
        cycles=4,
        launchedFocused=True,
        disabledBefore=data["disabledBefore"],
        blurredDisabled=data["blurredDisabled"],
        mounted=True,
        triggerAtMount=data["triggerAtMount"],
        bodyAtMount=data["bodyAtMount"],
        bodyAfter=data["bodyAfter"],
        initialCancel=True,
        hadConfirm=kind != "cancel",
        disabled=not submit,
        cancelFocused=not submit,
        retained=True,
        clicks=clicks,
        restored=data["restored"],
        draft=True,
        attachment=True,
        writes=0,
        recovered=True,
        complete=True,
    )
    require(
        data["triggerAtMount"] != data["bodyAtMount"]
        and data["restored"] != data["bodyAfter"]
        and data["disabledBefore"] == (lane == "inline")
        and (not data["blurredDisabled"] or data["disabledBefore"])
        and failed is (not submit and not data["restored"]),
        "Wrong restoration result",
    )
    if failed:
        expected.pop("complete")
    if submit:
        expected["stopped"] = kind != "stable"
    if kind in ("backdrop", "drag"):
        expected["drags"] = 2 if kind == "drag" else 0
    exact(data, expected)


def browser(lane, label, code, text, _served):
    require(code in (0, 1), "Interrupted TAP")
    counts = tap(text, failed=bool(code))
    expected = titles(lane, label)
    selection = re.findall(r"^(?:not )?ok (\d+) - (.+)$", text, re.M)
    require(
        counts["tests"] == counts["pass"] + counts["fail"] == len(expected)
        and selection == [(str(i), value) for i, value in enumerate(expected, 1)]
        and re.findall(r"^1\.\.(\d+)$", text, re.M) == [str(len(expected))],
        "Different titles, order, skips or counts",
    )
    failed = counts.get("failedTests", [])
    faults = []
    for number in failed:
        block = text.split("not ok " + str(number) + " - " + expected[number - 1] + "\n", 1)[1].split(
            "\n  ...", 1
        )[0]
        file = (
            run.SUITES[label.split("-")[2]][0]
            if lane == "mock"
            else "fe13/offer-" + label.split("-")[2] + ".test.mjs"
        )
        positions = re.findall(re.escape(file) + r":(\d+):\d+", block.split("stack:", 1)[-1])
        faults.append(
            dict(
                number=number,
                line=int(positions[0]) if positions else 0,
                reason="assertion"
                if "ERR_ASSERTION" in block
                else "timeout"
                if "Timeout" in block
                else "other",
            )
        )
    if lane == "dialog":
        counts_seen = [int(v) for v in re.findall(r"^  (?:expected|actual): (\d+)$", text, re.M)]
        require(counts_seen == [1, 2] * 6 + [2, 3] * 4, "Different pilot failure")
    details = [json.loads(t) for t in re.findall(r"^# FOCUS (.*)$", text, re.M)]
    return dict(
        tests=len(expected),
        passed=counts["pass"],
        failed=failed,
        observations=details,
        result="invalid-selection" if lane == "dialog" else "failed" if code else "passed",
        faults=faults,
    )


def validate_browser(lane, label, row):
    n = len(titles(lane, label))
    failed = row["failed"]
    require(
        set(row) == {*previous.FIELDS, "tests", "passed", "failed", "observations", "result", "faults"}
        and row["tests"] == n
        and row["passed"] == n - len(failed)
        and row["exit"] == int(bool(failed))
        and row["result"] == ("invalid-selection" if lane == "dialog" else "failed" if failed else "passed")
        and failed == sorted(set(failed))
        and all(type(i) is int and 1 <= i <= n for i in failed)
        and [x["number"] for x in row["faults"]] == failed
        and all(
            set(x) == {"number", "line", "reason"}
            and type(x["line"]) is int
            and 0 <= x["line"] < 1000
            and x["reason"] in ("assertion", "timeout", "other")
            for x in row["faults"]
        ),
        "Incorrect test count or failure position",
    )
    observed = row["observations"]
    require(isinstance(observed, list), "Missing details")
    if lane == "mock":
        require(not observed, "Original must not include probes")
        return
    cases = paste.CASES if lane == "paste" else dialog.CASES
    exact([v["kind"] for v in observed], list(cases))
    for fault in row["faults"]:
        require(
            fault["reason"] == "assertion"
            and (
                (lane == "dialog" and fault["line"] == 99)
                or (lane == "inline" and fault["line"] == 236 and fault["number"] <= 5)
            ),
            "Unclassified dialog failure",
        )
    for i, data in enumerate(observed, 1):
        observation(lane, label, data["kind"], data, i in failed)


def validate_row(lane, label, row, last):
    if row["exit"] and lane in BOOKS["upload-destination"]:
        if lane == "directory":
            lines = (run.HERE / run.lab.base.FIXTURES[1]).read_text().splitlines()
        elif lane == "delay":
            lines = late.projected()[late.PAIR].decode().splitlines()
        else:
            scripts = reads.scripts(label.split("-")[-1])
            lines = next(body.decode().splitlines() for k, body in scripts.items() if k.endswith(".mjs"))
        require(
            row["reason"] == "timeout"
            and type(row.get("line")) is int
            and 0 < row["line"] <= len(lines)
            and lines[row["line"] - 1].strip() == "await note.waitFor()"
            and row["host"]["verified"] is False
            and row["partial"]["attempts"] == 0,
            "Unexpected interruption in an incomplete trial",
        )
    if lane == "directory":
        return previous.validate_row(lane, label, row, last)
    start, finish = (datetime.fromisoformat(row[k]) for k in ("start", "finish"))
    require(
        row["label"] == label
        and type(row["exit"]) is int
        and -127 <= row["exit"] <= 255
        and re.fullmatch("[0-9a-f]{64}", row["log"])
        and start.tzinfo == finish.tzinfo == timezone.utc
        and start < finish
        and (last is None or start > last),
        "Wrong attempt order",
    )
    if lane == "reads":
        observed.validate(label, row)
    elif lane == "delay":
        if row["exit"]:
            require(
                set(row) <= {*previous.FIELDS, "checks", "result", "reason", "line", "host", "partial"}
                and ("line" not in row or type(row["line"]) is int and 0 < row["line"] <= 500),
                "Unknown failure",
            )
        else:
            require(
                set(row) == {*previous.FIELDS, "checks", "result", "page", "host", "browser"},
                "Unknown observation",
            )
        delayed.validate(label, row)
    else:
        validate_browser(lane, label, row)
    return finish


def failures(lane, results):
    if lane == "dialog":
        # The separate inline lane corrects only the invalid precondition.
        return []
    good = receipt.dest.GOOD if lane in ("directory", "delay", "reads") else {"passed"}
    return [k for k in profiles(lane) if results[k]["result"] not in good]


def validate_attempts(lane, attempts):
    bound(previous.validate_attempts, profiles=profiles, failures=failures, validate_row=validate_row)(
        lane, attempts
    )


def source(book, actual):
    pins, pub = run.public()
    require(
        read(run.PUBLIC / "freeze.json") == {k: pub[k] for k in ("batch", "versions", "snapshot")},
        "Different freeze",
    )
    groups = {}
    for g in "BD":
        proof = pub["groups"][g]
        require(
            proof["frontendFiles"] == SERVE["publicFiles"] + sum(SERVE["compressedFiles"].values()),
            "Incomplete Web",
        )
        groups[g] = dict(
            run=proof["run"],
            web=proof["frontendSha256"],
            served=SERVE,
            service=pins["main"] if g == "B" else proof["binarySha256"],
        )
    module = DRIVERS[BOOKS[book][-1]]
    exact(
        actual,
        dict(
            number="015",
            matrix=run.MATRIX,
            pins=pins,
            freeze=read(run.PUBLIC / "freeze.json"),
            groups=groups,
            **module.fingerprints(),
        ),
    )


def validate(book, data):
    require(
        set(data) == {"source", "collector", "runtime", "lanes"}
        and set(data["lanes"]) == set(BOOKS[book])
        and data["runtime"] is (book == "upload-destination"),
        "Mixed mocked and served data",
    )
    check_collector(data["collector"], tools())
    source(book, data["source"])
    for lane, attempts in data["lanes"].items():
        validate_attempts(lane, attempts)
    if book == "upload-controls":
        pilot = data["lanes"]["dialog"]["first"]["results"]
        first = data["lanes"]["inline"]["first"]["results"]
        require(
            max(r["finish"] for r in pilot.values()) < min(r["start"] for r in first.values()),
            "Invalid fixture must precede the corrected input",
        )


def readout(root, lane, meta, labels, retry=False):
    folder = root / (lane + ("-retry" if retry else ""))
    proof = meta | DRIVERS[lane].fingerprints()
    handler = {"delay": delayed.parse, "reads": observed.parser(folder)}.get(lane, browser)
    data = bound(receipt.readout, pair=handler)(folder, lane, proof, labels, retry)
    for label in labels:
        validate_row(lane, label, data["results"][label], None)
    return data


def collect(book, matrix, root):
    _, meta = run.binding(matrix)
    extra = DRIVERS[BOOKS[book][-1]].fingerprints()
    data = dict(source=meta | extra, collector=tools(), runtime=book == "upload-destination", lanes={})
    for lane in BOOKS[book]:
        first = readout(root, lane, meta, profiles(lane))
        attempts = data["lanes"][lane] = dict(first=first)
        labels = failures(lane, first["results"])
        if labels:
            attempts["retry"] = readout(root, lane, meta, labels, True)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("book", choices=tuple(BOOKS))
    parser.add_argument("--matrix", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--retry", choices=tuple(DRIVERS))
    parser.add_argument("--publish", action="store_true")
    p = parser.parse_args()
    require(
        bool(p.matrix) == bool(p.root) and (p.matrix or not (p.retry or p.publish)), "Private inputs required"
    )
    if p.retry:
        require(p.retry in BOOKS[p.book] and not p.publish, "Unknown selection")
        _, meta = run.binding(p.matrix.absolute())
        data = readout(p.root.absolute(), p.retry, meta, profiles(p.retry))
        for label in failures(p.retry, data["results"]):
            print(label)
        return
    path = run.PUBLIC / (p.book + ".json")
    data = collect(p.book, p.matrix.absolute(), p.root.absolute()) if p.root else read(path)
    validate(p.book, data)
    if p.publish:
        with path.open("x") as output:
            print(json.dumps(data, sort_keys=True, indent=2), file=output)
    exact(data, read(path))
    for lane, attempts in data["lanes"].items():
        for name, attempt in attempts.items():
            print(
                lane,
                name,
                previous.summary(lane, attempt["results"])
                if lane in BOOKS["upload-controls"]
                else attempt["counts"],
            )


if __name__ == "__main__":
    main()
