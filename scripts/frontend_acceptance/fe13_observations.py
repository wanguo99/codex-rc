"""Join a published observation index to a single candidate.

Recompute the projection and its denominators without importing raw traces into
Git. Only fe13_evidence.collect can re-audit the underlying private runs.
"""

from collections import Counter
from hashlib import sha256
import json
import re

from fe11_baseline import require
import fe13_evidence as evidence
from fe13_lab import inputs
from fe13_services_audit import SETS, catalog
from pair_evidence import ASSETS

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


# Flags describe an existing observation on the same engine. They cannot supply
# a W by themselves, even if another engine has a real label for that W.
CONTEXT = {
    "services": {label for label in LABELS["services"] if label.startswith("case/")},
    "replay": {"negative-text", "controlled-text", "trigger-text"},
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
    else:
        primary = set().union(*(v for k, v in result.items() if k not in CONTEXT[channel] | {"retried"}))
        flags = set().union(*(result.get(k, set()) for k in CONTEXT[channel]))
        require((flags | result.get("retried", set())) <= primary, "Observation flag without check")
        require(result.get("qualified", set()) <= flags, "Qualified observation without context")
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
        require(
            web["historyFiles"] == dict.fromkeys(evidence.ENGINES, 215)
            and all(type(n) is int for n in web["historyFiles"].values()),
            "Partial history selection",
        )
        batch = replay["groups"][group]
        require(
            all(type(batch.get(k)) is int for k in ("expected", "present", "missing", "retryJobs"))
            and batch["present"] == batch["expected"] == 2556
            and batch["missing"] == 0,
            "Partial replay",
        )
        coverage = services["groups"][group]["coverage"]
        require(coverage.keys() == set(SETS), "Partial service selection")
        for mode in SETS:
            n = len(catalog(group, mode))
            require(
                coverage[mode] == dict(expected=n, present=n, missing=0)
                and all(type(value) is int for value in coverage[mode].values()),
                "Partial service selection",
            )


def check_runtime(summary):
    versions = summary.get("runtimeVersions")
    require(
        isinstance(versions, dict) and versions.keys() == {"webNode", "pythonBrowsers"},
        "Missing runtime versions",
    )
    node = versions.get("webNode")
    require(
        isinstance(node, str) and re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+", node), "Invalid Node version"
    )
    services = summary["services"].get("versions")
    replay = summary["replay"].get("versions")
    require(
        isinstance(services, dict)
        and all(
            isinstance(v, str) and re.fullmatch(r"[0-9]+(?:[.][0-9]+){0,4}", v) for v in services.values()
        )
        and services.keys() == set(evidence.ENGINES)
        and services == replay == versions["pythonBrowsers"],
        "Different runtime versions",
    )


def check_web(group, web, records):
    states = web.get("runStates")
    # One unfiltered workspace and at least one history batch per engine.
    minimum = 2 * len(evidence.ENGINES) + sum(map(len, web["suiteSelections"].values()))
    require(
        isinstance(states, dict)
        and states.keys() <= {"complete", "skipped", "failed"}
        and all(type(n) is int and n > 0 for n in states.values())
        and sum(states.values()) >= minimum,
        "Invalid browser run counts",
    )
    source = web["source"]
    public, compressed = source["publicFiles"], source["compressedFiles"]
    require(
        type(public) is int
        and public > 0
        and isinstance(compressed, dict)
        and compressed.keys() == {"br", "gzip"}
        and all(type(n) is int and 0 <= n <= public for n in compressed.values()),
        "Invalid asset counts",
    )
    for digest in (web.get("manifestDigest"), source["manifestSha256"], source["compressedSha256"]):
        require(isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest), "Invalid evidence digest")
    counts = {engine: dict.fromkeys(evidence.LEVELS, 0) for engine in evidence.CORES}
    for item in records:
        for level, engines in item[group]["web"].items():
            if level == "ineligibleOnly":
                require(states.keys() - {"complete"}, "No incomplete run for ineligible hit")
            if level in ("直接", "间接"):
                require("complete" in states, "No complete run for eligible hit")
            # The raw browser report groups ineligible hits under indirect.
            level = "间接" if level == "ineligibleOnly" else level
            for engine, code in evidence.CORES.items():
                if code in engines:
                    counts[engine][level] += 1
    require(web.get("browser") == counts, "Different browser observation counts")


