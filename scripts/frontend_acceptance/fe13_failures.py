"""Publish closed-field histories of FE13 Python jobs that failed at least once.

Use --commit SHA --evidence-dir DIR --manifest FILE --out NEW.jsonl privately.
Use --check FILE instead of --out for public consistency checks. Supply the
manifest as well to re-audit receipts in their original order. Never run a probe.
"""

import argparse
from collections import Counter, defaultdict
from functools import cache
import json
from pathlib import Path
import re
import sys

from fe11_snapshot import encoded
import fe13_evidence as evidence
import fe13_observations as observations
from fe13_replay import ERRORS, catalog, digest, sha
from fe13_replay_audit import read
from matrix import ROOT, require
from pair_evidence import read_reports, w_ids

CHANNELS = ("services", "replay")
FAILURES = {"assertion", "timeout", "exception", "fixture", "no-report", "invalid-report"}
REPLAY_FAILURES = FAILURES | {"earlier-oracle", "different-oracle", "runner"}
REASONS = {"capture", "invalid-report", "worker-timeout", "earlier-oracle", "different-oracle"}
CONDITIONS = {"assertions", "negative-checks", "gap", "counterexample", "shutdown-control"}
SCREENS = {"desktop": {"width": 1360, "height": 840}, "narrow": {"width": 390, "height": 844}}


def decode(data):
    return json.loads(data, object_pairs_hook=evidence.unique_object)


@cache
def inventory():
    rows = read_reports(ROOT / "docs/progress/frontend-fe13-features.jsonl")
    return {r["id"]: r for r in rows}


@cache
def references(channel):
    """Only frozen names are printable. Reference W IDs never supply current observations."""
    result = {}
    if channel == "replay":
        tasks = catalog(ROOT)
        for name, task in tasks.items():
            ids = sorted(w_ids(task.case, task.engine, task.groups[0][1]))
            for group in evidence.GROUPS:
                result[group, name, task.engine] = (task.case.args, ids, "replay", len(tasks))
    else:
        baseline = {
            (r["name"], r["engine"]): r
            for r in read_reports(ROOT / "docs/progress/frontend-fe11-services.jsonl")[1:]
        }
        for group in evidence.GROUPS:
            for mode in evidence.services.SETS:
                probes = evidence.services.catalog(group, mode)
                for (name, engine), probe in probes.items():
                    key = name.replace("retention-drained-", "retention-"), engine
                    result[group, name, engine] = (
                        probe.args,
                        sorted(baseline[key][group].get("direct", [])),
                        mode,
                        len(probes),
                    )
    return result


def case_fields(channel, group, task, engine):
    table = references(channel)
    require((group, task, engine) in table, "Unknown historical task")
    args, ids, _, _ = table[group, task, engine]
    selector = "narrow" if "--narrow" in args else "touch" if "--touch" in args else "default"
    return dict(
        channel=channel, group=group, task=task, engine=engine, selector=selector, referenceW=list(ids)
    )


def hints(checks, key):
    return sorted(
        {
            match[1]
            for c in checks
            if isinstance(c, dict)
            and isinstance(c.get(key), str)
            and (match := re.match(r"^(W[0-9]{2}-[0-9]{3})(?![0-9])", c[key]))
            and "stage" in inventory().get(match[1], {})
        }
    )


def attempt(folder, item, channel, task, links, receipt):
    replay = channel == "replay"
    stem = task if replay else task + "-" + item["engine"]
    raw = read(folder / (stem + ".jsonl"))
    log = read(folder / (stem + ".log"))
    require(sha(raw) == item["rawSha256"] and sha(log) == item["logSha256"], "Changed private receipt")
    checks = []
    for line in raw.splitlines():
        report = decode(line)
        for field in ("checks", "serviceChecks"):
            values = report.get(field)
            if isinstance(values, list):
                checks.extend(c for c in values if isinstance(c, dict))
    # A selector can cover multiple screens. Missing reports have no measured viewport.
    screens = [k for k, size in SCREENS.items() if any(c.get("viewport") == size for c in checks)]
    row = dict(
        run=item["run"],
        line=item["line"],
        receiptSha256=receipt,
        rawSha256=item["rawSha256"],
        logSha256=item["logSha256"],
        viewports=screens,
        status=item["status"],
        observedW=sorted(links),
    )
    if item["status"] == "failed":
        row.update(
            failure=item["failure"],
            stageW=hints(item.get("failedReports", []), "stage"),
            discardedW=hints(checks, "id"),
        )
        if replay:
            row["reason"] = item["reason"]
    elif not replay:
        row["condition"] = item["condition"]
    validate_attempt(row, replay)
    return row


