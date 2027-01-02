"""Classify progress inside the native rename check without reading an extra response body."""

from hashlib import sha256
import json

from batch import require
from timing_review import change

FILE = "scripts/rust_target_browser.mjs"
DRIVER = "91ca7192b6de7e40e245ccfd7bf0c0dd8ab2f4dc6cd64be1dca94a8c3f5af643"
PREFIX = "INT rename "
STEPS = [
    "PASS " + side + " Chromium enrollment, refresh, view, rename, cancel and remove"
    for side in ("Python", "Rust")
]
OBSERVE = """const marks = { step: 0, patch: 0, read: 0, atRename: 0, error: 'none' }
const countReply = (name, pending) => {
  pending.then((r) => { marks[name] = r.status() }, () => {})
}"""
FINISH = """  marks.atRename = Number(stage === 'rename')
  marks.error = error.name === 'TimeoutError' ? 'timeout' :
    error.name === 'AssertionError' ? 'assertion' :
    String(error.message).includes('Network.getResponseBody') ? 'response-body' : 'other'
}).finally(() => console.error('INT rename ' + JSON.stringify(marks)))"""


def script(raw):
    require(sha256(raw).hexdigest() == DRIVER, "Different connection fixture")
    code = raw.decode()
    lines = code.splitlines()[205:216]
    require(
        lines[0].strip() == "stage = 'rename'" and "original.connectionEpoch" in lines[-1], "Wrong phases"
    )
    additions = []
    for index, line in enumerate(lines, 1):
        additions.append(line)
        if index == 4:
            additions.append("    countReply('patch', renamed)")
        if index == 9:
            additions.append("    countReply('read', read)")
        additions.append(f"    marks.step = {index}")
    code = change(code, "\n".join(lines), "\n".join(additions))
    code = change(code, "let stage = 'input'", "let stage = 'input'\n" + OBSERVE)
    return change(code, "  process.exitCode = 1\n})", "  process.exitCode = 1\n" + FINISH).encode()


def validate(row):
    require(
        row.keys() == {"step", "patch", "read", "atRename", "error"}
        and all(type(row[k]) is int for k in ("step", "patch", "read", "atRename"))
        and row["atRename"] in (0, 1)
        and row["error"] in {"none", "timeout", "assertion", "response-body", "other"}
        and 0 <= row["step"] <= 11,
        "Unknown rename measurement",
    )
    for key, start in (("patch", 4), ("read", 9)):
        require(row[key] == 0 or (row["step"] >= start and 100 <= row[key] <= 599), "Wrong response status")
    if row["step"] >= 6:
        require(200 <= row["patch"] <= 299, "Missing original PATCH success")
    if row["step"] == 11:
        require(row["read"], "Missing status response")


def result(raw, code, measured=True):
    rows, done = [], 0
    for line in raw.splitlines():
        if line.startswith(PREFIX):
            require(measured and done == len(rows) < len(STEPS), "Extra rename sample")
            row = json.loads(line[len(PREFIX) :])
            validate(row)
            rows.append(row)
        elif line.startswith("PASS "):
            require(done < len(STEPS) and line == STEPS[done], "Unexpected connection sequence")
            done += 1
            if measured:
                require(
                    len(rows) == done
                    and rows[-1]["error"] == "none"
                    and rows[-1]["step"] == 11
                    and rows[-1]["atRename"] == 0,
                    "Missing successful rename",
                )
    require(code in (0, 1) and (code or done == len(STEPS)), "Incomplete connection run")
    record = dict(exit=code, complete=done)
    if measured:
        record["rename"] = rows
    if code:
        if "Connection panel check failed at rename (" in raw:
            record["step"] = "rename"
        else:
            record["otherFailure"] = True
    return record
