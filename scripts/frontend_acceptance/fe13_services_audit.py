"""Audit FE13 Python service attempts from one A lab and/or one B lab.

Use --a DIR1 DIR2 ... and --b DIR1 DIR2 ... for the private fe11-* folders,
in execution order within each lab. Later attempts never erase earlier ones.
--require standard --require supplement --require retention checks full
three-engine coverage. Otherwise only the listed batches are required.
--summary and --details save path-free JSON and source-linked JSONL. Neither
writes the W ledger. Named checks are review anchors, never product verdicts.
counts and distinctW include every validated attempt. latest counts one attempt per job.
"""

import argparse
from collections import Counter, defaultdict
from functools import cache
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess
import sys

from fe11_comparison import encode
from fe11_replay_review import NEGATIVE
from fe11_service_review import classify_failure, inputs, successful
from fe13_attempts import failure_context, latest_summary
from fe13_lab import verify
from pair_evidence import ASSETS, read_reports

SETS = ("standard", "supplement", "retention", "drained")
DEVICES = {"mouse": {"width": 1360, "height": 840}, "touch": {"width": 390, "height": 844}}
ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    OverflowError,
    OSError,
    subprocess.SubprocessError,
)
COMMON = {"name", "engine", "args", "status", "elapsed"}
REVIEW = (
    "未判定产品通过。只按已核对的界面断言和原生检查复核相应结果，"
    "逐项审查触发动作、受控故障、未测条件与反例。保留此前失败，不跨设备、版本或组别补齐。"
)


def need(condition, code):
    if not condition:
        raise ValueError(code)


@cache
def catalog(group, mode):
    return inputs(group, **({mode: True} if mode != "standard" else {}))


def checksum(data):
    return sha256(data).hexdigest()


def read(path):
    need(path.is_file() and not path.is_symlink(), "missing-file")
    return path.read_bytes()


def lines(data):
    need(not data or data.endswith(b"\n"), "truncated")
    return [json.loads(line) for line in data.splitlines()]


def references(root):
    """Load expected check identities, never a historical observation or verdict."""
    docs = root / "docs/progress"
    spec = {}
    for row in read_reports(docs / "frontend-fe11-services.jsonl")[1:]:
        key = row["name"], row["engine"]
        hashes = {row[g]["digest"] for g in "AB" if "digest" in row.get(g, {})}
        need(len(hashes) == 1 and key not in spec, "ambiguous-reference")
        spec[key] = hashes.pop()
    # These two probes changed harness locations after FE11. Require the exact
    # FE12 labels in order, today's verified call sites and the native column.
    moved = {}
    for row in read_reports(docs / "frontend-fe12-pairs.jsonl"):
        case = row.get("case", "")
        if (
            row["group"] in ("A", "B")
            and row.get("status") == "observed"
            and case.rsplit("-", 1)[0] in ("catalog-recovery", "task_views-parent")
        ):
            key = case, row["engine"]
            need(moved.setdefault(key, row["checks"]) == row["checks"], "ambiguous-labels")
    active = {
        item["id"]
        for file in (root / "docs/product-inventory/interactions").glob("*.jsonl")
        for item in read_reports(file)
        if item.get("life", "生效") == "生效"
    }
    need(active and moved and spec, "missing-references")
    return spec, moved, active


def check_set(probe, engine, checks, refs, mode):
    spec, moved, active = refs
    key = probe.name.replace("retention-drained-", "retention-"), engine
    actual = [(c["column"], c["id"], c["check"]) for c in checks]
    digest = checksum(encode(actual).encode())
    if digest != spec[key]:
        need(key in moved and [c["id"] for c in checks] == moved[key], "unexpected-assertions")
        site = "plan_parent_pair" if probe.suite == "task_views" else "catalog_batch_recovery_pair"
        need(
            all(c["check"].startswith(f"scripts/frontend_acceptance/{site}.mjs:") for c in checks[:-2])
            and checks[-2]["check"].startswith("scripts/frontend_acceptance/registry_fixture.mjs:"),
            "wrong-assertion-file",
        )
    native = [c for c in checks if c["column"] == "serviceChecks"]
    if mode == "supplement":
        target = probe.variant if probe.suite == "panels" else probe.suite
        need(
            len(native) == 1
            and native[0] is checks[-1]
            and native[0]["id"] == f"FE11.{target}.native"
            and native[0]["check"].startswith(probe.script.as_posix() + ":"),
            "missing-native-check",
        )
    browser = [c for c in checks if c["column"] == "checks"]
    devices = set()
    for c in browser:
        need(c["input"] in DEVICES and c["viewport"] == DEVICES[c["input"]], "wrong-device")
        devices.add(c["input"])
    if probe.suite != "registry":
        need(("touch" if probe.narrow else "mouse") in devices, "missing-device")
    anchors = []
    for c in checks:
        match = re.match(r"^(W\d{2}-\d{3})(?!\d)", c["id"])
        if match:
            need(match[1] in active, "unknown-w")
            anchors.append((match[1], c))
    return digest, anchors


