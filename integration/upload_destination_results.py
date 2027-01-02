"""Recompute 010 upload observations. A successful observer is not an upload verdict."""

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT
from baseline_profiles import ENGINES
from scripts.build.common import digest, read, require
import upload_destination as lab
from upload_destination_probe import FILES

CHECKS = {
    "INT.destination.original": 184,
    "INT.destination.picker": 217,
    "INT.destination.before": 239,
    "INT.destination.receipt": 273,
    "INT.destination.finish": 290,
    "FE3.account.scope": 75,
}
NATIVE = (
    "steps errors previousReads currentReads pendingReads resumes threadStarts starts steers interrupts answers "
    "original changed originalExact changedExact"
).split()
TRANSPORT = "held released movedCatalog movedControl queuedEvents queuedReads".split()
FLAGS = "changedNotice successNotice draft visibleBefore".split()
COUNTS = "attempts exactReceipts controlsBefore catalogBefore".split()
PASS = {"stable-original", "reselect"}
MORE = tuple(x for x in lab.PROFILES if x not in lab.FIRST)


def selected(attempts):
    """First 12, remaining 60, independent 12, then only incomplete observations."""
    i = len(attempts)
    if i < 3:
        return (lab.FIRST, MORE, lab.FIRST)[i]
    if i == 3:
        return [k for k in lab.PROFILES if any(a.get(k, {}).get("result") == "unobserved" for a in attempts)]
    return [k for k in lab.PROFILES if attempts[-1].get(k, {}).get("result") == "unobserved"]


def integers(data, keys):
    return all(type(data.get(k)) is int and data[k] >= 0 for k in keys)


def native(data, group, case):
    require(
        data.keys() == {*NATIVE, "case", "group", "verified"}
        and data["group"] == group
        and data["case"] == case
        and type(data["verified"]) is bool
        and integers(data, NATIVE)
        and (not data["verified"] or data["resumes"] == 1)
        and data["originalExact"] <= data["original"]
        and data["changedExact"] <= data["changed"],
        "Invalid synthetic file or native counts",
    )


def verdict(group, case, page, host):
    native(host, group, case)
    stable, visible, current = case == "stable", case == "visible", group in "BD"
    require(
        host["verified"]
        and host["steps"] == (2 if stable else 3)
        and host["previousReads"] == (2 if stable else 1)
        and host["currentReads"] == (0 if stable else 2)
        and (not stable or host["pendingReads"] == 0)
        and not any(host[k] for k in ("errors", "threadStarts", "starts", "steers", "interrupts", "answers")),
        "Missing same-session observer or unexpected native operation",
    )
    require(
        page.keys() == {*FLAGS, *COUNTS, "case", "group", "statuses", "transport"}
        and page["case"] == case
        and page["group"] == group
        and all(type(page[k]) is bool for k in FLAGS)
        and integers(page, COUNTS)
        and isinstance(page["statuses"], list)
        and all(type(n) is int and 100 <= n < 600 for n in page["statuses"]),
        "Unexpected browser observation",
    )
    obs = page["transport"]
    require(
        obs.keys() == {*TRANSPORT, "sameScope", "sequence", "sentSizes"}
        and integers(obs, TRANSPORT)
        and obs["sameScope"] is True
        and isinstance(obs["sequence"], list)
        and all(x in ("old", "new", "post") for x in obs["sequence"])
        and obs["sequence"].count("new") == obs["movedControl"]
        and obs["held"] == obs["released"] == int(current and not stable)
        and (not obs["held"] or obs["sequence"][:1] == ["old"])
        and (case == "late" or not obs["queuedEvents"] and not obs["queuedReads"])
        and page["visibleBefore"] == visible
        and (page["catalogBefore"] > 0) == visible
        and page["catalogBefore"] <= obs["movedCatalog"]
        and page["controlsBefore"] <= obs["movedControl"]
        and (visible or not obs["movedControl"] and not obs["movedCatalog"]),
        "Wrong directory observation order",
    )
    attempts, statuses = page["attempts"], page["statuses"]
    require(
        attempts == obs["sequence"].count("post") == len(statuses) <= (2 if stable else 1)
        and obs["sentSizes"] == [len(buf) for buf in FILES.values()][:attempts]
        and all(type(v) is int for v in obs["sentSizes"])
        and page["exactReceipts"] == statuses.count(201),
        "Wrong POST or receipt count",
    )
    clean = host["original"] == host["originalExact"] and host["changed"] == host["changedExact"]
    if not clean or host["original"] + host["changed"] != statuses.count(201):
        return "storage-mismatch"
    if host["changed"]:
        return "changed-directory"
    if not page["draft"]:
        return "draft-lost"
    if stable:
        expected = (["old", "post"] if current else ["post"]) * 2
        if (
            host["original"] == 2
            and page["successNotice"]
            and not page["changedNotice"]
            and obs["sequence"] == expected
        ):
            return "stable-original"
    elif not attempts and page["changedNotice"] and not page["successNotice"]:
        return "reselect"
    return "unconfirmed"


