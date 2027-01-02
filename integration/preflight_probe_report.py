"""Publish only checked counters from INT-063. Replay and negative controls stay distinct."""

import argparse
from datetime import datetime, timezone
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import FE, ROOT, git, require
from historical_collectors import check_collector
from increment_build_compare import public
from preflight_probe import AMEND, BROWSER, CASE, ORIGINAL_RUNS, TOOLS, expected
from preflight_probe_controls import cases, transformed
from scripts.build.common import read

FIRST = "a5712212c94a986e4425a9df676e72834a210177"
ERROR = "json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)"
RACE = CASE.split(".")[1]
ATTEMPTS = (*ORIGINAL_RUNS, *cases("controls"))
PARSER = re.compile(r"^Ran (\d+) tests? in (\d+\.\d+)s$", re.M)


def exact(obj, expected, message):
    # A bool is not an integer counter.
    require(json.dumps(obj, sort_keys=True) == json.dumps(expected, sort_keys=True), message)


@cache
def identity(number, group):
    if number == "015":
        from preflight_probe_controls import public_015

        matrix, pins = public_015()
        require(group in ("B", "D"), "Only 015 B/D")
        return matrix, pins, matrix["groups"][group]
    require((number, group) == ("014", "D"), "Only 014 D")
    matrix, _, pins = public(number)
    data = json.loads(git(ROOT, "show", FIRST + ":docs/acceptance/014/engineering-D-first.json"))
    require(
        matrix["batch"] == data["matrix"]
        and data["group"] == group
        and data["frontendSha256"] == matrix["groups"][group]["frontendSha256"],
        "Different 014 engineering input",
    )
    failure = data["suites"]["frontend"]
    require(
        failure["exit"] == 1
        and failure["receiptProbe"]
        == {
            "errors": 1,
            "pythonFailure": "JSONDecodeError",
            "sendRacePreflight": None,
            "test": RACE,
            "tests": 6,
        },
        "Changed primary failure",
    )
    return matrix, pins, data


def initial(log):
    first = identity("014", "D")[2]
    require(sha256(log).hexdigest() == first["log"], "Different first failure")
    lines = log.decode().splitlines()
    marks = {
        9819: "AssertionError [ERR_ASSERTION]",
        9821: "assert.ok(preflight)",
        9823: "browser-receipts.mjs:305:12",
        9827: "actual: null,",
        9833: "Node.js v22.23.5",
        9840: "ERROR: " + RACE,
        9849: 'probe-browser-receipts.py", line 255',
        9850: "event = json.loads(await child.stdout.readline())",
        9859: ERROR,
        9862: "Ran 6 tests in 92.032s",
        9864: "FAILED (errors=1)",
    }
    require(all(word in lines[i - 1] for i, word in marks.items()), "First failure no longer matches")
    return first_record()


def first_record():
    first = identity("014", "D")[2]
    return dict(
        commit=FIRST,
        batch=first["batch"],
        run=first["run"],
        log=first["log"],
        node=[9819, 9821, 9823, 9827],
        python=[9840, 9849, 9850, 9859],
        **first["suites"]["frontend"]["receiptProbe"],
        exit=1,
        peerStdoutEof=None,
        turnStarts=None,
        reads=None,
    )


def assert_markers(name, markers, ok):
    """Check only the predefined witness. Stop for manual review on any novel ordering."""
    if name in ORIGINAL_RUNS:
        exact(markers, [], "Original driver must be unchanged")
        return
    injected = name.endswith("-cancel")
    require(markers and isinstance(markers[0], dict), "No control observation")
    # 015 B, amended-normal: an extra requestfailed was observed without
    # an injected abort. Require exactly one failure and the second read
    # selected, but do not assign a cause to the first one.
    extra = name.startswith("amended-") and markers[0].get("reads") == 2
    prior = injected or extra
    cancelled = name == "old-cancel"
    wrong = name.endswith("-wrong")
    require(ok == (not cancelled and not wrong), "Unexpected control outcome")
    sequence = [
        dict(
            stage="control",
            reads=1 + int(prior),
            selected=2 if prior and not cancelled else 1,
            injectedAbort=int(injected),
            requestFailed=int(prior),
            selectedRequestFailed=cancelled,
            selectedStatus=None if cancelled else 200,
            finalStatus=200,
            sameVersion=True,
            posts=1,
        )
    ]
    if not cancelled:
        sequence.append(dict(stage="compare", same=not wrong))
    sequence.append(
        dict(stage="peer", eof=not ok, starts=int(ok), confirmed=int(ok), rejected=0, total=int(ok))
    )
    if ok:
        sequence.append(dict(stage="done", eof=False, starts=2, confirmed=2, rejected=1, total=3))
    exact(markers, sequence, "Unexpected request order, peer pipe or native counters")