def condition(probe, mode, evidence):
    if mode == "drained":
        return "shutdown-control"
    if probe.suite == "report" and probe.variant == "early-end":
        need(evidence["gaps"] == ["W19-356.earlyEnd.gap"], "missing-counterexample")
        return "counterexample"
    if evidence["gaps"]:
        return "gap"
    if evidence["negative"]:
        return "negative-checks"
    return "assertions"


def attempt(root, folder, row, probe, mode, assets, refs):
    """Only return a complete successful observation or a failure without W labels."""
    engine, status = row["engine"], row["status"]
    stem = f"{probe.name}-{engine}"
    need(row["args"] == list(probe.args), "wrong-args")
    elapsed = row["elapsed"]
    need(type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed >= 0, "wrong-elapsed")
    data = read(folder / (stem + ".jsonl"))
    log = read(folder / (stem + ".log"))
    detail = dict(status=status, rawSha256=checksum(data), logSha256=checksum(log))
    if status == "failed":
        need(set(row) == COMMON | {"reason"}, "claims-on-failure")
        raw = lines(data)
        if raw:
            need(
                len(raw) == 1
                and raw[0]["engine"] == engine
                and raw[0]["backend"] == "python"
                and all(raw[0][key] == assets[key] for key in ASSETS),
                "wrong-failed-report",
            )
            version = raw[0]["browserVersion"]
            need(re.fullmatch(r"[0-9]+(?:[.][0-9]+){0,4}", version), "bad-version")
            detail["version"] = version
            boundary = raw[0].get("boundary", {})
            if "resize" in boundary.get("categories", []):
                detail["resizeErrors"] = boundary["categories"].count("resize")
        detail["failure"] = classify_failure(raw)["failure"]
        detail.update(failure_context(raw))
        return detail, []
    need(status == "observed" and set(row) == COMMON | {"version", "limits", "checks"}, "wrong-status")
    need(not re.search(rb"Traceback|handler failed|AssertionError|unhandled", log), "fixture-error")
    raw = lines(data)
    # Verifies browser, Python, full static manifests, nonempty limits, all
    # reported fields, actual indexed checks and source locations in this lab.
    evidence = successful(root, probe, engine, row, raw, assets)
    need(
        isinstance(row["limits"], list)
        and all(isinstance(limit, str) and limit.strip() for limit in row["limits"]),
        "bad-limits",
    )
    digest, anchors = check_set(probe, engine, row["checks"], refs, mode)
    category = condition(probe, mode, evidence)
    detail.update(
        version=evidence["version"],
        condition=category,
        assertionsSha256=digest,
        limitsSha256=checksum(encode(row["limits"]).encode()),
        checks=evidence["checks"],
        serviceChecks=evidence.get("serviceChecks", []),
        negative=evidence["negative"],
        gaps=evidence["gaps"],
    )
    # Only report fixture labels, source lines and device metadata. Scope text,
    # credentials, URLs, exception messages, file names and stderr stay private.
    links = []
    for key, c in anchors:
        if c["column"] == "serviceChecks":
            kind = "native"
        elif category in ("shutdown-control", "counterexample"):
            kind = category
        elif NEGATIVE.search(c["id"]):
            kind = "negative"
        else:
            kind = "browser"
        links.append(
            dict(
                id=key,
                kind=kind,
                label=c["id"],
                source=c["check"],
                column=c["column"],
                index=c["index"],
                device=c.get("input"),
                viewport=c.get("viewport"),
                scopeSha256=checksum(c["scope"].encode()),
            )
        )
    return detail, links