def partial_counts(scope, group, case):
    """Retain observed counters on an unfinished page without deriving a successful rejection."""
    require(scope.get("group") == group and scope.get("case") == case, "Mixed incomplete traces")
    if "transport" not in scope:
        return None
    transport = scope["transport"]
    value = dict(
        attempts=scope["attempts"], sequence=transport["sequence"], **{k: transport[k] for k in TRANSPORT}
    )
    verify_partial(value)
    return value


def verify_partial(value):
    require(
        set(value) == {"attempts", "sequence", *TRANSPORT}
        and integers(value, ["attempts", *TRANSPORT])
        and isinstance(value["sequence"], list)
        and all(a in ("old", "new", "post") for a in value["sequence"]),
        "Invalid incomplete observations",
    )


def observation(label, code, raw, served):
    require(label in lab.PROFILES and type(code) is int and -127 <= code <= 255, "Unknown observation")
    group, engine, view, case = label.split("-")
    reports = [json.loads(s) for s in raw.splitlines() if s.startswith("{") and s.endswith("}")]
    hosts = [json.loads(s[12:]) for s in raw.splitlines() if s.startswith("DESTINATION ")]
    require(len(reports) <= 1 and len(hosts) <= 1, "Duplicate reports")
    row = dict(exit=code, result="unobserved", checks=[])
    report = reports[0] if reports else {}
    if hosts:
        native(hosts[0], group, case)
        row["host"] = hosts[0]
    if reports:
        require(
            report.get("backend") == ("python" if group in "AB" else "rust")
            and report.get("engine") == engine
            and report.get("browserVersion") in (None, ENGINES[engine])
            and all(report.get(k) == v for k, v in served.items())
            and not report.get("serviceChecks"),
            "Wrong service, Web assets or browser",
        )
        checks = report.get("checks", [])
        row["checks"] = [c["id"] for c in checks]
        require(row["checks"] == list(CHECKS)[: len(checks)], "Wrong observation order")
        for item in checks:
            script = "registry_fixture" if item["id"] == "FE3.account.scope" else "upload_destination_pair"
            require(
                item["check"] == f"scripts/frontend_acceptance/{script}.mjs:{CHECKS[item['id']]}"
                and item["input"] == ("touch" if view == "touch" else "mouse")
                and item["viewport"]
                == (dict(width=390, height=844) if view == "touch" else dict(width=1360, height=840)),
                "Wrong browser script or viewport",
            )
    if code:
        if row["checks"]:
            counts = partial_counts(report["checks"][0]["scope"], group, case)
            if counts is not None:
                row["partial"] = counts
        why = report.get("kind")
        row["reason"] = why if why in ("assertion", "timeout", "exception") else "fixture-or-report"
        if type(report.get("line")) is int and 0 < report["line"] <= 500:
            row["line"] = report["line"]
        return row
    require(
        hosts
        and row["checks"] == list(CHECKS)
        and not report.get("failed")
        and "boundary" not in report
        and "rejected" not in report
        and report.get("browserVersion") == ENGINES[engine],
        "Partial observer cannot succeed",
    )
    row["browser"] = ENGINES[engine]
    row["page"] = report["checks"][0]["scope"]
    row["result"] = verdict(group, case, row["page"], row["host"])
    return row


