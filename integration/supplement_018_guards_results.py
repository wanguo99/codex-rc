"""Recheck INT-062/063 fixture logs and separate B/D service replay observations before export."""

import argparse
import json
from pathlib import Path
import re

from batch import FE, ROOT, git, require
from evidence import checked_group, context
from message_states import unique
from preflight_probe_report import exact
import replay
import replay_evidence
import replay_trace
import rollup
from scripts.build.common import digest
import supplement_018_guards as probe
import supplement_018_guards_live as live
import supplement_018_guards_prior as prior
import supplement_018_guards_steps as progress


def roster_order(text):
    """Bind every trace to its actual TAP subtest, even if a footer has the right count."""
    blocks = text.split("# Subtest: ")
    require(len(blocks) == 8 and "# H045 " not in blocks[0], "Missing or extra terminal cases")
    for title, body in zip(probe.TITLES, blocks[1:], strict=True):
        require(body.startswith(title + "\n") and body.count("\n# H045 ") == 1, "Unbound H045 trace")


def duplicate(text):
    marks = [json.loads(line, object_pairs_hook=unique) for line in re.findall(r"^INT063:(.+)$", text, re.M)]
    require(len(marks) == text.count("INT063:") == 4, "Missing duplicate observations")
    n = marks[0]["reads"]
    require(type(n) is int and n in (1, 2), "Unexpected reads")
    exact(
        marks,
        [
            dict(
                stage="control",
                reads=n,
                selected=n,
                aborted=0,
                cancellations=n - 1,
                selectedCancelled=False,
                selectedStatus=200,
                finalStatus=200,
                sameVersion=True,
                posts=1,
            ),
            dict(stage="compare", same=True),
            dict(stage="peer", eof=False, starts=1, confirmed=1, rejected=0, total=1),
            dict(stage="repeat", eof=False, starts=1, confirmed=1, rejected=1, total=2),
        ],
        "Unknown duplicate delivery",
    )
    return marks