def inspect_run(root, folder, group, number, assets, refs):
    """Quarantine a whole malformed/incomplete run. Keep its failure count."""
    run = dict(record="run", group=group, run=number, failures=0)
    step = "snapshot"
    try:
        data = read(folder / "snapshot.json")
        snap = json.loads(data)
        flags = [mode for mode in SETS[1:] if mode in snap]
        need(len(flags) <= 1 and all(snap[f] is True for f in flags), "bad-mode")
        mode = flags[0] if flags else "standard"
        selected = snap["selected"]
        need(type(selected) is int and 0 < selected <= len(catalog(group, mode)), "bad-count")
        need(
            snap == dict(group=group, selected=selected, **assets, **{k: True for k in flags}), "bad-snapshot"
        )
        run.update(mode=mode, selected=selected, snapshotSha256=checksum(data))
        step = "results"
        data = read(folder / "results.jsonl")
        run.update(resultsSha256=checksum(data), received=0)
        rows = []
        for i, line in enumerate(data.splitlines(keepends=True), 1):
            step = f"result-{i}"
            need(line.endswith(b"\n"), "truncated")
            row = json.loads(line)
            rows.append(row)
            run["received"] += 1
            if row.get("status") == "failed":
                run["failures"] += 1
                key = row["name"], row["engine"]
                if key in catalog(group, mode):
                    run.setdefault("failedRows", []).append([i, *key])
        step = "count"
        need(len(rows) == selected, "wrong-count")
        output = []
        seen = set()
        for line, row in enumerate(rows, 1):
            step = f"result-{line}"
            key = row["name"], row["engine"]
            need(key in catalog(group, mode) and key not in seen, "unknown-or-duplicate")
            seen.add(key)
            probe = catalog(group, mode)[key]
            detail, links = attempt(root, folder, row, probe, mode, assets, refs)
            coords = dict(group=group, run=number, line=line, mode=mode, case=key[0], engine=key[1])
            output.append(
                (
                    dict(record="attempt", **coords, **detail),
                    [dict(record="W", **coords, **link) for link in links],
                )
            )
        step = "raw-set"
        expect = {"results.jsonl"} | {f"{case}-{engine}.jsonl" for case, engine in seen}
        need({p.name for p in folder.glob("*.jsonl")} == expect, "unpaired-reports")
        need(
            {p.name for p in folder.glob("*.log")} == {f"{case}-{engine}.log" for case, engine in seen},
            "unpaired-logs",
        )
        return run, output
    except ERRORS:
        run["invalid"] = step
        return run, []