def check_log(name, code, text, js):
    require(name in ATTEMPTS, "Unexpected case")
    summaries = PARSER.findall(text)
    count = 6 if name == "suite" else 1
    require(len(summaries) == 1 and int(summaries[0][0]) == count, "Missing or extra test")
    ok = code == 0
    lines = re.findall(r"^INT063:(.+)$", text, re.M)
    marks = [json.loads(line) for line in lines]
    require(text.count("INT063:") == len(marks), "Incomplete diagnostic")
    if marks:
        # Only a synthetic route.abort is known to be a cancellation.
        # A Playwright requestfailed event alone does not establish why.
        for old, new in (
            ("aborted", "injectedAbort"),
            ("cancellations", "requestFailed"),
            ("selectedCancelled", "selectedRequestFailed"),
        ):
            require(old in marks[0] and new not in marks[0], "Unknown request counters")
            marks[0][new] = marks[0].pop(old)
    assert_markers(name, marks, ok)
    failure = None
    if ok:
        require(
            text.rstrip().endswith("\nOK")
            and not re.search(
                r"(?m)^(?:FAIL|ERROR|AssertionError|Traceback|json.decoder.JSONDecodeError)", text
            ),
            "Failed despite zero exit",
        )
    else:
        require(
            name not in ORIGINAL_RUNS and code == 1 and text.rstrip().endswith("FAILED (errors=1)"),
            "Unexpected failure: keep the run and review before publication",
        )
        cancelled = name == "old-cancel"
        line = (
            "assert.ok(preflight)" if cancelled else "assert.equal(stale.inputVersion, snapshot.inputVersion)"
        )
        rows = [i for i, s in enumerate(js.decode().splitlines(), 1) if s.strip() == line]
        require(len(rows) == 1, "Changed assertion")
        stack = f"browser-receipts.mjs:{rows[0]}:12)"
        checks = [
            "AssertionError [ERR_ASSERTION]",
            line if cancelled else "Expected values to be strictly equal:",
            "at sendRace (",
            stack,
            "actual: null," if cancelled else "code: 'ERR_ASSERTION',",
            "INT063:" + lines[-1],
            "ERROR: " + RACE,
            "event = json.loads(first_line)",
            ERROR,
        ]
        positions = [text.find(word) for word in checks]
        require(
            positions[0] >= 0 and positions == sorted(set(positions)) and text.count(ERROR) == 1,
            "Unexpected assertion, child output or Python failure",
        )
        failure = dict(
            node="preflight-null" if cancelled else "version-mismatch",
            fixtureLine=rows[0],
            python="JSONDecodeError",
        )
    return dict(tests=count, seconds=float(summaries[0][1]), failure=failure, observations=marks)


def iso(value):
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo == timezone.utc and stamp.isoformat() == value, "Expected UTC timestamp")
    return stamp


def fixtures_for(pins, name):
    values = expected(pins)
    amended = {}
    if name not in ORIGINAL_RUNS:
        amended = transformed(name, pins)
        values.update({k: sha256(v).hexdigest() for k, v in amended.items()})
    return values, amended.get(BROWSER, b"")