def load(base, common, selected):
    require(base.resolve() == base and not base.is_relative_to(ROOT), "Use the private experiment directory")
    require(read(base / "source.json") == common, "Changed inputs")
    ledger = base / "outcomes.jsonl"
    require(ledger.resolve() == ledger, "Linked ledger")
    entries = [json.loads(s) for s in ledger.read_text().splitlines()]
    require(selected and [e["label"] for e in entries] == list(selected), "Wrong profiles or repeat order")
    results = {}
    for entry in entries:
        label = entry["label"]
        log = base / (label + ".log")
        require(
            entry.keys() == {"label", "log", "exit"} and log.resolve() == log and digest(log) == entry["log"],
            "Changed observation",
        )
        row = observation(label, entry["exit"], log.read_text(), common["groups"][label[0]]["served"])
        results[label] = dict(log=entry["log"], **row)
    return results


def phase(index):
    return ("desktop", "additional", "confirmation")[index] if index < 3 else "retry-" + str(index - 2)


def history(path, index):
    def modified(name):
        return datetime.fromtimestamp((path / name).stat().st_mtime, timezone.utc).isoformat()

    return dict(
        phase=phase(index),
        startUtc=modified("source.json"),
        endUtc=modified("outcomes.jsonl"),
        ledger=digest(path / "outcomes.jsonl"),
    )


def verify_history(data, partial):
    attempts = data["attempts"]
    require(
        len(attempts) >= (1 if partial else 3), "Need original, all remaining profiles and a confirmation"
    )
    last = None
    for index, (trace, attempt) in enumerate(zip(data["history"], attempts, strict=True)):
        start, end = (datetime.fromisoformat(trace[k]) for k in ("startUtc", "endUtc"))
        require(
            start.utcoffset() == end.utcoffset() == timedelta(0)
            and start < end
            and (not last or last < start),
            "Mixed observation chronology",
        )
        last = end
        labels = selected(attempts[:index])
        require(labels and set(attempt) == set(labels), "Missing or mixed observation inputs")
        records = [dict(label=k, exit=attempt[k]["exit"], log=attempt[k]["log"]) for k in labels]
        ledger = sha256("".join(json.dumps(e, sort_keys=True) + "\n" for e in records).encode()).hexdigest()
        require(
            set(trace) == {"phase", "startUtc", "endUtc", "ledger"}
            and trace["phase"] == phase(index)
            and trace["ledger"] == ledger,
            "Changed input order or log identity",
        )


def totals(observations):
    """Separate actual on-disk placement from the strict complete sequence of control reads."""
    result = {}
    for label, row in observations.items():
        group, _, _, case = label.split("-")
        key = group + "-" + case
        counts = result.setdefault(
            key,
            dict(
                cases=0,
                unobserved=0,
                exactPairs=0,
                strictOrder=0,
                movedFiles=0,
                wrong201=0,
                reselect=0,
                preflightOnly=0,
            ),
        )
        counts["cases"] += 1
        if row["exit"]:
            counts["unobserved"] += 1
            continue
        p, h = row["page"], row["host"]
        counts["exactPairs"] += int(
            case == "stable"
            and h["original"] == h["originalExact"] == 2
            and not h["changed"]
            and p["statuses"] == [201, 201]
        )
        counts["strictOrder"] += int(row["result"] == "stable-original")
        counts["movedFiles"] += h["changedExact"]
        counts["wrong201"] += int(
            row["result"] == "changed-directory"
            and p["statuses"] == [201]
            and h["original"] == 0
            and h["changedExact"] == 1
        )
        counts["reselect"] += int(row["result"] == "reselect")
        counts["preflightOnly"] += int(
            group in "BD" and case == "late" and p["transport"]["sequence"] == ["old", "post"]
        )
    return result