def project(channel, audit, details, batches):
    """Consume audit(), its details and the same ordered A/B folder lists used by collect()."""
    require(channel in CHANNELS and audit["exit"] in (0, 1), "Invalid Python audit")
    for group in evidence.GROUPS:
        require(audit["groups"][group]["runs"] == len(batches[group]), "Different batch count")
    replay = channel == "replay"
    field, kind, anchor = ("job", "check", "w") if replay else ("case", "W", "id")
    runs, attempts, links = {}, {}, defaultdict(set)
    for item in details:
        record = item["record"]
        if record in ("input", "pair"):
            continue
        group, number = item["group"], item["run"]
        require(type(number) is int and 0 < number <= len(batches[group]), "Invalid run")
        if record == "run":
            folder = batches[group][number - 1]
            snap = read(folder / "snapshot.json")
            hashes = [digest(decode(snap)) if replay else sha(snap), sha(read(folder / "results.jsonl"))]
            require(
                "invalid" not in item
                and (group, number) not in runs
                and hashes == [item["snapshotSha256"], item["resultsSha256"]],
                "Reordered run",
            )
            runs[group, number] = (folder, digest(hashes))
            continue
        key = group, number, item["line"]
        if record == "attempt":
            require(key not in attempts, "Duplicate attempt")
            attempts[key] = item
        else:
            source = attempts[key]
            require(
                record == kind
                and source["status"] == "observed"
                and source[field] == item[field]
                and source["engine"] == item["engine"],
                "Unattributed check",
            )
            if item.get(anchor):
                links[key].add(item[anchor])
    require(len(runs) == sum(len(batches[g]) for g in evidence.GROUPS), "Missing run")
    jobs = []
    for pair in (row for row in details if row["record"] == "pair"):
        task, engine = pair[field], pair["engine"]
        for group in evidence.GROUPS:
            seq = pair[group].get("attempts", [])
            if not seq:
                absent = not replay and (group, task, engine) not in references(channel)
                require(absent and pair[group] == {"latest": "absent"}, "Missing attempt")
                continue
            require(pair[group]["latest"] == seq[-1][2], "Stale pair")
            fields = case_fields(channel, group, task, engine)
            failed = any(state == "failed" for _, _, state in seq)
            chain = []
            for run, line, state in seq:
                key = group, run, line
                item = attempts.pop(key)
                require((item[field], item["engine"]) == (task, engine), "Wrong attempt")
                require(item.get("condition", item["status"]) == state, "Wrong condition")
                if failed:
                    folder, receipt = runs[group, run]
                    chain.append(attempt(folder, item, channel, task, links[key], receipt))
            if failed:
                jobs.append(dict(**fields, attempts=chain))
    require(not attempts, "Unpaired attempt")
    return jobs


def id_list(ids):
    return (
        isinstance(ids, list)
        and ids == sorted(set(ids))
        and all(
            re.fullmatch(r"W[0-9]{2}-[0-9]{3}", wid) and "stage" in inventory().get(wid, {}) for wid in ids
        )
    )


