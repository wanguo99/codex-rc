"""Verify the 010 data handoff receipts. Only fixed schemas may leave private storage."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re

from batch import BE, ROOT, require
import batch_integrity as integrity
import candidate_migration as candidate
import candidate_migration_lab as lab
import migration_review as review
from migration_review import encoded, same
import preference_retention as settings
from scripts.build.common import digest
from verify_matrix import checked

PUBLIC = ROOT / "docs/acceptance/010"
OUTPUT = {
    "settings": "preference-retention.json",
    "integrity": "batch-integrity.json",
    "personal": "personal.json",
    "offline": "migration-offline.json",
    "triggers": "restore-triggers.json",
    "extra": "migration/extra.json",
    "inheritance": "migration/inheritance.json",
    "authority": "migration/authority.json",
}


def sources():
    stamp = candidate.authorized("010")
    matrix = checked(PUBLIC / "matrix.json")
    same(stamp["matrix"], digest(PUBLIC / "matrix.json"))
    same(
        digest(candidate.TOOLS / "migration_review.py"),
        "2c329003628e68bfcef34b282905c3620582fe4600ee95a9f174a815b5e7bd95",
    )
    return stamp, matrix


def publish(path, data):
    """First writes are exclusive. Subsequent invocations can only verify identical evidence."""
    require(path.resolve() == path and path.is_relative_to(PUBLIC), "Bad evidence path")
    blob = encoded(data, indent=2)
    if path.exists():
        require(path.read_bytes() == blob, "Never replace an earlier observation")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(blob)


def independent(stamp, matrix, task, source):
    """Check every H054 and preference step using the same native parsers as the earlier campaign."""
    require(task in ("settings", "integrity"), "Invalid system receipt")
    names = ["batch_integrity", "batch_integrity_probe", "models_probe", "rollback_probe"]
    if task == "settings":
        names.extend(["preference_retention", "preference_retention_probe"])
    header = dict(
        batch=matrix["batch"],
        number=stamp["number"],
        pins=stamp["pins"],
        matrix=stamp["matrix"],
        tools={n + ".py": digest(candidate.TOOLS / (n + ".py")) for n in names},
    )
    if task == "integrity":
        header.update(skippedFixture=integrity.FIXTURE)
    payload = source.copy()
    groups = payload.pop("groups")
    same(payload, header)
    same(sorted(groups), list("ABCD"))
    programs = review.proof(matrix, "ABCD", web=True)
    result = {}
    for g, entry in groups.items():
        data = entry.copy()
        require(re.fullmatch("[0-9a-f]{64}", data.pop("log")), "Unexpected observation digest")
        if task == "integrity":
            cases = data.pop("cases")
            same(data, dict(programs[g], exit=0, checkedBackup=True, matchesExpectedReads=True))
            for case, entry in zip(integrity.CASES, cases, strict=True):
                row = entry.copy()
                require(
                    row.pop("matchesExpectedRead") is True and integrity.validate(g, case, row),
                    "H054 observations require review",
                )
            result[g] = {c["case"]: c["h054"] for c in cases}
        else:
            steps = data.pop("steps")
            same(data, dict(programs[g], exit=0, passed=True))
            for stage, entry in zip(settings.STAGES, steps, strict=True):
                row = entry.copy()
                require(
                    row.pop("matches") is True and settings.check(g, stage, row),
                    "Preference observation failed",
                )
            result[g] = [s["revisions"][0] for s in steps]
    return result


def authority(matrix, base, report):
    same(
        report,
        dict(
            base,
            programs=review.proof(matrix, "ACD"),
            driver=digest(candidate.TOOLS / "reconcile_state.py"),
            results={
                g: dict(exit=0, passed=True, observations=review.reconcile_state.expected()) for g in "CD"
            },
        ),
    )
    return {g: row["observations"]["reconcile"]["apply"]["changes"] for g, row in report["results"].items()}


def inspect(stamp, matrix, task, report):
    pins = stamp["pins"]
    base = dict(batch=matrix["batch"], source=pins["main"], rust=pins[BE])
    if task in ("settings", "integrity"):
        return independent(stamp, matrix, task, report)
    if task == "personal":
        return review.personal(matrix, base, report)
    if task in ("offline", "extra"):
        return review.offline(matrix, base, report, supplement=task == "extra")
    if task == "inheritance":
        return review.inheritance(matrix, report)
    if task == "triggers":
        return review.restoration(matrix, pins, report)
    require(task == "authority", "Unknown migration task")
    return authority(matrix, base, report)


def first_or_repeat(stamp, path, task, parent=None, focus=None):
    """Compare the original attempt, exit, input digest, and ledger before taking any counts."""
    require(
        path.resolve() == path and not path.is_relative_to(ROOT) and not path.stat().st_mode & 0o077,
        "Use the private directory of one completed attempt",
    )
    receipt = path / "attempt.json"
    data = checked(receipt)
    same(data, lab.record(stamp, path, task, data["exit"], parent, focus))
    require(data["complete"] is True, "Incomplete attempt needs separate diagnosis")
    return data, dict(
        completedUtc=datetime.fromtimestamp(receipt.stat().st_mtime, timezone.utc).isoformat(),
        attempt=digest(receipt),
        report=data["outcome"]["report"],
        exit=data["exit"],
    )


def collect(stamp, matrix, private, task, *, name=None, parent=None):
    path = private / (name or task)
    data, trace = first_or_repeat(stamp, path, task, parent)
    filename = "results.json" if task in ("settings", "integrity") else "report.json"
    report = checked(path / "attempt" / filename)
    result = inspect(stamp, matrix, task, report)
    same(sha256(encoded(report, indent=2)).hexdigest(), trace["report"])
    require(data["exit"] == int(task == "triggers"), "Different stage outcome")
    return report, trace, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("private", type=Path)
    parser.add_argument("tasks", choices=OUTPUT, nargs="+")
    args = parser.parse_args()
    stamp, matrix = sources()
    for task in args.tasks:
        report, trace, _ = collect(stamp, matrix, args.private.absolute(), task)
        publish(PUBLIC / OUTPUT[task], report)
        print(task, "verified", trace["exit"])