def check_python(channel, audit, records):
    failures = 0
    paired = {g: Counter() for g in evidence.GROUPS}
    pairs = audit.get("pairs")
    require(isinstance(pairs, dict) and pairs, "Missing Python pair counts")
    allowed = (
        {"observed", "failed"}
        if channel == "replay"
        else {
            "assertions",
            "negative-checks",
            "gap",
            "counterexample",
            "shutdown-control",
            "failed",
            "absent",
        }
    )
    for key, count in pairs.items():
        statuses = key.split("/")
        require(
            len(statuses) == 2
            and set(statuses) <= allowed
            and statuses[0] != "absent"
            and type(count) is int
            and count > 0,
            "Invalid Python pair count",
        )
        for group, status in zip(evidence.GROUPS, statuses, strict=True):
            if status != "absent":
                paired[group]["failed" if status == "failed" else "observed"] += count
    for group, batch in audit["groups"].items():
        total = (
            batch["present"] if channel == "replay" else sum(c["present"] for c in batch["coverage"].values())
        )
        counts = batch.get("counts", {})
        latest = batch.get("latest", {})
        last = latest.get("counts", {})
        kinds = latest.get("failureKinds")
        require(
            all(
                isinstance(c, dict) and all(type(n) is int and n >= 0 for n in c.values())
                for c in (counts, last, kinds)
            )
            and not any(counts.get(k, 0) for k in ("invalidRuns", "quarantinedFailures", "missingRequired"))
            and not batch.get("invalid"),
            "Invalid Python audit counts",
        )
        failed = counts.get("failed", 0)
        observed = counts.get("observed", 0)
        extra = observed + failed - total
        repeated = counts.get("repeatedJobs", 0)
        recovered = counts.get("rerunAfterFailure", 0)
        require(
            last.get("failed") == counts.get("failedLatest")
            and {"observed", "failed"} <= last.keys()
            and sum(kinds.values()) == last["failed"]
            and all(paired[group][key] == last[key] for key in ("observed", "failed"))
            and last["failed"] + last["observed"] == total
            and last["observed"] <= observed
            and repeated <= min(extra, total)
            and bool(extra) == bool(repeated)
            and recovered <= min(repeated, failed - last["failed"], last["observed"])
            and (channel != "replay" or batch.get("retryJobs") == last["failed"]),
            "Inconsistent Python attempt counts",
        )
        # Each nonempty run selects one mode, with at most one attempt per job.
        modes = 1 if channel == "replay" else sum(c["present"] > 0 for c in batch["coverage"].values())
        runs = batch.get("runs")
        require(
            type(runs) is int and modes <= runs <= observed + failed and extra <= repeated * (runs - modes),
            "Invalid Python run count",
        )
        failures += failed
        labels = Counter()
        for item in records:
            flags = item[group].get(channel, {})
            require("retried" not in flags or recovered, "Unsubstantiated retry")
            # The source counts qualified assertions in the assertion bucket.
            labels.update(
                {
                    "assertion" if k == "qualified" else k
                    for k in flags
                    if k not in CONTEXT[channel] | {"retried"}
                }
            )
        require(latest.get("distinctW") == dict(labels), "Different latest Python observation counts")
    # Retried successes retain any earlier failure in the cumulative exit.
    require(
        type(audit["exit"]) is int and audit["exit"] == int(bool(failures)), "Inconsistent Python run exit"
    )