def validate_attempt(item, replay):
    hashes = {"receiptSha256", "rawSha256", "logSha256"}
    fields = hashes | {"run", "line", "viewports", "status", "observedW"}
    require(
        all(re.fullmatch(r"[0-9a-f]{64}", item[key]) for key in hashes)
        and all(type(item[k]) is int and item[k] > 0 for k in ("run", "line"))
        and item["viewports"] in ([], ["desktop"], ["narrow"], list(SCREENS))
        and id_list(item["observedW"]),
        "Bad receipt",
    )
    require((item.get("failure") == "no-report") == (item["rawSha256"] == sha(b"")), "Missing raw report")
    if item["status"] == "failed":
        fields.update(("failure", "stageW", "discardedW"))
        require(
            not item["observedW"]
            and item["failure"] in (REPLAY_FAILURES if replay else FAILURES)
            and id_list(item["stageW"])
            and id_list(item["discardedW"]),
            "Invalid failure",
        )
        if replay:
            fields.add("reason")
            require(item["reason"] in REASONS, "Invalid runner category")
            if item["reason"] in ("earlier-oracle", "different-oracle"):
                require(item["failure"] == item["reason"], "Different oracle failure")
        if item["failure"] == "no-report":
            require(
                not any(item[k] for k in ("viewports", "stageW", "discardedW")),
                "Unexpected report",
            )
    else:
        require(item["status"] == "observed", "Unknown status")
        if not replay:
            fields.add("condition")
            require(item["condition"] in CONDITIONS, "Unknown condition")
    require(item.keys() == fields, "Unknown receipt field")


def encode(summary_bytes, observed, jobs):
    """Bind the failure histories to both original files, retaining nonzero failure counts."""
    summary = decode(summary_bytes)
    require(
        re.fullmatch("[0-9a-f]{40}", summary["checkout"])
        and summary["indexSha256"] == sha(b"".join(map(encoded, observed.values()))),
        "Different index",
    )
    all_jobs, coords, receipts, recovered = {}, set(), {}, set()
    owners, max_line = {}, Counter()
    repeats, extra = Counter(), Counter()
    counts = {
        c: {
            g: dict(affected=0, failedFirst=0, failed=0, failedLatest=0, rerunAfterFailure=0)
            for g in evidence.GROUPS
        }
        for c in CHANNELS
    }
    kinds = defaultdict(Counter)
    red = defaultdict(set)
    for job in jobs:
        key = tuple(job[k] for k in ("channel", "group", "task", "engine"))
        channel, group, _, engine = key
        seq = job["attempts"]
        require(key not in all_jobs and channel in CHANNELS and isinstance(seq, list), "Unexpected job")
        require(job == dict(**case_fields(*key), attempts=seq) and id_list(job["referenceW"]), "Invalid task")
        all_jobs[key] = job
        _, _, mode, capacity = references(channel)[key[1:]]
        repeats[channel, group] += len(seq) > 1
        extra[channel, group] += len(seq) - 1
        last = 0
        batch = summary[channel]["groups"][group]
        for item in seq:
            validate_attempt(item, channel == "replay")
            if channel == "replay" and item["status"] == "observed":
                # fe13_replay.inspect requires an exact match to the latest oracle for this task.
                require(item["observedW"] == job["referenceW"], "Changed replay labels")
            if channel == "services" and item["status"] == "observed":
                require(
                    (item["condition"] == "shutdown-control") == (mode == "drained")
                    and (item["condition"] == "counterexample") == key[2].startswith("report-early-end-"),
                    "Wrong service condition",
                )
            run, line, receipt = item["run"], item["line"], item["receiptSha256"]
            coord = (channel, group, run, line)
            owner = (channel, group, mode)
            require(
                last < run <= batch["runs"]
                and line <= capacity
                and coord not in coords
                and receipts.setdefault(coord[:3], receipt) == receipt
                and owners.setdefault(receipt, owner) == owner,
                "Bad coordinate",
            )
            max_line[coord[:3]] = max(max_line[coord[:3]], line)
            coords.add(coord)
            last = run
        failures = [a["status"] == "failed" for a in seq]
        require(any(failures), "No failed attempt")
        bucket = counts[channel][group]
        bucket["affected"] += 1
        bucket["failedFirst"] += failures[0]
        bucket["failed"] += sum(failures)
        bucket["failedLatest"] += failures[-1]
        if failures[-1]:
            red[channel, group].add(key[2:])
            kinds[channel, group][seq[-1]["failure"]] += 1
        else:
            bucket["rerunAfterFailure"] += 1
            recovered.update((channel, group, w, evidence.CORES[engine]) for w in seq[-1]["observedW"])
    for channel in CHANNELS:
        require(
            len(red[channel, "A"] & red[channel, "B"]) == summary[channel]["pairs"].get("failed/failed", 0),
            "Different failed pairs",
        )
        for group in evidence.GROUPS:
            batch = summary[channel]["groups"][group]
            total = batch["counts"].get("observed", 0) + batch["counts"].get("failed", 0)
            latest = batch["latest"]["counts"]
            # Every other nonempty batch needs at least one line, even without a failure.
            minimum = batch["runs"] + sum(
                n - 1 for (c, g, _), n in max_line.items() if (c, g) == (channel, group)
            )
            require(
                minimum <= total
                and repeats[channel, group] <= batch["counts"].get("repeatedJobs", 0)
                and extra[channel, group] <= total - latest["observed"] - latest["failed"],
                "Impossible attempt history",
            )
            require(
                all(
                    counts[channel][group][k] == batch["counts"].get(k, 0)
                    for k in ("failed", "failedLatest", "rerunAfterFailure")
                )
                and dict(kinds[channel, group]) == batch["latest"]["failureKinds"],
                "Different failures",
            )
    require(
        recovered
        == {
            (c, g, w, engine)
            for w, r in observed.items()
            for g in evidence.GROUPS
            for c in CHANNELS
            for engine in r[g].get(c, {}).get("retried", "")
        },
        "Different observed retries",
    )
    body = b"".join(encoded(all_jobs[k]) for k in sorted(all_jobs))
    header = dict(
        schema="fe13-python-failures-1",
        checkout=summary["checkout"],
        summarySha256=sha(summary_bytes),
        indexSha256=summary["indexSha256"],
        jobsSha256=sha(body),
        counts=counts,
    )
    return encoded(header) + body


