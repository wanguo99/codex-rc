"""Export one sanitized row per terminal result, including skipped inputs and every attempt."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from batch import ROOT, read_pins, require
from evidence import context, checked_group
import replay
import replay_trace
import replay_refresh
import rollup
from scripts.build.common import digest

STATES = {
    "passed",
    "failed",
    "timeout",
    "no-report",
    "extra-check-failed",
    "interrupted",
    "startup-error",
    "port-conflict",
    "tool-error",
    "not-run",
}
NUMBERS = {"exit", "line", "events", "elapsedMs", "nodeExit"}
PROOF = ("run", "binarySha256", "frontendSha256")


def safe(row, batch=None):
    payload = {}
    for key in sorted(NUMBERS & row.keys()):
        require(type(row[key]) is int, "Invalid count")
        payload[key] = row[key]
    if "nodeOutput" in row:
        require(type(row["nodeOutput"]) is bool, "Invalid reporter")
        payload["nodeOutput"] = row["nodeOutput"]
    for k in ("clues", "wrapperClues"):
        if k in row:
            require(set(row[k]) <= replay.CLUES.keys(), "Invalid diagnostic label")
            payload[k] = row[k]
    for k in ("failure", "reason", "browser"):
        if k in row:
            require(
                re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", row[k])
                or (
                    k == "failure"
                    and row[k] == "W20-057/066"
                    and row.get("case") == "nav-disconnect"
                    and batch in replay_refresh.BATCHES
                ),
                "Invalid marker",
            )
            payload[k] = row[k]
    return payload


def original_attempt(folder, run):
    """Find an exact pre-recorder journal in the read-only, published recheck."""
    if run.get("runner") != "43a87726ac006d20af63dc622d486da30b3b07f80011c2a2dcd89cb28bc7f947":
        return None
    root = ROOT / "docs/acceptance/recheck/inputs"
    index, ledger = root / "runs.json", root / "paired.jsonl"
    require(
        digest(index) == "a5905ce8ed409192cc4c2e7c0cc96851022a052651803dedcaabd82edf9020b2"
        and digest(ledger) == "2770ac96185d06ce42571545e2f14a0274fb0244097ab51c858862cdd13f781f",
        "Unverified early journal",
    )
    published = json.loads(index.read_bytes())["attempts"]
    require(
        any(
            published[label]["source"] == digest(folder / "run.json")
            and published[label]["journal"] == digest(folder / "attempts.jsonl")
            for label in ("notice", "order-confirm", "order-live", "order-raw")
        ),
        "Unknown pre-recorder attempt",
    )
    return [r for r in map(json.loads, ledger.read_bytes().splitlines()) if r["attempt"] == run["attempt"]]


def verify_report(row, result, group, trace):
    """Never accept journal-only device, failure or transport claims."""
    require(group and group.get("trace") is True, "Missing instrumented group")
    require(
        all(
            (key in row) == (key in result) and row.get(key) == result.get(key)
            for key in ("browser", "failure", "line", "reason", "boundary")
        ),
        "Journal differs from raw report",
    )
    recorded = "traceSha256" in row
    require(
        recorded == ("events" in row) == trace.is_file()
        and not trace.is_symlink()
        and (recorded or not result["passed"]),
        "Missing or unreported transport evidence",
    )
    if not recorded:
        return {}
    require(digest(trace) == row["traceSha256"], "Changed trace")
    events = replay_trace.check(json.loads(trace.read_bytes()), successful=result["passed"])
    require(type(row["events"]) is int and len(events) == row["events"], "Changed event count")
    return dict(
        trace=row["traceSha256"],
        errors=dict(
            Counter(e[2] for e in events if e[2] in {"crash", "console", "socketerror", "pageerror"})
        ),
    )


def collect(folder, pins, source, proofs):
    run = json.loads((folder / "run.json").read_bytes())
    attempt = run["attempt"]
    require(
        re.fullmatch("[0-9a-f]{32}", attempt) and run["pins"] == pins and run["batch"] == source[0]["batch"],
        "Wrong inputs",
    )
    require(run["state"] in ("finished", "failed", "interrupted"), "Incomplete run")
    early = original_attempt(folder, run)
    keys = [tuple(x) for x in run["inputs"]]
    require(keys and len(set(keys)) == len(keys), "Missing or duplicate inputs")
    for name, proof in run["groups"].items():
        require(all(proof[k] == proofs[name][0][k] for k in PROOF), "Mismatched group")
    results = [p for p in (folder / "base-results.jsonl", folder / "results.jsonl") if p.exists()]
    preflight = (
        not results
        and run["state"] == "failed"
        and run.get("phase") == "source"
        and run.get("exception") == "ValueError"
        and not run["groups"]
    )
    require(preflight or (len(results) == 1 and not results[0].is_symlink()), "Ambiguous ledger")
    raw_rows = [] if preflight else list(map(json.loads, results[0].read_text().splitlines()))
    ledger = {tuple(row[k] for k in replay.FIELDS): row for row in raw_rows}
    require(len(raw_rows) == len(ledger), "Duplicate original result")
    rows = []
    active = None
    for line in (folder / "attempts.jsonl").read_text().splitlines():
        row = json.loads(line)
        key = tuple(row[k] for k in replay.FIELDS)
        state = row["state"]
        require(
            not preflight
            or (
                state == "not-run"
                and row.get("phase") == "source"
                and set(row) == {*replay.FIELDS, "attempt", "state", "phase"}
            ),
            "Unexpected preflight action",
        )
        require(row["attempt"] == attempt and len(rows) < len(keys) and key == keys[len(rows)], "Input order")
        if state == "started":
            require(active is None, "Repeated start")
            active = key
            continue
        require(
            state in STATES and ((state == "not-run" and active is None) or active == key),
            "Unpaired terminal state",
        )
        active = None
        group, case, engine, view = key
        require(
            group in proofs
            and engine in replay.paired.ENGINES
            and view in ("touch", "desktop")
            and re.fullmatch(r"[a-z0-9-]+", case),
            "Bad profile",
        )
        out = dict(
            attempt=attempt,
            group=group,
            case=case,
            engine=engine,
            view=view,
            state=state,
            **safe(row, run["batch"]),
        )
        if key in ledger:
            base = ledger.pop(key)
            name = folder / "private" / "-".join(key)
            raw = name.with_suffix(".out")
            proof, tls = proofs[group]
            result = replay_refresh.verify(base, raw.read_bytes(), tls, run["batch"], proof)
            require(row["checks"] == result["checks"] and row["exit"] == result["exit"], "Changed steps")
            require(result["passed"] == (state in ("passed", "extra-check-failed")), "Changed base verdict")
            require(
                all(replay_refresh.identifier(run["batch"], case).fullmatch(tag) for tag in row["checks"]),
                "Invalid assertion ID",
            )
            out.update(checks=row["checks"], raw=digest(raw))
            if "boundary" in result and run["batch"] in replay_refresh.BATCHES:
                out["boundary"] = result["boundary"]
            if (
                case.startswith(("blank-", "nav-"))
                and run["batch"] in replay_refresh.BATCHES
                and base["assets"]
            ):
                out["refresh"] = replay_refresh.counters(json.loads(raw.read_bytes()))
            if early is None:
                out.update(verify_report(row, result, run["groups"].get(group), name.with_suffix(".trace")))
        else:
            require(state in ("not-run", "interrupted", "tool-error"), "Missing raw result")
        rows.append(out)
    require(not ledger and len(rows) == len(keys), "Missing or extra inputs")
    require(early is None or (early and rows == early), "Changed pre-recorder output")
    require(
        run["state"] != "finished" or all(r["state"] == "passed" for r in rows),
        "Published failed run as successful",
    )
    tools = {**run.get("tools", {}), "replay.py": run["runner"]}
    require(
        all(
            re.fullmatch(r"[a-zA-Z0-9_.-]+", k) and re.fullmatch("[a-f0-9]{64}", v) for k, v in tools.items()
        ),
        "Unexpected digest",
    )
    return dict(
        attempt=attempt,
        batch=run["batch"],
        state=run["state"],
        tools=tools,
        count=len(rows),
        journal=digest(folder / "attempts.jsonl"),
        source=digest(folder / "run.json"),
    ), rows


def render(pins, matrix, folders):
    """Rebuild the whole public ledger from the original attempts, binaries and traces."""
    folders = tuple(folders)
    require(folders, "No private attempts")
    matrix = matrix.resolve(strict=True)
    source = context(matrix, pins)
    proofs = {}
    selected = {
        key[0] for folder in folders for key in json.loads((folder / "run.json").read_text())["inputs"]
    }
    require(selected <= set("ABCD"), "Unknown group")
    for name in sorted(selected):
        target, proof = checked_group(matrix, source, name)
        proofs[name] = proof, rollup.tls_files(target / "frontend/dist")
    summary = dict(
        batch=source[0]["batch"],
        pins=pins,
        groups={g: {k: p[0][k] for k in PROOF} for g, p in proofs.items()},
        attempts={},
    )
    results = []
    for folder in folders:
        label = folder.name
        require(
            re.fullmatch(r"[a-zA-Z0-9_-]+", label) and label not in summary["attempts"],
            "Duplicate or unsafe run label",
        )
        record, rows = collect(folder, pins, source, proofs)
        require(
            record["attempt"] not in {r["attempt"] for r in summary["attempts"].values()}, "Repeated attempt"
        )
        summary["attempts"][label] = record
        results.extend(rows)
    return {
        "runs.json": json.dumps(summary, sort_keys=True, indent=2) + "\n",
        "paired.jsonl": "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in results),
    }


def check_archive(output, files):
    """Old exports varied in numeric field order. Keep row order and exact JSON types."""

    def unique(fields):
        obj = dict(fields)
        require(len(fields) == len(obj), "Repeated field in archived replay")
        return obj

    def canonical(content, lines):
        records = content.splitlines() if lines else [content]
        return [
            json.dumps(json.loads(line, object_pairs_hook=unique), sort_keys=True, allow_nan=False)
            for line in records
        ]

    for name, expected in files.items():
        lines = name.endswith(".jsonl")
        actual = (output / name).read_text()
        require(canonical(actual, lines) == canonical(expected, lines), "Changed replay evidence " + name)


def verified(output, pins, matrix, folders):
    files = render(pins, matrix, folders)
    check_archive(output, files)
    return json.loads(files["runs.json"]), list(map(json.loads, files["paired.jsonl"].splitlines()))


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("pins", type=Path)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("folders", nargs="+", type=Path)
    cli.add_argument("--check", action="store_true", help="Compare to a published export without writing")
    args = cli.parse_args()
    files = render(read_pins(args.pins), args.matrix, args.folders)
    if args.check:
        check_archive(args.output, files)
    else:
        args.output.mkdir(mode=0o700)
        for name, text in files.items():
            (args.output / name).write_text(text)
    results = map(json.loads, files["paired.jsonl"].splitlines())
    print(dict(Counter(r["state"] for r in results)))


if __name__ == "__main__":
    main()