def public_python_fields(channel, audit, size):
    """Keep free text and unrecognized diagnostic keys out of public summaries."""
    top = {
        "checkout",
        "backend",
        "backendTree",
        "matrix",
        "matrixSha256",
        "exit",
        "groups",
        "pairs",
        "review",
        "versions",
    }
    fields = {"counts", "distinctW", "latest", "runs"}
    last = {"observed", "failed", "browserChecks", "serviceChecks", "pythonChecks"}
    counters = {
        "observed",
        "failed",
        "browserChecks",
        "serviceChecks",
        "repeatedJobs",
        "failedLatest",
        "rerunAfterFailure",
    }
    failures = {"assertion", "exception", "fixture", "timeout", "invalid-report", "no-report"}
    labels = LABELS[channel] - CONTEXT[channel] - {"retried", "qualified"}
    if channel == "replay":
        notice = evidence.history.NOTICE
        top.update(("archives", "requireAll"))
        fields.update(("expected", "missing", "present", "retryJobs", "source"))
        counters.update(labels | CONTEXT[channel] | {"pythonChecks"})
        failures.update(("runner", "earlier-oracle", "different-oracle"))
    else:
        notice = evidence.services.REVIEW
        top.add("required")
        fields.update(("coverage", "frontend", "tree", *ASSETS))
        counters.update(
            ("assertions", "counterexample", "negative-checks", "gap", "shutdown-control", "missingRequired")
        )
    require(audit.keys() == top and audit["review"] == notice, "Unexpected Python summary fields")
    for batch in audit["groups"].values():
        latest = batch["latest"]
        require(
            batch.keys() == fields
            and batch["counts"].keys() <= counters
            and latest.keys() == {"counts", "distinctW", "failureKinds"}
            and latest["counts"].keys() == last
            and latest["failureKinds"].keys() <= failures
            and all(latest["failureKinds"].values()),
            "Unexpected Python batch fields",
        )
        for counts in (batch["distinctW"], latest["distinctW"]):
            require(
                counts.keys() <= labels and all(type(n) is int and 0 < n <= size for n in counts.values()),
                "Unexpected Python label fields",
            )

        require(
            all(n <= batch["distinctW"].get(label, 0) for label, n in latest["distinctW"].items()),
            "Missing cumulative Python labels",
        )


def git_sources(commit):
    return {"A": inputs(commit, "origin"), "B": inputs(commit, "rust")}


def load(directory, commit, rows):
    """Strictly bind the public records to the requested Git candidate."""
    summary = json.loads((directory / "summary.json").read_bytes(), object_pairs_hook=evidence.unique_object)
    data = (directory / "observations.jsonl").read_bytes()
    return validate(summary, data, commit, rows, git_sources(commit))


def validate(summary, data, commit, rows, sources):
    """Recompute the public projection against the supplied source descriptors."""
    require(summary["checkout"] == commit, "Wrong observation candidate")
    require(summary["indexSha256"] == sha256(data).hexdigest(), "Different observation index")
    require(summary["engines"] == evidence.CORES, "Unknown runtime legend")
    retired = {key: row["successors"] for key, row in rows.items() if "successors" in row}
    require(summary["retired"] == retired, "Observation successors differ")
    require(summary["groups"].keys() == set(evidence.GROUPS), "Different observation groups")
    for group in evidence.GROUPS:
        source = summary["groups"][group]["source"]
        expected = sources[group]
        require(
            source.keys() == expected.keys() | set(ASSETS) and expected.items() <= source.items(),
            "Different frontend or backend source",
        )
    for channel in ("services", "replay"):
        evidence.check_sources(summary, channel)
    check_selection(summary)
    check_runtime(summary)
    records = [json.loads(line, object_pairs_hook=evidence.unique_object) for line in data.splitlines()]
    counts = projection(rows, records)
    require(summary["distinct"] == counts, "Different observation counts")
    for group, web in summary["groups"].items():
        check_web(group, web, records)
    for channel in ("services", "replay"):
        check_python(channel, summary[channel], records)
        public_python_fields(channel, summary[channel], len(records))
    require(
        type(summary["exit"]) is int and summary["exit"] == evidence.audit_exit(summary),
        "Inconsistent run exit",
    )
    common = {
        "checkout",
        "engines",
        "retired",
        "groups",
        "services",
        "replay",
        "runtimeVersions",
        "distinct",
        "exit",
        "indexSha256",
    }
    per_web = {"source", "historyFiles", "suiteSelections", "browser", "runStates", "manifestDigest"}
    require(
        summary.keys() == common and all(value.keys() == per_web for value in summary["groups"].values()),
        "Unexpected public summary fields",
    )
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
