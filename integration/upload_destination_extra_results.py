"""Recheck supplemental file-chooser trials including the 011 same-input control."""

import argparse
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, require
from scripts.build.common import digest, read
import upload_destination as base
import upload_destination_extra as lab
import upload_destination_results as direct

STEPS = {
    "INT.destination.original": 359,
    "INT.destination.extraPicker": 226,
    "INT.destination.extraTiming": 284,
    "INT.destination.extraReceipt": 307,
    "INT.destination.finish": 374,
    "FE3.account.scope": 75,
}
FLAGS = "changedNotice successNotice draft cancelEnabled confirmDisabled firstStored cancelNotice".split()
GOOD = {"stable-original", "reselect", "confirmed-original", "cancelled", "blocked-offer", "stopped-between"}


def verdict(group, case, page, host):
    direct.native(host, group, case)
    changed = case in ("between", "confirmed", "waiting")
    withheld = case in ("cancel", "confirmed")
    require(
        host["verified"]
        and host["steps"] == 2 + int(changed)
        and host["previousReads"] == 2 - int(changed)
        and host["currentReads"] == 2 * int(changed)
        and not any(host[k] for k in ("errors", "threadStarts", "starts", "steers", "interrupts", "answers"))
        and (changed or not host["pendingReads"]),
        "Unverified same-thread scope",
    )
    require(
        set(page) == {*FLAGS, "group", "case", "statuses", "attempts", "exactReceipts", "transport"}
        and page["case"] == case
        and page["group"] == group
        and all(type(page[k]) is bool for k in FLAGS)
        and direct.integers(page, ["attempts", "exactReceipts"])
        and isinstance(page["statuses"], list)
        and all(type(s) is int and 100 <= s < 600 for s in page["statuses"]),
        "Unexpected supplementary page fields",
    )
    obs = page["transport"]
    require(
        obs.keys() == {*direct.TRANSPORT, "sameScope", "sequence", "sentSizes"}
        and direct.integers(obs, direct.TRANSPORT)
        and obs["sameScope"] is True
        and isinstance(obs["sequence"], list)
        and all(x in ("old", "new", "post") for x in obs["sequence"])
        and obs["sequence"].count("new") == obs["movedControl"]
        and obs["held"] == obs["released"] == int(withheld)
        and (not obs["held"] or obs["sequence"][:1] == ["old"])
        and (case == "between" or not obs["queuedEvents"] and not obs["queuedReads"])
        and (case in ("confirmed", "waiting")) == bool(obs["movedCatalog"])
        and (changed or not obs["movedControl"])
        and page["firstStored"] is (case == "between"),
        "Unverified delivery sequence",
    )
    if case == "between":
        sequence = obs["sequence"]
        require(
            "post" in sequence
            and ("new" not in sequence or sequence.index("post") < sequence.index("new"))
            and page["statuses"][:1] == [201]
            and host["originalExact"] == 1,
            "Expected a verified first file before the new directory",
        )
    statuses = page["statuses"]
    sizes = [15, 16] if case == "between" else [15] if case == "cancel" else [1048577]
    require(
        page["attempts"] == len(statuses) == obs["sequence"].count("post") <= len(sizes)
        and obs["sentSizes"] == sizes[: len(statuses)]
        and all(type(n) is int for n in obs["sentSizes"])
        and page["exactReceipts"] == statuses.count(201),
        "Bad request or response",
    )
    if any(host[k] != host[k + "Exact"] for k in ("original", "changed")) or (
        host["original"] + host["changed"] != statuses.count(201)
    ):
        return "storage-mismatch"
    if host["changed"]:
        return "changed-directory"
    if not page["draft"]:
        return "draft-lost"
    if case == "offer" and statuses == [201] and page["successNotice"]:
        return "confirmed-original"
    if case == "waiting" and not statuses and page["cancelEnabled"]:
        return "blocked-offer" if page["confirmDisabled"] else "still-enabled"
    if case == "cancel" and not statuses and page["cancelNotice"] and page["cancelEnabled"]:
        return "cancelled"
    if case == "confirmed" and not statuses and page["changedNotice"]:
        return "reselect"
    if case == "between" and statuses == [201] and page["changedNotice"] and obs["movedControl"]:
        return "stopped-between"
    return "unconfirmed"