def load(data, summary_bytes, observed):
    """Check the JSONL against the exact summary bytes and the third value of fe13_observations.load()."""
    header, *jobs = map(decode, data.splitlines())
    require(encode(summary_bytes, observed, jobs) == data, "Different failure index")
    return header, jobs


def collect(manifest, summary_bytes, observed):
    evidence.validate_manifest(manifest)
    evidence.check_run_folders(manifest, CHANNELS)
    summary = decode(summary_bytes)
    jobs = []
    for channel in CHANNELS:
        batches = {
            g: [evidence.directory(ROOT / req["lab"], name) for name in req[channel]]
            for g, req in manifest.items()
        }
        if channel == "services":
            audit, details = evidence.services.audit(
                summary["checkout"], batches, required=evidence.services.SETS
            )
        else:
            audit, details, _ = evidence.history.audit(summary["checkout"], batches, require_all=True)
        require(audit == summary[channel], "Different Python selection")
        jobs.extend(project(channel, audit, details, batches))
    evidence.check_run_folders(manifest, CHANNELS)
    return encode(summary_bytes, observed, jobs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    try:
        path = args.evidence_dir / "summary.json"
        raw = path.read_bytes()
        _, _, observed = observations.load(args.evidence_dir, args.commit, inventory())
        require(raw == path.read_bytes(), "Summary changed")
        if args.check:
            data = args.check.read_bytes()
            load(data, raw, observed)
            if args.manifest:
                require(
                    data == collect(decode(args.manifest.read_bytes()), raw, observed), "Different histories"
                )
        else:
            require(
                args.manifest
                and args.out.resolve().is_relative_to(ROOT / ".local")
                and not args.out.is_symlink()
                and not args.out.exists(),
                "Expected new private output",
            )
            data = collect(decode(args.manifest.read_bytes()), raw, observed)
            with args.out.open("xb") as out:
                out.write(data)
        print("Python failure index only", sha(data))
        return 0
    except ERRORS:
        print("Python failure index rejected", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
