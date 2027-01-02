"""Shared diagnostics for the FE13 Python audits. Never promote a failed or partial report."""

from collections import Counter, defaultdict
import re

from fe11_service_review import classify_failure

STAGE = re.compile(r"(?:W[0-9]{2}-[0-9]{3}|FE[0-9]+)[a-zA-Z0-9._-]*|start|login|browser|native|service")


def failure_context(raw):
    """Only export row numbers, fixed categories and diagnostics. No assertion links."""
    failed = []
    discarded = Counter()
    for number, report in enumerate(raw, 1):
        for column in ("checks", "serviceChecks"):
            if isinstance(report.get(column), list):
                discarded[column] += len(report[column])
        if not {"failed", "rejected", "boundary"}.intersection(report):
            continue
        item = classify_failure([report])
        if not STAGE.fullmatch(item.get("stage", "")):
            item.pop("stage", None)
        failed.append(dict(row=number, **item))
    context = dict(rawRows=len(raw), discarded=discarded)
    if failed:
        context["failedReports"] = failed
        # A gesture may fail before another gesture succeeds. The last row
        # alone can then hide the failure or appear to match another oracle.
        context.update({k: v for k, v in failed[-1].items() if k != "row"})
    return context


def checks_by_origin(links):
    """Count only actual source checks. Derived labels and order traces have no column."""
    counts = Counter(browserChecks=0, pythonChecks=0, serviceChecks=0)
    for link in links:
        if link.get("column") == "serviceChecks":
            counts["serviceChecks"] += 1
        elif link.get("column") == "checks":
            key = "pythonChecks" if link["source"].rsplit(":", 1)[0].endswith(".py") else "browserChecks"
            counts[key] += 1
    return counts


def latest_summary(attempts):
    """Summarize each selected job once. Top-level counts still include all valid attempts."""
    counts = Counter(observed=0, failed=0, browserChecks=0, pythonChecks=0, serviceChecks=0)
    failures = Counter()
    labels = defaultdict(set)
    for item, links in attempts:
        counts[item["status"]] += 1
        if item["status"] == "failed":
            failures[item["failure"]] += 1
            continue
        if "job" in item:
            counts.update(checks_by_origin(links))
        else:
            counts["browserChecks"] += len(item["checks"])
            counts["serviceChecks"] += len(item["serviceChecks"])
        for link in links:
            if key := link.get("w", link.get("id")):
                labels[link["kind"]].add(key)
    return dict(counts=counts, failureKinds=failures, distinctW={k: len(v) for k, v in labels.items()})
