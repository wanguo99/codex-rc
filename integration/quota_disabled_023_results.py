"""Verify INT-100 service inputs, status observations and both Vue runs, including the failed assertion."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
from priority_018_web import outcome
import quota_disabled_023 as first
import quota_disabled_023_session as session
import quota_disabled_023_phase as phases
from quota_retry_023 import receipt
from scripts.build.common import digest

CODES = {401: "AUTH_REQUIRED", 409: "STALE_SCOPE", 503: "TARGET_READ_UNAVAILABLE", 200: None}
STATUSES = ("active-401", "active-409", "active-503", "retired-200", "retired-401")
VUE = ("two-responses", "duplicate-event", "new-account")


def controls(row, name):
    # These are the observed 023 effects, not a policy for unrelated 409/503 responses.
    kind, number = name.split("-")
    status = int(number)
    retired = kind == "retired"
    later = status in (409, 503)
    read_times = [-30000, 0, 30000] if later else [-30000, 0]
    sample = [[-30000, 1, False], [100, None if retired else 1, False]]
    sample.extend([t, 1 if later else None, later] for t in (200, 29999))
    if later:
        sample.append([30000, None, False])
    expected = dict(
        name=name,
        status=status,
        code=CODES[status],
        business=read_times,
        h064=read_times,
        h070=[-30000],
        authExpired=[] if retired else [30000 if later else 200],
        readLost=[],
        aborted=retired,
        current=not retired,
        states=sample,
        unexpected=0,
    )
    exact(row, expected, "Changed H064 outcome")


def events(row, name, trace):
    replace = name == "new-account"
    expected = dict(
        name=name,
        h064=[-30000, -30000, 0, 0],
        h070=[-30000, -30000],
        identity=[-30000, 100],
        expired=[100, 200] if name == "duplicate-event" else [100],
        releases=1,
        clears=2,
        unexpected=0,
        cancelled=True,
        oldCleared=True,
        newPreserved=True if replace else None,
        signedOut=True,
    )
    if replace:
        for key in ("h064", "h070", "identity"):
            expected[key].append(400)
    if trace:
        expected.update(
            clears=[100, 300],
            phases=[
                [100, "restoring", None, 2, 1, 1],
                [200, "restoring", None, 2, 1, 1],
                [300, "signed-out", False, 2, 1, 2],
            ],
        )
    exact(row, expected, "Changed login or cleanup observation")


def observations(text, code, kind):
    require(kind in ("first", "session", "phases"), "Unknown attempt")
    old = kind == "session"
    exact(code, int(old), "Unexpected process exit")
    names = STATUSES if kind == "first" else VUE
    titles = ["INT-100 " + name for name in names]
    require(text.splitlines().count(f"1..{len(names)}") == 1, "Incomplete TAP plan")
    totals = bound(outcome, SUITES={"int100": titles})("int100", text, code)
    parts = text.split("# Subtest: ")[1:]
    require(len(parts) == text.count("# DISABLED ") == len(names), "Missing measurements")
    cases = []
    for i, (name, title, part) in enumerate(zip(names, titles, parts, strict=True), 1):
        header = ("not ok " if old else "ok ") + str(i) + " - " + title
        require(part.splitlines()[:2] == [title, header], "Changed case order or result")
        if old:
            require(
                all(
                    key in part
                    for key in (
                        "  code: 'ERR_ASSERTION'",
                        "  expected: 1\n  actual: 2\n",
                        "quota_disabled_023_session.mjs:170:12)",
                    )
                ),
                "Different initial failure",
            )
        [data] = re.findall("^# DISABLED (.+)$", part, re.M)
        row = json.loads(data, object_pairs_hook=unique)
        if kind == "first":
            controls(row, name)
        else:
            events(row, name, kind == "phases")
        cases.append(row)
    return dict(totals=totals, cases=cases)


def evidence(matrix, folder, kind, driver):
    _, _, expected = driver.source(matrix, folder)
    plan = read(folder / "plan.json")
    require(
        re.fullmatch("[a-f0-9]{32}", plan["attempt"]) and re.fullmatch(r"v\d+\.\d+\.\d+", plan["node"]),
        "Bad identity",
    )
    exact(
        plan, dict(expected, attempt=plan["attempt"], node=plan["node"]), "Wrong fixture, source or command"
    )
    run = read(folder / "run.json")
    log = folder / "source.log"
    require(log.is_file() and not log.is_symlink(), "Missing TAP")
    exact(run, dict(plan, log=digest(log), exit=run["exit"]), "Changed output")
    return dict(run, **observations(log.read_text(), run["exit"], kind))


def report(matrix, root):
    runs = {
        k: evidence(matrix, root / k, k, d)
        for k, d in (("first", first), ("session", session), ("phases", phases))
    }
    require(len({r["attempt"] for r in runs.values()}) == 3, "Repeated attempt")
    service = read(receipt.DOC / "quota-service.json")["revocation"]
    exact(service["pins"], runs["first"]["pins"], "Different backend evidence")
    require(
        service["batch"] == receipt.ID and re.fullmatch("[0-9a-f]{32}", service["attempt"]), "Different batch"
    )
    for group, status in (("B", 503), ("D", 409)):
        rows = service["observations"][group]
        require(
            [(r["case"], r["status"], r["code"]) for r in rows]
            == [
                ("signed-out", 401, CODES[401]),
                ("in-flight", status, CODES[status]),
                ("after", 401, CODES[401]),
            ]
            and all(r["requestIdPresent"] is True for r in rows),
            "Different service condition",
        )
    return dict(issue="INT-100", serviceAttempt=service["attempt"], **runs)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--private", action="store_true")
    args = cli.parse_args()
    result = report(args.matrix.resolve(strict=True), args.folder.absolute())
    dest = args.folder if args.private else receipt.DOC
    receipt.output(dest / "quota-disabled.json", result, args.export or args.private)
    print({name: result[name]["totals"] for name in ("first", "session", "phases")})