def observation(label, code, data, served):
    group, engine, view, case = label.split("-")
    if case in lab.DIRECT:
        return direct.observation(label, code, data, served)
    require(
        case in lab.CASES and engine == "chromium" and view == "desktop" and type(code) is int,
        "Unsupported supplemental case",
    )
    raw = [json.loads(line) for line in data.splitlines() if line.startswith("{") and line.endswith("}")]
    traces = [json.loads(line[12:]) for line in data.splitlines() if line.startswith("DESTINATION ")]
    require(len(raw) <= 1 and len(traces) <= 1, "Duplicate evidence")
    report = raw[0] if raw else {}
    checks = report.get("checks", [])
    row = dict(exit=code, checks=[s["id"] for s in checks], result="unobserved")
    if traces:
        direct.native(traces[0], group, case)
        row["host"] = traces[0]
    if raw:
        require(
            report.get("backend") == ("python" if group in "AB" else "rust")
            and report.get("engine") == engine
            and report.get("browserVersion") in (None, direct.ENGINES[engine])
            and all(report.get(k) == v for k, v in served.items())
            and not report.get("serviceChecks")
            and row["checks"] == list(STEPS)[: len(checks)],
            "Changed observer, assets or service",
        )
        for item in checks:
            filename = "registry_fixture.mjs" if item["id"] == "FE3.account.scope" else lab.SCRIPT
            require(
                item["input"] == "mouse"
                and item["viewport"] == dict(width=1360, height=840)
                and item["check"] == f"scripts/frontend_acceptance/{filename}:{STEPS[item['id']]}",
                "Wrong script or viewport",
            )
    if code:
        if checks:
            counts = direct.partial_counts(checks[0]["scope"], group, case)
            if counts is not None:
                row["partial"] = counts
        kind = report.get("kind")
        row["reason"] = kind if kind in ("assertion", "timeout", "exception") else "fixture-or-report"
        if type(report.get("line")) is int and 0 < report["line"] <= 500:
            row["line"] = report["line"]
        return row
    require(
        traces
        and row["checks"] == list(STEPS)
        and report.get("browserVersion") == direct.ENGINES[engine]
        and not report.get("failed")
        and "boundary" not in report
        and "rejected" not in report,
        "Incomplete observation",
    )
    row.update(browser=direct.ENGINES[engine], page=checks[0]["scope"])
    row["result"] = verdict(group, case, row["page"], row["host"])
    return row


def load(folder, source, labels):
    require(
        folder == folder.resolve()
        and not folder.is_relative_to(ROOT)
        and read(folder / "source.json") == source,
        "Wrong private source",
    )
    path = folder / "outcomes.jsonl"
    require(path.resolve() == path, "Linked ledger")
    entries = [json.loads(line) for line in path.read_text().splitlines()]
    require(labels and [item["label"] for item in entries] == labels, "Partial or repeated inputs")
    result = {}
    for entry in entries:
        label = entry["label"]
        log = folder / (label + ".log")
        require(
            log.resolve() == log and set(entry) == {"exit", "label", "log"} and digest(log) == entry["log"],
            "Changed private observation",
        )
        row = observation(label, entry["exit"], log.read_text(), source["groups"][label[0]]["served"])
        result[label] = dict(log=entry["log"], **row)
    return result