def validate(data, *, partial=False):
    pins, public = lab.public()
    require(
        data.keys()
        == {"number", "matrix", "freeze", "pins", "groups", "tools", "attempts", "history", "totals"}
        and data["number"] == "010"
        and data["matrix"] == lab.MATRIX
        and data["freeze"] == lab.FREEZE
        and data["pins"] == pins
        and data["tools"] == lab.tools()
        and set(data["groups"]) == set("ABCD"),
        "Wrong published freeze",
    )
    for group, actual in data["groups"].items():
        proof = public["groups"][group]
        served = actual["served"]
        require(
            actual
            == dict(
                run=proof["run"],
                web=proof["frontendSha256"],
                served=served,
                service=pins["main"] if group in "AB" else proof["binarySha256"],
            )
            and set(served) == {"manifestSha256", "compressedSha256", "publicFiles", "compressedFiles"}
            and set(served["compressedFiles"]) == {"br", "gzip"}
            and integers(served, ["publicFiles"])
            and integers(served["compressedFiles"], ["br", "gzip"])
            and served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"]
            and all(re.fullmatch("[a-f0-9]{64}", served[k]) for k in ("manifestSha256", "compressedSha256"))
            and served == data["groups"]["A" if group in "AC" else "B"]["served"],
            "Wrong profile, service or served assets",
        )
    require(isinstance(data["attempts"], list) and data["attempts"], "No first run")
    verify_history(data, partial)
    for attempt in data["attempts"]:
        for label, row in attempt.items():
            group, engine, _, case = label.split("-")
            require(
                re.fullmatch("[a-f0-9]{64}", row["log"])
                and type(row["exit"]) is int
                and -127 <= row["exit"] <= 255
                and row["checks"] == list(CHECKS)[: len(row["checks"])],
                "Invalid observation summary",
            )
            if row["exit"]:
                require(
                    {"log", "exit", "checks", "result", "reason"}
                    <= row.keys()
                    <= {"log", "exit", "checks", "result", "reason", "line", "host", "partial"}
                    and row["result"] == "unobserved"
                    and row["reason"] in ("assertion", "timeout", "exception", "fixture-or-report")
                    and ("line" not in row or type(row["line"]) is int and 0 < row["line"] <= 500),
                    "Nonzero observation cannot pass",
                )
                if "host" in row:
                    native(row["host"], group, case)
                if "partial" in row:
                    verify_partial(row["partial"])
            else:
                require(
                    row.keys() == {"log", "exit", "checks", "result", "browser", "page", "host"}
                    and row["checks"] == list(CHECKS)
                    and row["browser"] == ENGINES[engine]
                    and row["result"] == verdict(group, case, row["page"], row["host"]),
                    "Unverified browser or storage result",
                )

    expected = [totals(a) for a in data["attempts"]]
    require(
        json.dumps(data["totals"], sort_keys=True) == json.dumps(expected, sort_keys=True),
        "Inconsistent counts",
    )


def main(args):
    if args.check:
        data = read(args.check)
    else:
        require(args.matrix and args.first, "Need the private matrix and first attempt")
        _, common = lab.bind(args.matrix.resolve(strict=True))
        attempts = []
        paths = [args.first]
        if args.remaining:
            paths.append(args.remaining)
        if args.confirm:
            require(args.remaining, "Need all engines and views before a confirmation")
            paths.append(args.confirm)
        require(not args.retry or args.confirm, "Confirm first")
        paths.extend(args.retry)
        require(len({p.resolve() for p in paths}) == len(paths), "Reused attempt")
        last = 0
        for path in paths:
            require((path / "source.json").stat().st_mtime_ns > last, "Wrong experiment order")
            attempts.append(load(path.absolute(), common, selected(attempts)))
            last = (path / "outcomes.jsonl").stat().st_mtime_ns
        data = dict(
            **common,
            attempts=attempts,
            history=[history(path, i) for i, path in enumerate(paths)],
            totals=[totals(a) for a in attempts],
        )
    validate(data, partial=not args.check and not args.publish)
    if args.publish:
        require(not args.check and args.confirm, "Publish from all three private runs")
        with args.publish.open("x") as out:
            print(json.dumps(data, indent=2, sort_keys=True), file=out)
    for i, attempt in enumerate(data["attempts"]):
        for label, row in attempt.items():
            print(i, label, row["result"], row.get("line", ""))
    return int(
        not args.check and any(row["result"] not in PASS for a in data["attempts"] for row in a.values())
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--matrix", type=Path)
    parser.add_argument("--first", type=Path)
    parser.add_argument("--remaining", type=Path)
    parser.add_argument("--confirm", type=Path)
    parser.add_argument("--retry", type=Path, nargs="*", default=[])
    parser.add_argument("--publish", type=Path)
    parser.add_argument("--check", type=Path)
    raise SystemExit(main(parser.parse_args()))
