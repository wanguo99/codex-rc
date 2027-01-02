"""Validate the original and controlled B details attempts without publishing browser text."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, FE, git, require
from decision_services import fixed, PINS
from evidence import checked_group, context
from message_states import unique
import restart_018 as restart
from scripts.build.common import digest
import ssh_021_diagnose as driver

VIEWS = ["desktop", "touch"]


def scripts(mode):
    result = {}
    for name, expected in driver.SOURCE.items():
        original = git(ROOT, "show", fixed("021")[FE] + ":scripts/frontend_acceptance/" + name)
        require(sha256(original).hexdigest() == expected, "Review changed fixture")
        if name == "connection_pair.py":
            continue
        code = driver.instrument(name, original.decode())
        if mode != "observe" and name == "connection_pair.mjs":
            code = driver.bind_read(code, mode == "abort")
        result[name] = sha256(code.encode()).hexdigest()
    return result


def ordered(events, *steps):
    at = -1
    for step in steps:
        at = events.index(step, at + 1)


def validate(events, mode, state):
    require(all(re.fullmatch(driver.EVENT, "DIAG " + e) for e in events), "Unexpected observation")
    if mode == "original":
        require(not events, "Original run cannot contain diagnostic records")
        return
    opened = [e for e in events if e.endswith(" arm")]
    require(
        opened == ["step 1 arm", "step 2 arm"] + (["step 3 arm"] if mode == "bound" else []),
        "Unexpected opens",
    )
    ids = []
    terminal = set()
    for i, event in enumerate(events):
        op, key, phase = event.split()
        if op in ("H079", "H056"):
            if phase == "begin":
                ids.append(op)
                require(key == str(len(ids)), "Repeated request")
            else:
                require(int(key) <= len(ids) and ids[int(key) - 1] == op, "Unknown request")
                if phase in ("abort", "done", "failed"):
                    require(key not in terminal, "Repeated request terminal")
                    terminal.add(key)
                if phase == "selected":
                    require(op + " " + key + " headers" in events[:i], "Selection before headers")
    if mode == "observe":
        require(state == "no-report", "No diagnostic loss")
        ordered(
            events,
            "H079 5 begin",
            "step 2 arm",
            "H079 5 headers",
            "step 2 click",
            "H056 6 begin",
            "H079 7 begin",
            "H079 5 abort",
            "H079 5 selected",
            "caught body 127",
            "rejection closed 303",
        )
        return
    require(not any(e.startswith(("rejection ", "uncaught ")) for e in events), "Lost runtime report")
    for step in range(1, len(opened) + 1):
        prefix = f"step {step} "
        ordered(events, prefix + "arm", prefix + "click", prefix + "active")
        click = events.index(prefix + "click")
        if mode == "abort" and step == 2:
            require(state == "failed", "Aborted status must not pass")
            ordered(
                events,
                "step 2 click",
                "H079 7 begin",
                "H079 7 abort",
                "H056 6 selected",
                "step 2 credentials",
                "H079 8 begin",
                "H079 8 headers",
                "H079 8 done",
                "caught timeout 140",
            )
            require(
                not any(e.startswith("H079 ") and e.endswith(" selected") for e in events[click:]),
                "A retry was selected after the injected abort",
            )
            break
        end = events.index(prefix + "visible")
        segment = events[click + 1 : end]
        for op, phase in (("H079", "status"), ("H056", "credentials")):
            reads = [e[:-5] for e in segment if e.startswith(op + " ") and e.endswith(" begin")]
            require(
                reads
                and [e for e in segment if e.startswith(op + " ") and e.endswith(" selected")]
                == [reads[0] + "selected"],
                "Unbound detail reply",
            )
            ordered(segment, reads[0] + "begin", reads[0] + "headers", reads[0] + "selected", prefix + phase)
            require(reads[0] + "done" in segment, "No body completion")
    if mode == "bound":
        ordered(events, "H079 5 begin", "step 2 click", "H079 7 begin", "H079 7 selected", "step 2 status")
        require(
            state == "passed" and not any(e.startswith("caught ") for e in events), "Not a completed recovery"
        )


def exact(actual, expected):
    require(
        json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True), "Mismatch in SSH evidence"
    )


def collect(folder, mode, fixture, assets, tools):
    metadata = folder / "run.json"
    log = folder / "attempts.jsonl"
    run = json.loads(metadata.read_bytes(), object_pairs_hook=unique)
    history = [json.loads(s, object_pairs_hook=unique) for s in log.read_bytes().splitlines()]
    attempt = run["attempt"]
    require(re.fullmatch("[0-9a-f]{32}", attempt), "Invalid attempt")
    prep = mode == "prepare"
    keys = restart.selection(
        ["B"],
        ["details", "forms"] if mode == "original" else ["details"],
        ["desktop"] if mode == "abort" else VIEWS,
    )
    phase = "prepare-B" if prep else "browser"
    verdict = "interrupted" if prep else "finished" if mode == "bound" else "failed"
    groups = {} if prep else {"B": {k: fixture[k] for k in ("run", "binarySha256", "frontendSha256")}}
    exact(
        run,
        dict(
            attempt=attempt,
            batch=PINS["021"][1],
            pins=fixed("021"),
            state=verdict,
            phase=phase,
            groups=groups,
            inputs=keys,
            tools=tools,
        ),
    )
    rows = []
    ledger = iter(history)
    for key in keys:
        group, case, engine, view = key
        header = dict(group=group, case=case, engine=engine, view=view, phase=phase, attempt=attempt)
        base = folder / "-".join(key)
        out, err = base.with_suffix(".out"), base.with_suffix(".err")
        if prep:
            exact(next(ledger), header | dict(state="not-run"))
            require(not out.exists() and not err.exists(), "Unexpected browser run")
            rows.append(dict(view=view, state="not-run"))
            continue
        exact(next(ledger), header | dict(state="started"))
        terminal = next(ledger)
        state, detail = restart.collect(terminal["exit"], out, err, fixture, assets, key)
        exact(terminal, header | dict(state=state) | detail)
        if case != "details":
            require(state == "passed", "Review original forms separately")
            continue
        markers = [s.removeprefix("DIAG ") for s in driver.events(out)]
        validate(markers, mode, state)
        if mode == "original":
            exact(state, "passed" if view == "touch" else "no-report")
        if state == "no-report":
            require(
                err.read_bytes().endswith(b"AssertionError: python browser produced no runtime report\n"),
                "Wrong missing report",
            )
            exact(
                detail,
                dict(
                    assets=False,
                    checks=[],
                    exit=1,
                    failure="unverified",
                    native={},
                    output=digest(out),
                    errors=digest(err),
                ),
            )
        else:
            require(detail.get("browser") == "158.0.8127.18" and detail["assets"], "No TLS or browser proof")
            require(
                all(
                    re.fullmatch(r"W06-\d{3}|FE3\.(owner|account\.scope)", check)
                    for check in detail["checks"]
                ),
                "Unexpected check",
            )
            if mode == "abort":
                require(
                    detail["kind"] == "timeout"
                    and detail["exit"] == 1
                    and not detail["native"]
                    and len(detail["checks"]) == 20
                    and detail["line"] == 140
                    and detail["failure"] == detail["checks"][-1] == "W06-034",
                    "Missing negative control",
                )
            else:
                require(state == "passed" and len(detail["checks"]) == 23, "Review SSH checks")
                exact(detail["native"], dict(verified=1, auth=2, targets=1))
        rows.append(dict(view=view, state=state, events=markers, **detail))
    exact(list(ledger), [])
    return dict(
        mode=mode,
        attempt=attempt,
        state=verdict,
        metadata=digest(metadata),
        log=digest(log),
        generated=scripts(mode) if mode not in ("original", "prepare") else {},
        rows=rows,
    )


def export(matrix, original, private):
    source = context(matrix, fixed("021"))
    target, proof = checked_group(matrix, source, "B")
    public = json.loads((ROOT / "docs/acceptance/021/matrix.json").read_bytes(), object_pairs_hook=unique)
    exact(public["groups"]["B"], proof)
    require(source[0]["batch"] == public["batch"] == PINS["021"][1], "Check batch")
    tools = {
        name: digest(Path(restart.__file__).with_name(name)) for name in ["restart_018.py", *restart.FIXTURES]
    }
    files = restart.tls_files(target / "frontend/dist")
    runs = [
        collect(folder, mode, proof, files, tools)
        for mode, folder in (
            ("original", original),
            ("prepare", private / "observe"),
            ("observe", private / "observe-1"),
            ("bound", private / "bound"),
            ("abort", private / "abort"),
        )
    ]
    require(len({r["attempt"] for r in runs}) == len(runs), "Repeated attempt")
    return dict(
        batch=public["batch"],
        pins=fixed("021"),
        group="B",
        package={k: proof[k] for k in ("run", "binarySha256", "frontendSha256")},
        fixtures=driver.SOURCE,
        tools=tools,
        attempts=runs,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("matrix", "original", "private", "output"):
        parser.add_argument(key, type=Path)
    a = parser.parse_args()
    result = export(a.matrix.absolute(), a.original.absolute(), a.private.absolute())
    with a.output.open("x") as stream:
        print(json.dumps(result, indent=2), file=stream)
    raise SystemExit(int(any(r["state"] != "finished" for r in result["attempts"])))