def examine(number, group, original, controls, first_log):
    matrix, pins, proof = identity(number, group)
    require((number == "014") == bool(first_log), "Use the primary log for 014 only")
    trials = {}
    expected_base = expected(pins)
    prior = None
    runtime = None
    require(original.resolve() != controls.resolve(), "Do not combine initial and diagnostic attempts")
    for directory, labels in [(original, ORIGINAL_RUNS), (controls, cases("controls"))]:
        require({d.name for d in directory.iterdir()} == set(labels) | {"prepare.log"}, "Unexpected attempts")
    for name in ATTEMPTS:
        mode = "original" if name in ORIGINAL_RUNS else "controls"
        folder = (original if mode == "original" else controls) / name
        record = read(folder / "record.json")
        log = (folder / "probe.log").read_bytes()
        if runtime is None:
            runtime = record["runtime"]
            require(
                set(runtime) == {"python", "node", "playwright", "uvicorn", "websockets"}
                and all(re.fullmatch(r"v?\d+\.\d+\.\d+", v) for v in runtime.values()),
                "Review runtime",
            )
        hashes, js = fixtures_for(pins, name)
        exit_code = record["exit"]
        start = iso(record["start"])
        finish = iso(record["finish"])
        require(
            type(exit_code) is int and start < finish and (prior is None or prior < start),
            "Overlapping trials",
        )
        prior = finish
        common = dict(
            mode=mode,
            name=name,
            number=number,
            group=group,
            batch=matrix["batch"],
            run=proof["run"],
            web=proof["frontendSha256"],
            source=pins[FE],
            runtime=runtime,
            drivers=TOOLS,
            fixtures=hashes,
            start=start.isoformat(),
            finish=finish.isoformat(),
            exit=exit_code,
            log=sha256(log).hexdigest(),
        )
        exact(record, common, "Unbound attempt, fixture, record or log")
        outcome = check_log(name, exit_code, log.decode(), js)
        trials[name] = dict(
            **{key: common[key] for key in ("mode", "start", "finish", "exit", "log")},
            fixtures={key: value for key, value in hashes.items() if value != expected_base.get(key)}
            if mode == "controls"
            else {},
            **outcome,
        )
    return dict(
        number=number,
        group=group,
        batch=matrix["batch"],
        run=proof["run"],
        web=proof["frontendSha256"],
        commits=pins,
        amend=AMEND,
        drivers=TOOLS,
        fixtures=expected_base,
        runtime=runtime,
        first=initial(first_log.read_bytes()) if first_log else None,
        case=CASE,
        engine="chromium",
        service="shared-python-fixture",
        attempts=trials,
    )


def check(report, number, group):
    """Cross-check a released redacted summary. Raw stream validation requires examine()."""
    matrix, pins, proof = identity(number, group)
    base = expected(pins)
    check_collector(report["drivers"], TOOLS)
    wanted = dict(
        number=number,
        group=group,
        batch=matrix["batch"],
        run=proof["run"],
        web=proof["frontendSha256"],
        commits=pins,
        amend=AMEND,
        drivers=report["drivers"],
        fixtures=base,
        first=first_record() if number == "014" else None,
        case=CASE,
        engine="chromium",
        service="shared-python-fixture",
    )
    exact(
        {k: v for k, v in report.items() if k not in ("attempts", "runtime")},
        wanted,
        "Different published source",
    )
    trials = report["attempts"]
    require(set(trials) == set(ATTEMPTS), "Missing or extra attempt")
    prior = None
    for name in ATTEMPTS:
        trial = trials[name]
        start, finish = iso(trial["start"]), iso(trial["finish"])
        require(
            start < finish and (not prior or prior < start) and re.fullmatch("[a-f0-9]{64}", trial["log"]),
            "Invalid order or receipt",
        )
        prior = finish
        changed, js = fixtures_for(pins, name)
        changes = {k: v for k, v in changed.items() if base[k] != v}
        original = name in ORIGINAL_RUNS
        require(
            trial["fixtures"] == changes
            and trial["mode"] == ("original" if original else "controls")
            and trial["tests"] == (6 if name == "suite" else 1),
            "Changed fixture or scope",
        )
        code = trial["exit"]
        require(type(code) is int and (code == 0 or (not original and code == 1)), "Unexpected exit code")
        assert_markers(name, trial["observations"], code == 0)
        failure = None
        if code:
            cancelled = name == "old-cancel"
            line = (
                "assert.ok(preflight)"
                if cancelled
                else "assert.equal(stale.inputVersion, snapshot.inputVersion)"
            )
            index = js.decode().splitlines().index("    " + line) + 1
            failure = dict(
                node="preflight-null" if cancelled else "version-mismatch",
                fixtureLine=index,
                python="JSONDecodeError",
            )
        exact(trial["failure"], failure, "Unbound failure")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch", choices=["014", "015"])
    p.add_argument("group", choices=["B", "D"])
    for arg in ("original", "controls", "out"):
        p.add_argument(arg, type=Path)
    p.add_argument("--first", type=Path)
    args = p.parse_args()
    result = examine(args.batch, args.group, args.original, args.controls, args.first)
    check(result, args.batch, args.group)
    with args.out.open("x", encoding="utf-8") as fp:
        json.dump(result, fp, ensure_ascii=False, indent=2, sort_keys=True)
        fp.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
