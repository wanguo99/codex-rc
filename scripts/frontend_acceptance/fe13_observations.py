"""Join a published observation index to a single candidate.

Recompute the projection and its denominators without importing raw traces into
Git. Only fe13_evidence.collect can re-audit the underlying private runs.
"""

from hashlib import sha256
import json

from fe11_baseline import require
import fe13_evidence as evidence
from fe13_lab import inputs
from fe13_services_audit import SETS, catalog

# Keep the channels separate even when both were run by the same browser.
LABELS = {
    "web": set(evidence.INDEX_LEVELS),
    "replay": {
        "assertion",
        "qualified",
        "derived",
        "order-trace",
        "retried",
        "native",
        "python-check",
        "negative-label",
        "dispatch-label",
        "negative-text",
        "controlled-text",
        "trigger-text",
    },
    "services": {
        "browser",
        "native",
        "negative",
        "retried",
        "shutdown-control",
        "counterexample",
        "case/shutdown-control",
        "case/counterexample",
        "case/negative-checks",
        "case/gap",
    },
}


def decode(labels, channel):
    """One Web level per runtime. Python observations can carry several labels."""
    require(isinstance(labels, dict) and labels, "Missing observation labels")
    require(labels.keys() <= LABELS[channel], "Unknown observation label")
    codes = {code: name for name, code in evidence.CORES.items()}
    seen = set()
    result = {}
    for label, value in labels.items():
        require(isinstance(value, str) and value, "Missing observation runtimes")
        require(value == "".join(code for code in codes if code in value), "Invalid runtime list")
        if channel == "web":
            require(not seen.intersection(value), "Overlapping Web runtimes")
            seen.update(value)
        else:
            require(evidence.CORES["node"] not in value, "Invalid Python observation")
        result[label] = {codes[code] for code in value}
    if channel == "web":
        require(seen == codes.keys(), "Incomplete Web runtimes")
    return result


def projection(rows, records):
    """Check every live W and count even the independent features without a W."""
    live = sorted(key for key, item in rows.items() if "stage" in item)
    features = {key: set(item["activeW"]) for key, item in rows.items() if key.startswith("F")}
    require([item["id"] for item in records] == live, "Observation IDs differ from the live inventory")
    decoded = evidence.observed(live)
    for item in records:
        require(item.keys() == {"id", *evidence.GROUPS}, "Expected both observation groups")
        for group in evidence.GROUPS:
            entry = item[group]
            require("web" in entry and entry.keys() <= LABELS.keys(), "Unknown channel")
            for channel, labels in entry.items():
                decoded[item["id"]][group][channel] = decode(labels, channel)
    return evidence.describe(decoded, features)


def check_selection(summary):
    """An incomplete selection cannot become a full index by listing all W IDs."""
    replay, services = summary["replay"], summary["services"]
    require(replay["requireAll"] is True and services["required"] == list(SETS), "Partial Python selection")
    for group, web in summary["groups"].items():
        require(web["suiteSelections"] == evidence.expected_suites(group), "Partial suite selection")
        require(web["historyFiles"] == dict.fromkeys(evidence.ENGINES, 215), "Partial history selection")
        batch = replay["groups"][group]
        require(batch["present"] == batch["expected"] == 2556 and not batch["missing"], "Partial replay")
        coverage = services["groups"][group]["coverage"]
        for mode in SETS:
            n = len(catalog(group, mode))
            require(coverage[mode] == dict(expected=n, present=n, missing=0), "Partial service selection")


def load(directory, commit, rows):
    summary = json.loads((directory / "summary.json").read_bytes(), object_pairs_hook=evidence.unique_object)
    data = (directory / "observations.jsonl").read_bytes()
    require(summary["checkout"] == commit, "Wrong observation candidate")
    require(summary["indexSha256"] == sha256(data).hexdigest(), "Different observation index")
    require(summary["engines"] == evidence.CORES, "Unknown runtime legend")
    retired = {key: row["successors"] for key, row in rows.items() if "successors" in row}
    require(summary["retired"] == retired, "Observation successors differ")
    require(summary["groups"].keys() == set(evidence.GROUPS), "Different observation groups")
    for group, web in (("A", "origin"), ("B", "rust")):
        source = summary["groups"][group]["source"]
        require(inputs(commit, web).items() <= source.items(), "Different frontend or backend source")
    for channel in ("services", "replay"):
        evidence.check_sources(summary, channel)
    check_selection(summary)
    require(summary["exit"] == evidence.audit_exit(summary), "Inconsistent run exit")
    records = [json.loads(line, object_pairs_hook=evidence.unique_object) for line in data.splitlines()]
    counts = projection(rows, records)
    require(summary["distinct"] == counts, "Different observation counts")
    metadata = {key: summary[key] for key in ("checkout", "indexSha256", "engines", "exit")}
    return metadata, counts, {record["id"]: record for record in records}


def related(row, records):
    if "activeW" in row:
        keys = row["activeW"]
    elif "successors" in row:
        keys = row["successors"]
    else:
        keys = [row["id"]]
    return [records[key] for key in keys]