def audit(commit, batches, required=()):
    need(re.fullmatch("[a-f0-9]{40}", commit) and batches and set(batches) <= {"A", "B"}, "arguments")
    need(set(required) <= set(SETS), "unknown-set")
    summary = dict(checkout=commit, groups={}, versions={}, required=list(required), review=REVIEW)
    details = []
    histories = defaultdict(list)
    for group, folders in sorted(batches.items()):
        need(folders, "no-runs")
        root = folders[0].parent.parent.resolve()
        need(
            all(
                f.parent.name == ".local"
                and f.parent.parent.resolve() == root
                and f.name.startswith("fe11-" + group + "-")
                and not f.is_symlink()
                and not f.parent.is_symlink()
                for f in folders
            )
            and len({f.resolve() for f in folders}) == len(folders),
            "different-or-duplicate-runs",
        )
        info = verify(root)
        need(info["checkout"] == commit and info["group"] == group, "different-candidate")
        for field in ("backend", "backendTree", "matrix", "matrixSha256"):
            need(summary.setdefault(field, info[field]) == info[field], "different-contract")
        refs = references(root)
        assets = {key: info[key] for key in ASSETS}
        counts = Counter()
        labels = defaultdict(set)
        latest_jobs = {}
        coverage = {mode: dict(expected=len(catalog(group, mode)), present=0) for mode in SETS}
        summary["groups"][group] = dict(
            frontend=info["frontend"],
            tree=info["tree"],
            **assets,
            runs=len(folders),
            counts=counts,
            coverage=coverage,
        )
        for i, folder in enumerate(folders, 1):
            run, rows = inspect_run(root, folder, group, i, assets, refs)
            details.append(run)
            if "invalid" in run:
                counts["invalidRuns"] += 1
                counts["quarantinedFailures"] += run["failures"]
                summary["groups"][group].setdefault("invalid", []).append(
                    {k: run[k] for k in ("run", "invalid", "selected", "received", "failures") if k in run}
                )
                continue
            for item, links in rows:
                if version := item.get("version"):
                    need(
                        summary["versions"].setdefault(item["engine"], version) == version,
                        "different-browser",
                    )
                counts[item["status"]] += 1
                counts["browserChecks"] += len(item.get("checks", ()))
                counts["serviceChecks"] += len(item.get("serviceChecks", ()))
                if "condition" in item:
                    counts[item["condition"]] += 1
                for link in links:
                    labels[link["kind"]].add(link["id"])
                latest_jobs[item["case"], item["engine"]] = item, links
                histories[(item["case"], item["engine"], group)].append(item)
                details.extend((item, *links))
        summary["groups"][group]["latest"] = latest_summary(latest_jobs.values())
        summary["groups"][group]["distinctW"] = {k: len(v) for k, v in labels.items()}
    paired = Counter()
    for case, engine in sorted({(name, e) for name, e, _ in histories}):
        pair = dict(record="pair", case=case, engine=engine)
        for group in sorted(batches):
            attempts = histories.get((case, engine, group), [])
            if not attempts:
                pair[group] = {"latest": "absent"}
                continue
            last = attempts[-1]
            report = summary["groups"][group]
            counts = report["counts"]
            report["coverage"][last["mode"]]["present"] += 1
            states = [i.get("condition", i["status"]) for i in attempts]
            pair[group] = dict(
                latest=states[-1],
                attempts=[[i["run"], i["line"], state] for i, state in zip(attempts, states, strict=True)],
            )
            counts["repeatedJobs"] += len(states) > 1
            counts["failedLatest"] += states[-1] == "failed"
            counts["rerunAfterFailure"] += "failed" in states[:-1] and states[-1] != "failed"
        if len(batches) == 2:
            paired[pair["A"]["latest"] + "/" + pair["B"]["latest"]] += 1
        details.append(pair)
    summary["pairs"] = paired
    for group, report in summary["groups"].items():
        for mode, data in report["coverage"].items():
            data["missing"] = data["expected"] - data["present"]
            if mode in required:
                report["counts"]["missingRequired"] += data["missing"]
                for case, engine in catalog(group, mode):
                    if (case, engine, group) not in histories:
                        details.append(
                            dict(record="missing", group=group, mode=mode, case=case, engine=engine)
                        )
    issues = [v["counts"] for v in summary["groups"].values()]
    # Exit 1 preserves even recovered failures. Exit 2 marks incomplete evidence.
    code = (
        2
        if any(c["invalidRuns"] or c["missingRequired"] for c in issues)
        else int(any(c["failed"] for c in issues))
    )
    summary["exit"] = code
    return summary, details


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    for group in "ab":
        parser.add_argument("--" + group, metavar="DIR", type=Path, nargs="+", action="extend")
    parser.add_argument("--require", choices=SETS, action="append", default=[])
    parser.add_argument(
        "--details", type=Path, help="De-identified JSONL with all run, attempt, W and pair records"
    )
    parser.add_argument("--summary", type=Path, help="Compact JSON summary, otherwise stdout")
    args = parser.parse_args(argv)
    batches = {g: paths for g in "AB" if (paths := getattr(args, g.lower()))}
    try:
        summary, details = audit(args.commit, batches, args.require)
    except ERRORS:
        print("Invalid candidate, browser version or run selection. No evidence exported.", file=sys.stderr)
        return 2
    try:
        paths = [path for path in (args.details, args.summary) if path]
        need(
            len({p.resolve() for p in paths}) == len(paths)
            and all(not p.exists() and not p.is_symlink() for p in paths),
            "output-exists",
        )
        if args.details:
            with args.details.open("x", encoding="utf-8") as output:
                output.write(encode(dict(record="summary", **summary)) + "\n")
                for item in details:
                    output.write(encode(item) + "\n")
        if args.summary:
            with args.summary.open("x", encoding="utf-8") as output:
                output.write(encode(summary) + "\n")
        else:
            print(encode(summary))
    except ERRORS:
        print("Cannot write audit. Use separate, new output files in a writable directory.", file=sys.stderr)
        return 2
    return summary["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