def fixture(folder, public, pins, files):
    raw = folder / "run.json"
    ledger = folder / "attempts.jsonl"
    run = json.loads(raw.read_bytes(), object_pairs_hook=unique)
    (group,) = run["groups"]
    require(group in ("B", "D") and re.fullmatch("[a-f0-9]{32}", run["attempt"]), "Wrong group or attempt")
    proof = public["groups"][group]
    early = run["runner"] == prior.FIRST
    tool = prior if early or run["runner"] == digest(Path(prior.__file__)) else probe
    keys = tool.jobs(group)
    if early:
        require(group == "D", "Unexpected early read")
        keys = [("D", case, "chromium", "python") for case in ("normal", "prior")]
    require(
        run["inputs"] == list(map(list, keys))
        and run["pins"] == pins
        and run["files"] == files
        and run["batch"] == public["batch"]
        and (early or run["runner"] == digest(Path(tool.__file__)))
        and run["groups"][group] == {k: proof[k] for k in replay_evidence.PROOF},
        "Wrong control selection",
    )
    source = git(ROOT, "show", pins[FE] + ":" + probe.BROWSER).decode()
    parent = git(ROOT, "show", pins["main"] + ":" + probe.SCRIPT).decode()
    skipped = run["phase"] == "prepare" and run.get("exception") == "CalledProcessError"
    entries = iter(json.loads(line, object_pairs_hook=unique) for line in ledger.read_bytes().splitlines())
    rows = []
    for key in keys:
        _, case, engine, scope = key
        fields = dict(
            zip(replay.FIELDS, key, strict=True),
            attempt=run["attempt"],
            phase=run["phase"] if skipped else "probe",
        )
        row = dict(case=case, engine=engine, fixture=scope)
        if skipped:
            exact(next(entries, None), dict(fields, state="not-run"), "Unexpected execution")
            rows.append(dict(row, state="not-run"))
            continue
        exact(next(entries, None), dict(fields, state="started"), "Missing start")
        entry = next(entries, {})
        code = entry.get("exit")
        require(type(code) is int, "Missing exit status")
        log = folder / (probe.label(key) + ".log")
        require(log == log.resolve(), "Linked log")
        js, _, hashes = tool.script_pair(source, parent, case)
        values = dict(exit=code, drivers=hashes, log=digest(log))
        text = log.read_text()
        try:
            values.update(checks=tool.parse(case, code, text, js), state="passed")
        except (ValueError, IndexError, AssertionError, KeyError, TypeError) as exc:
            values.update(review=type(exc).__name__, state="failed")
        exact(entry, fields | values, "Changed control receipt")
        if case == "roster" and values["state"] == "passed":
            roster_order(text)
        if case == "duplicate" and values["state"] == "passed":
            values["checks"]["receipt"]["observations"] = duplicate(text)
        if case == "normal" and code == 0 and values["state"] == "failed":
            # The old observer recorded requestfailed counts but no status for the other request.
            # Keep its rejection, even if a separate 200-before-click control later succeeds.
            values["observations"] = prior.successful_prefix(text, 2, 0)
            values["priorStatus"] = None
        if early and case == "prior":
            require(
                code == 1
                and values["state"] == "failed"
                and "401 !== 200" in text
                and "at press (" in text
                and "JSONDecodeError:" in text,
                "Changed missing-device result",
            )
            observations = [
                json.loads(m, object_pairs_hook=unique) for m in re.findall(r"^INT063:(.+)$", text, re.M)
            ]
            exact(
                observations,
                [dict(stage="peer", eof=True, starts=0, confirmed=0, rejected=0, total=0)],
                "Unexpected calls",
            )
            values.update(priorStatus=401, observations=observations)
        rows.append(dict(row, expectedExit=int(case in ("duplicate", "wrong")), **values))
    require(next(entries, None) is None, "Unexpected result")
    require(
        run["state"] == ("finished" if all(r["state"] == "passed" for r in rows) else "failed")
        and (skipped or run["phase"] == "complete"),
        "Wrong summary",
    )
    record = dict(
        attempt=run["attempt"],
        group=group,
        state=run["state"],
        phase=run["phase"],
        driver=run["runner"],
        journal=digest(ledger),
        source=digest(raw),
        rows=rows,
    )
    if skipped:
        prep = folder / "prepare.log"
        require(
            prep.read_text().strip()
            == "bwrap: loopback: Failed to create NETLINK_ROUTE socket: Operation not permitted",
            "Review new environment failure",
        )
        record.update(blocked="network-namespace", log=digest(prep))
    else:
        runtime = run["runtime"]
        require(
            runtime.keys() == {"playwright", "uvicorn", "websockets"}
            and all(re.fullmatch(r"\d+(?:\.\d+){1,3}", v) for v in runtime.values()),
            "Wrong runtime",
        )
        record["runtime"] = runtime
    return record


def transport(events):
    """Pair timestamps by request and device. A status header plus a failure is not a fulfilled response."""
    requests = {}
    for t, device, event, *args in events:
        if event == "request" and args[1] in {"H086", "H096", "H069", "H092"}:
            requests[device, args[0]] = [t, args[0], args[1], None, None, None]
        if event in ("failed", "response") and (device, args[0]) in requests:
            row = requests[device, args[0]]
            if event == "response":
                row[3:5] = [args[1], t]
            else:
                row[5] = t
    require(all(device == 1 for device, _ in requests), "Unexpected second device")
    return list(requests.values())


def verified(row):
    reads = [r for r in row["traffic"] if r[2] == "H086"]
    writes = [r for r in row["traffic"] if r[2] != "H086"]
    require(
        row["checks"] == live.CHECKS
        and [(r[2], r[3], r[5]) for r in writes] == [("H096", 200, None)] * 2
        and writes[0][4] < writes[1][0],
        "Missing initial or repeated rejection",
    )
    failed = [r for r in reads if r[5] is not None and r[3] is None and r[5] < writes[0][0]]
    require(
        failed
        and any(failed[-1][5] <= r[0] and r[3] == 200 and r[5] is None and r[4] < writes[0][0] for r in reads)
        and any(writes[0][4] < r[0] and r[3] == 200 and r[5] is None and r[4] < writes[1][0] for r in reads),
        "No completed controls after cancellation and before repeated rejection",
    )
    return dict(rejected=2, distinctOperations=1, turnStart=0, turnSteer=0)


