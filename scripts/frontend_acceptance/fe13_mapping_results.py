"""Validate distinct FE13 runs and preserve earlier failures when joining by F/W.

Each UTF-8 JSONL record names id, group (A/B/C/D or origin-mock/rust-mock),
commit, kind (direct/indirect/trigger), status, input, actual, remaining,
environment (list), evidence (list of repository path:lines) and fixes
(list of full commits, possibly empty). Real service pairs also name the
backend commit. Gaps name owner and priority. A run may include extra fields
such as command, manifest, issue, engine or viewport. A separate checkout
can supply an older product's test harness. Pin later probes with testCommit
and later documents with reportCommit. No pass is inferred.
"""

from collections import Counter, defaultdict
from functools import cache
import json
from pathlib import Path
import re
import subprocess

from fe11_baseline import require
from fe13_mapping_sources import excerpt
from matrix import ROOT
from review_ledger import STATUSES

PAIRS = {"A", "B", "C", "D"}
MOCKS = {"origin-mock", "rust-mock"}
FIELDS = {
    "id",
    "group",
    "commit",
    "kind",
    "status",
    "input",
    "actual",
    "remaining",
    "environment",
    "evidence",
    "fixes",
}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


@cache
def check_commit(revision):
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Use a full Git commit ID")
    result = subprocess.run(["git", "cat-file", "-t", revision], capture_output=True)
    require(result.returncode == 0 and result.stdout == b"commit\n", f"Unknown commit {revision}")


def check_report(root, ref, ledger):
    match = re.fullmatch(
        r"((?:rust-frontend|frontend|tests|scripts|backend|docs)/[^:]+):([1-9]\d*)(?:-([1-9]\d*))?", ref
    )
    require(match, f"Expected a repository path and lines {ref}")
    name, start, end = match.groups()
    path = root / name
    require(
        ".." not in Path(name).parts
        and path.resolve().is_relative_to(root.resolve())
        and path.is_file()
        and path.resolve() != ledger.resolve()
        and path.name not in {"frontend-fe13-features.jsonl", "frontend.jsonl"},
        f"Missing, external or circular evidence {ref}",
    )
    require(int(start) <= int(end or start) <= len(path.read_bytes().splitlines()), f"Bad report range {ref}")


def validate(row, available, ledger, root=ROOT):
    require(isinstance(row, dict) and FIELDS <= row.keys(), "Incomplete observation")
    require(
        all(nonempty(row[k]) for k in FIELDS - {"evidence", "environment", "fixes"}),
        "Empty observation field",
    )
    key, group = row["id"], row["group"]
    require(key in available and "successors" not in available[key], f"Unknown or replaced ID {key}")
    require(group in PAIRS | MOCKS, f"Unknown combination {group}")
    require(
        row["status"] in STATUSES and row["kind"] in {"direct", "indirect", "trigger"}, f"Bad verdict {key}"
    )
    require(row["status"] != "已验证通过" or row["kind"] == "direct", f"No direct assertion for {key}")
    if row["status"] == "存在功能差距":
        require(
            nonempty(row.get("owner")) and row.get("priority") in {"P0", "P1", "P2", "P3"},
            f"Missing gap responsibility {key}",
        )
    for name in ("environment", "evidence", "fixes"):
        values = row[name]
        require(
            isinstance(values, list)
            and (values or name == "fixes")
            and all(map(nonempty, values))
            and len(values) == len(set(values)),
            f"Bad {name} {key}",
        )
    check_commit(row["commit"])
    if group in PAIRS:
        require(nonempty(row.get("backend")), f"Missing backend commit {key}")
        check_commit(row["backend"])
    else:
        require("backend" not in row, f"Mock has backend commit {key}")
    for fix in row["fixes"]:
        check_commit(fix)
    for name in ("checkout", "testCommit", "reportCommit"):
        if name in row:
            require(nonempty(row[name]), f"Missing {name} {key}")
            check_commit(row[name])
    tests = row.get("testCommit", row.get("checkout", row["commit"]))
    reports = row.get("reportCommit", tests)
    for ref in row["evidence"]:
        check_report(root, ref, ledger)
        # A path on the current branch does not establish that the cited
        # version contained the test or the full range of lines.
        excerpt(reports if ref.startswith("docs/") else tests, ref)


def results_by_id(path, available, root=ROOT):
    data = defaultdict(list)
    seen = set()
    for n, line in enumerate(path.read_bytes().splitlines(), 1):
        try:
            row = json.loads(line)
            validate(row, available, path, root)
            signature = json.dumps(row, sort_keys=True)
            require(signature not in seen, "Repeated observation")
            seen.add(signature)
            data[row["id"]].append(row)
        except ValueError as exc:
            raise ValueError(f"{path.name}:{n} {exc}") from exc
    require(data, f"Empty results {path.name}")
    return data


def result_summary(results):
    """Count recorded runs within each combination. Never collapse versions or assign an overall W verdict."""
    counts = defaultdict(lambda: defaultdict(Counter))
    for records in results.values():
        for record in records:
            pair = record["commit"] + "/" + record.get("backend", "mock")
            counts[record["group"]][pair][record["kind"] + "/" + record["status"]] += 1
    return dict(
        distinctF=sum(k.startswith("F") for k in results),
        distinctW=sum(k.startswith("W") for k in results),
        runs=counts,
    )


def attempt_index(directory, summary, observed):
    """Link diagnostics to active W without assigning them a verdict or changing the observation index."""
    require((directory / "summary.json").read_bytes() == summary, "Observation summary changed")
    return attempt_references(
        summary,
        observed,
        (directory / "python-failures.jsonl").read_bytes(),
        (directory / "web-records.jsonl").read_bytes(),
    )


def attempt_references(summary, observed, python_data, web_data):
    """Resolve line numbers in the exact bytes checked by the caller."""
    import fe13_failures
    import fe13_web_records

    python_name, web_name = "python-failures.jsonl", "web-records.jsonl"
    python_header, jobs = fe13_failures.load(python_data, summary, observed)
    web_header, runs = fe13_web_records.load(web_data, summary, observed)
    refs = defaultdict(list)
    # Line 1 of each file is its header. Keep the originally expected W
    # separate from failed, discarded and recovered observations.
    for line, job in enumerate(jobs, 2):
        source = dict(file=python_name, line=line, group=job["group"], channel=job["channel"])
        for wid in job["referenceW"]:
            refs[wid].append(dict(source, field="referenceW"))
        for number, item in enumerate(job["attempts"], 1):
            for field in ("stageW", "discardedW", "observedW"):
                for wid in item.get(field, ()):
                    refs[wid].append(dict(source, field=field, attempt=number))
    for line, run in enumerate(runs, 2):
        for scope, ids in run["ineligibleHits"].items():
            for wid in ids:
                refs[wid].append(
                    dict(file=web_name, line=line, group=run["group"], field="ineligibleHits", runtime=scope)
                )
    return {python_name: python_header, web_name: web_header}, dict(refs)
