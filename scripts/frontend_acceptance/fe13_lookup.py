"""Check the published FE13 A/B files and look up F/W IDs without the Rust repository.

Default mode verifies the front-end and Python sources using the front-end Git history.
For an export pass --archive with the published SHA-256 of SHA256SUMS to check the
file contents against the handoff without accessing Git.
Neither mode attests the private runs. A successful lookup can report an audit exit of 1.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from fe11_baseline import require
from fe13_evidence import unique_object
from fe13_inventory import inventory_commit
from fe13_lab import source_record
from fe13_mapping_results import attempt_references
import fe13_observations as observations
from fe13_replay import ERRORS
from matrix import BOOK, ROOT, index

MAPPING = ROOT / "docs/progress/frontend-fe13-features.jsonl"
MAPPING_SHA256 = "8f90dd2ebfc28a45062ed4328b54b0393c85aa9a656e4e137c9ac04338fae537"
FILES = ("observations.jsonl", "summary.json", "python-failures.jsonl", "web-records.jsonl")


def read_bundle(directory, pin):
    """Read each file once. Never take file names from the checksum list."""
    sums = (directory / "SHA256SUMS").read_bytes()
    if pin is not None:
        require(sha256(sums).hexdigest() == pin, "Different published checksum list")
    data = {name: (directory / name).read_bytes() for name in FILES}
    checks = [f"{sha256(raw).hexdigest()}  {name}" for name, raw in data.items()]
    require(
        sorted(sums.decode("ascii").splitlines()) == sorted(checks),
        "Expected matching checksums for the four public files",
    )
    return data


def frozen_rows():
    data = MAPPING.read_bytes()
    require(sha256(data).hexdigest() == MAPPING_SHA256, "Different FE13.4 mapping")
    return index(map(json.loads, data.splitlines()))


def archive_sources(commit, groups):
    """Check declared relationships. Tree IDs are reported values in an export."""
    main = inventory_commit(BOOK)
    backend_tree = groups["A"]["source"]["backendTree"]
    result = {}
    for group, web in (("A", "origin"), ("B", "rust")):
        tree = groups[group]["source"]["tree"]
        for oid in (tree, backend_tree):
            require(re.fullmatch("[a-f0-9]{40}", oid), "Invalid declared tree")
        result[group] = source_record(commit, web, main, tree, backend_tree)
    return result


def details(ids, rows, observed, references):
    """Keep retired IDs and independent features visible even when there is no direct observation."""
    positions = {key: line for line, key in enumerate(rows, 1)}
    observation_lines = {key: line for line, key in enumerate(observed, 1)}
    scope = BOOK / "mappings/independent.jsonl"
    standalone = index(map(json.loads, scope.read_bytes().splitlines()))
    require(standalone.keys() == {k for k, r in rows.items() if r.get("activeW") == []}, "Different scope")
    scope_lines = {key: line for line, key in enumerate(standalone, 1)}
    table = MAPPING.with_name("frontend-fe13-independent.tsv")
    lines = table.read_text().splitlines()[1:]
    independent = {text.split("\t", 1)[0]: line for line, text in enumerate(lines, 2)}
    require(len(lines) == len(independent), "Duplicate independent feature")
    expected = {key for key in standalone if "前端" in rows[key]["independent"]["owners"]}
    require(independent.keys() == expected, "Different independent frontend scope")
    for key in ids:
        row = rows[key]
        related = observations.related(row, observed)
        item = {
            **{k: row[k] for k in ("id", "name", "features", "activeW", "successors") if k in row},
            "mapping": f"{MAPPING.name}:{positions[key]}",
            "interactions": related,
            "observationLines": {r["id"]: observation_lines[r["id"]] for r in related},
            "attemptReferences": {r["id"]: references[r["id"]] for r in related if r["id"] in references},
        }
        if key in standalone:
            item["owners"] = row["independent"]["owners"]
            item["scope"] = f"docs/product-inventory/mappings/independent.jsonl:{scope_lines[key]}"
            if key in independent:
                item["independent"] = f"{table.name}:{independent[key]}"
        yield item


def lookup(directory, commit, ids, *, archive=None):
    require(re.fullmatch("[a-f0-9]{40}", commit), "Expected full candidate commit")
    rows = frozen_rows()
    require(all(key in rows for key in ids), "Unknown F or W ID")
    require(len(ids) == len(set(ids)), "Duplicate ID")
    files = read_bundle(directory, archive)
    raw = files["summary.json"]
    summary = json.loads(raw, object_pairs_hook=unique_object)
    if archive is None:
        sources = observations.git_sources(commit)
    else:
        sources = archive_sources(commit, summary["groups"])
    info, counts, observed = observations.validate(
        summary, files["observations.jsonl"], commit, rows, sources
    )
    headers, references = attempt_references(
        raw, observed, files["python-failures.jsonl"], files["web-records.jsonl"]
    )
    result = dict(
        verified=dict(publicFiles=True, gitSources=archive is None, rawRuns=False, rustLedger=False),
        checkout=info["checkout"],
        inventory=sources["A"]["backend"],
        indexSha256=info["indexSha256"],
        auditExit=info["exit"],
        engines=info["engines"],
    )
    if ids:
        result["entries"] = list(details(ids, rows, observed, references))
    else:
        result.update(distinct=counts, attempts={file: header["counts"] for file, header in headers.items()})
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--id", action="append", default=[], help="F, live W or retired W. Repeat as needed.")
    parser.add_argument(
        "--archive", metavar="SHA256", help="Published SHA-256 of SHA256SUMS for a Git-free export"
    )
    args = parser.parse_args(argv)
    try:
        result = lookup(args.evidence_dir, args.commit, args.id, archive=args.archive)
    except ERRORS as error:
        print(f"Invalid FE13 evidence: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