def service(folder, pins, source, proofs):
    attempt, rows = replay_evidence.collect(folder, pins, source, proofs)
    require(attempt["tools"][Path(live.__file__).name] == digest(Path(live.__file__)), "Changed live probe")
    staged = Path(progress.__file__).name in attempt["tools"]
    if staged:
        require(
            attempt["tools"][Path(progress.__file__).name]
            in (progress.FIRST, digest(Path(progress.__file__))),
            "Wrong step reader",
        )
    for row in rows:
        if row["case"] == "clients":
            continue
        require(
            row["case"] == live.CASE and row["engine"] == "chromium" and row["group"] in proofs,
            "Wrong replay",
        )
        name = folder / "private" / "-".join(row[k] for k in replay.FIELDS)
        if row["state"] == "timeout":
            err = name.with_suffix(".err")
            require(
                not name.with_suffix(".out").read_bytes()
                and b"await asyncio.wait_for(process.communicate(payload), 120)" in err.read_bytes()
                and err.read_text().endswith("TimeoutError\n"),
                "Unknown timeout source",
            )
            row.update(childDeadline=120, stderr=digest(err))
        step_file = name.with_suffix(".trace.steps")
        if step_file.exists():
            require(staged, "Unregistered phase trace")
            row.update(steps=progress.read(step_file), stepLog=digest(step_file))
        if "trace" in row:
            data = json.loads(name.with_suffix(".trace").read_bytes())
            row["traffic"] = transport(replay_trace.check(data, successful=row["state"] == "passed"))
        if row["state"] == "passed":
            require(
                not staged or row.get("steps") in (list(progress.STEPS), progress.CONSUMED),
                "Missing diagnostic phases",
            )
            report = json.loads(name.with_suffix(".out").read_bytes())
            require(live.assess(row, report), "Changed assertion order")
            row["native"] = verified(row)
            row["clean"] = not row["errors"]
    return dict(**attempt, rows=rows)


def export(matrix, folders, services):
    public, pins, files = probe.inputs()
    source = context(matrix, pins)
    require(source[0]["batch"] == public["batch"], "Wrong physical matrix")
    proofs = {}
    for group in "BD":
        target, proof = checked_group(matrix, source, group)
        require(public["groups"][group] == proof, "Wrong physical candidate")
        proofs[group] = (proof, rollup.tls_files(target / "frontend/dist"))
    attempts = [fixture(folder, public, pins, files) for folder in folders]
    runs = [service(folder, pins, source, proofs) for folder in services]
    reviewed = {item["attempt"] for item in attempts + runs}
    require(len(reviewed) == len(attempts) + len(runs), "Repeated attempt")
    require(
        {
            a["group"]
            for a in attempts
            if a["phase"] == "complete" and a["driver"] == digest(Path(probe.__file__))
        }
        == set("BD")
        and {(r["group"], r["view"]) for a in runs for r in a["rows"] if r["case"] == live.CASE}
        == {(g, v) for g in "BD" for v in ("desktop", "touch")},
        "Missing B or D controls",
    )
    return dict(
        batch=public["batch"],
        pins=pins,
        files=files,
        matrix=probe.MATRIX,
        groups={g: {k: p[0][k] for k in replay_evidence.PROOF} for g, p in proofs.items()},
        fixtures=attempts,
        services=runs,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fixtures", type=Path, nargs="+", required=True)
    parser.add_argument("--services", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    result = export(
        args.matrix.absolute(), [f.absolute() for f in args.fixtures], [f.absolute() for f in args.services]
    )
    with args.output.open("x") as stream:
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False), file=stream)