def validate(number, data):
    pins, published = lab.public(number)
    source = data["source"]
    require(
        data.keys() == {"source", "attempts"}
        and data["attempts"]
        and source.keys() == {"number", "freeze", "pins", "matrix", "tools", "extra", "groups"}
        and source["number"] == number
        and source["pins"] == pins
        and source["matrix"] == (base.MATRIX if number == "010" else lab.MATRIX)
        and source["freeze"] == (base.FREEZE if number == "010" else lab.FREEZE)
        and source["tools"]
        == base.tools() | {"upload_destination_extra.py": digest(Path(lab.__file__)), **lab.SOURCES}
        and source["extra"] == {k: sha256(v).hexdigest() for k, v in lab.projected().items()}
        and set(source["groups"]) == set(lab.OPTIONS[number]),
        "Wrong test or build source",
    )
    for g, meta in source["groups"].items():
        proof = published["groups"][g]
        served = meta["served"]
        require(
            meta
            == dict(
                run=proof["run"],
                web=proof["frontendSha256"],
                served=served,
                service=pins["main"] if g in "AB" else proof["binarySha256"],
            )
            and served == source["groups"]["A" if g in "AC" else "B"]["served"]
            and served.keys() == {"publicFiles", "compressedFiles", "manifestSha256", "compressedSha256"}
            and direct.integers(served, ["publicFiles"])
            and set(served["compressedFiles"]) == {"br", "gzip"}
            and direct.integers(served["compressedFiles"], ["br", "gzip"])
            and served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"]
            and all(re.fullmatch("[0-9a-f]{64}", served[k]) for k in ("manifestSha256", "compressedSha256")),
            "Unexpected build receipt",
        )
    labels = lab.labels(number)
    last = None
    for i, attempt in enumerate(data["attempts"]):
        rows = attempt["results"]
        start, end = (datetime.fromisoformat(attempt[k]) for k in ("startUtc", "endUtc"))
        require(
            labels
            and set(rows) == set(labels)
            and attempt["phase"] == ("retry" if i else "first")
            and attempt.keys() == {"phase", "startUtc", "endUtc", "ledger", "results"}
            and start.utcoffset() == end.utcoffset() == timedelta(0)
            and start < end
            and (not last or last < start),
            "Reused or missing trial",
        )
        last = end
        entries = [dict(label=k, exit=rows[k]["exit"], log=rows[k]["log"]) for k in labels]
        ledger = sha256("".join(json.dumps(e, sort_keys=True) + "\n" for e in entries).encode()).hexdigest()
        require(attempt["ledger"] == ledger, "Changed trial order")
        for label, row in rows.items():
            group, _, _, case = label.split("-")
            steps = list(direct.CHECKS if case in lab.DIRECT else STEPS)
            require(
                type(row["exit"]) is int
                and -127 <= row["exit"] <= 255
                and re.fullmatch("[a-f0-9]{64}", row["log"])
                and row["checks"] == steps[: len(row["checks"])],
                "Wrong original trace",
            )
            if row["exit"]:
                require(
                    {"log", "exit", "checks", "result", "reason"}
                    <= row.keys()
                    <= {"log", "exit", "checks", "result", "reason", "host", "line", "partial"}
                    and row["result"] == "unobserved"
                    and row["reason"] in ("timeout", "assertion", "exception", "fixture-or-report")
                    and ("line" not in row or type(row["line"]) is int and 0 < row["line"] <= 500),
                    "An observer error cannot verify an outcome",
                )
                if "host" in row:
                    direct.native(row["host"], group, case)
                if "partial" in row:
                    direct.verify_partial(row["partial"])
                continue
            classify = direct.verdict if case in lab.DIRECT else verdict
            require(
                row.keys() == {"log", "exit", "checks", "result", "host", "page", "browser"}
                and row["browser"] == direct.ENGINES["chromium"]
                and row["checks"] == steps
                and row["result"] == classify(group, case, row["page"], row["host"]),
                "Wrong upload verdict",
            )
        labels = [k for k in labels if rows[k]["result"] == "unobserved"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("number", choices=lab.OPTIONS)
    cli.add_argument("--check", type=Path)
    cli.add_argument("--matrix", type=Path)
    cli.add_argument("--first", type=Path)
    cli.add_argument("--retry", type=Path, nargs="*", default=[])
    cli.add_argument("--publish", type=Path)
    args = cli.parse_args()
    if args.check:
        data = read(args.check)
    else:
        require(args.matrix and args.first, "Original experiment needed")
        _, source = lab.bind(args.number, args.matrix.resolve(strict=True))
        data = dict(source=source, attempts=[])
        labels = lab.labels(args.number)
        for i, folder in enumerate([args.first, *args.retry]):
            rows = load(folder.absolute(), source, labels)
            data["attempts"].append(
                direct.history(folder, i) | dict(phase="retry" if i else "first", results=rows)
            )
            labels = [k for k in labels if rows[k]["result"] == "unobserved"]
    validate(args.number, data)
    if args.publish:
        require(not args.check, "Publish only from private counts")
        with args.publish.open("x") as out:
            print(json.dumps(data, sort_keys=True, indent=2), file=out)
    for i, a in enumerate(data["attempts"]):
        for k, v in a["results"].items():
            print(i, k, v["result"], v.get("line", ""))
    raise SystemExit(
        int(
            not args.check
            and any(r["result"] not in GOOD for a in data["attempts"] for r in a["results"].values())
        )
    )
