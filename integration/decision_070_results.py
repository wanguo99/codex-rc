"""Verify 019 page evidence independently of the original Node exit and redact file contents."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import FE, ROOT, git, require
import decision_070 as base
import decision_070_controls as controls
import decision_070_replay as replay
from message_states import unique
from scripts.build.artifacts import manifest
from scripts.build.common import digest

SCENARIOS = {
    "forbidden": [403],
    "denied": [403],
    "unavailable": [503],
    "network": [0],
    "partial": [200, 0],
    "relogin": [403],
}
PHASES = ("setup", "choose", "queue", "reply", "recheck", "manual", "reselect", "verdict", "complete")
BROWSERS = {"chromium": "158.0.8127.18", "webkit": "27.2", "firefox": "159.0"}
PLANS = {
    "first": (base, ("chromium",), ("desktop",)),
    "comparison": (controls, base.ENGINES, ("desktop", "touch")),
    "visible": (replay, base.ENGINES, ("touch", "desktop")),
}


def exact(observed, expected):
    require(
        json.dumps(observed, allow_nan=False, sort_keys=True)
        == json.dumps(expected, allow_nan=False, sort_keys=True),
        "Unverified H101 observation",
    )


def trace(events):
    requests = {}
    preflight = []
    posts = []
    checks = []
    identity = []
    recovery = []
    previous = 0
    for i, (seq, value, phase) in enumerate(events):
        require(type(seq) is int and phase in PHASES, "Invalid request key")
        require(PHASES.index(phase) >= previous, "Out-of-order phases")
        previous = PHASES.index(phase)
        if isinstance(value, str):
            require(
                seq == len(requests) + 1 and value in ("H086", "H101", "H027", "H096"),
                "Repeated or unknown request",
            )
            requests[seq] = (value, phase, i, [])
            if value == "H101":
                posts.append(seq)
                require(phase == ("reselect" if len(posts) == 3 else "queue"), "Unexpected dispatch phase")
                if len(posts) == 3:
                    require(identity and recovery, "Missing recovery before reselection")
                eligible = [
                    s
                    for s in preflight
                    if requests[s][1] == phase
                    and requests[s][2] > (requests[posts[-2]][2] if len(posts) > 1 else -1)
                ]
                require(eligible, "Missing per-file H086 read")
                checks.append(eligible[-1])
        else:
            require(type(value) is int and seq in requests and 0 <= value <= 599, "Missing request")
            op, source, _, replies = requests[seq]
            require(not replies or (op == "H101" and replies == [200] and value == 0), "Repeated reply")
            replies.append(value)
            if value == 200 and op == "H086":
                preflight.append(seq)
                if source == "recheck" and phase == "recheck" and identity:
                    recovery.append(seq)
            if value == 200 and op == "H027" and source == "recheck":
                identity.append(seq)
    require(not any(op == "H096" for op, *_ in requests.values()), "Message dispatched")
    return dict(
        posts=posts,
        control=checks,
        session=identity,
        recovery=recovery,
        replies=[requests[n][3] for n in posts],
    )


def verify(row, kind, engine, view, extra, visible=False):
    exact(row["kind"], kind)
    exact(row["view"], view)
    exact(row["browser"], BROWSERS[engine])
    info = trace(row["trace"])
    require(type(row["passed"]) is bool and row["phase"] in PHASES, "Missing outcome")
    failed = not row["passed"]
    approved = dict(
        kind=kind,
        view=view,
        phase="complete",
        trace=row["trace"],
        errors=0,
        passed=True,
        browser=BROWSERS[engine],
        message={"partial": "network", "relogin": "forbidden"}.get(kind, kind),
        draft=True,
        authorized=True,
        steps=["held", "stopped", "authorized", "reselected"],
        counts=[[2, 2, 2, 0, 0]] * 4 + [[3, 3, 3, 0, 0]],
        wire=[["queue", 11, True], ["queue", 131072, True], ["reselect", 44, True]],
    )
    if failed and kind == "forbidden" and not visible:
        require(extra and engine == "chromium" and view == "touch", "Review unexpected timeout")
        approved.update(
            phase="recheck",
            passed=False,
            reason="timeout",
            line=167,
            counts=approved["counts"][:2],
            wire=approved["wire"][:2],
            steps=["held", "stopped"],
        )
        exact(info["replies"], [[201], [403]])
        require(info["session"], "Missing identity before timeout")
    elif failed:
        require(
            kind == "network" and row["phase"] == "reply" and row["reason"] == "assertion",
            "Review additional failure",
        )
        approved.update(
            phase="reply",
            passed=False,
            reason="assertion",
            line=row["line"],
            message="other",
            steps=["held", "stopped"],
            counts=[[2, 2, 2, 0, 0], [2, 3, 2, 0, 0]],
            wire=[["queue", 11, True], ["queue", 131072, True], ["reply", 131072, False]],
        )
        exact(row["line"], 93 if extra else 66)
        del approved["authorized"]
        exact(info["replies"], [[201], [409]])
    else:
        require(info["session"], "No approved identity")
        exact(info["replies"], [[201], SCENARIOS[kind], [201]])
    if extra:
        approved.update(sends=[11, 131072] if failed else [11, 131072, 44], received=row["received"])
        exact(len(row["received"]), len(approved["wire"]))
        delivered = [[0, 1], [1, 1], [1, 1] if failed else [3, 2]]
        sockets = []
        for observed, expected in zip(row["received"], delivered[: len(approved["wire"])], strict=True):
            socket, file_index, version = observed
            require(type(socket) is int and 1 <= socket <= len(set(sockets)) + 1, "Invalid socket ordinal")
            sockets.append(socket)
            exact([file_index, version], expected)
        if kind in ("network", "partial"):
            require(sockets[2] != sockets[1], "Delivery on a destroyed socket")
            if failed:
                # This archive describes a repeat after reuse. Other patterns need separate review.
                exact(sockets, [1, 1, 2])
    if visible and not failed:
        count, first, ready = row["surface"]
        require(
            type(count) is int
            and 1 <= count <= 2
            and type(first) is bool
            and type(ready) is bool
            and (first or ready),
            "Bad recovery sample",
        )
        approved["surface"] = row["surface"]
        if kind == "relogin":
            approved.update(anonymous=True, signed=True, counts=[[2, 2, 2, 0, 0]] * 5 + [[3, 3, 3, 0, 0]])
            require(len(info["session"]) >= 2, "Missing identity transition")
    exact(row, approved)
    return approved | dict(association=info)


def collect(root, name):
    runner, engines, views = PLANS[name]
    folder = root / name
    pins = base.selected("019")
    public = json.loads(base.PUBLIC.read_bytes(), object_pairs_hook=unique)
    exact({k: v["commit"] for k, v in public["branches"].items()}, pins)
    path = folder / "run.json"
    ledger = folder / "attempts.jsonl"
    run = json.loads(path.read_bytes(), object_pairs_hook=unique)
    journal = [json.loads(line, object_pairs_hook=unique) for line in ledger.read_bytes().splitlines()]
    keys = [[group, "upload", engine, view] for engine in engines for view in views for group in "AB"]
    extra = runner is not base
    visible = runner is replay
    source = runner.instrument() if extra else base.SCRIPT.read_bytes()
    attempt = run["attempt"]
    require(re.fullmatch("[a-f0-9]{32}", attempt), "Invalid attempt")
    expect = dict(
        batch=base.PINS["019"][1],
        pins=pins,
        groups={},
        inputs=keys,
        phase="complete",
        runner=digest(Path(runner.__file__)),
        attempt=attempt,
        script=sha256(source).hexdigest(),
        serviceStarted=False,
    )
    if extra:
        expect["original"] = digest(Path(base.__file__))
    for group in "AB":
        proof = public["groups"][group]
        script = folder / group / "src" / base.FOLDER / base.SCRIPT.name
        exact(digest(script), expect["script"])
        exact(manifest(folder / group / "src/frontend/dist")["sha256"], proof["frontendSha256"])
        expected_files = {}
        for item in ("fixture.mjs", "login.mjs", "fixture-assets.mjs"):
            origin = pins["main"] + ":frontend" if group == "A" else pins[FE] + ":rust-frontend"
            expected_files[item] = sha256(git(ROOT, "show", origin + "/tests/workspace/" + item)).hexdigest()
            exact(digest(script.parent / item), expected_files[item])
        expect["groups"][group] = dict(run=proof["run"], web=proof["frontendSha256"], fixtures=expected_files)
    suites = []
    records = iter(journal)
    interrupted = False
    for key in keys:
        group, case, engine, view = key
        fields = dict(group=group, case=case, engine=engine, view=view, phase="browser", attempt=attempt)
        log = folder / ("-".join(key) + ".log")
        started = next(records)
        if interrupted:
            exact(started, dict(fields, state="not-run"))
            require(not log.exists(), "Unexpected skipped log")
            suites.append(started | dict(rows=[], unverified=list(runner.JOBS)))
            continue
        exact(started, dict(fields, state="started"))
        done = next(records)
        interrupted = done["state"] == "interrupted"
        entries = [json.loads(line, object_pairs_hook=unique) for line in log.read_bytes().splitlines()]
        jobs = runner.JOBS[: len(entries)] if interrupted else runner.JOBS
        data = [
            verify(row, kind, engine, view, extra, visible) for row, kind in zip(entries, jobs, strict=True)
        ]
        if interrupted:
            exact(done, dict(fields, state="interrupted"))
            suites.append(
                done | dict(rows=data, unverified=list(runner.JOBS[len(entries) :]), logSha256=digest(log))
            )
            continue
        failed = not all(r["passed"] for r in data)
        expected = dict(
            fields, state="failed" if failed else "passed", exit=int(failed), logSha256=digest(log)
        )
        exact(done, expected)
        suites.append(expected | dict(rows=data))
    exact(list(records), [])
    if interrupted:
        expect.update(state="interrupted", phase="browser", exception="KeyboardInterrupt")
    else:
        expect["state"] = "failed" if any(s["exit"] for s in suites) else "finished"
    exact(run, expect)
    return expect | dict(series=name, suites=suites, runSha256=digest(path), journalSha256=digest(ledger))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("root", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    reports = [collect(args.root.absolute(), key) for key in PLANS]
    require(len({r["attempt"] for r in reports}) == len(reports), "Reused run")
    with args.output.open("x") as stream:
        for item in reports:
            print(json.dumps(item, separators=(",", ":")), file=stream)
    raise SystemExit(int(any(item["state"] != "finished" for item in reports)))
