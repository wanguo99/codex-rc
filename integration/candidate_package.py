"""Compare two clean, local main packages and audit the independent 010 candidate matrix."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tarfile

from batch import require
from candidate_controls import NUMBER, fixed
from candidate_series import CANDIDATES
import package_review as base
from scripts.build.common import digest
from upload_controls import ORIGINAL as FE13_LOG
from verify_matrix import checked, expect

HERE = base.BOOK / NUMBER
HASH = "782fef75825e654d67c7c2b707b2dcd489f28795e82383dd492a0ca3c21071eb"
MEMBERS = "codex-rc README.md codex-rc.toml.example codex-rc.service evidence.json SHA256SUMS".split()


def different(before, after):
    require(before.keys() == after.keys(), "Changed evidence schema")
    return sorted(k for k in before if before[k] != after[k])


def pair():
    old = base.original(base.committed(base.BOOK / "001/original-package.json"))
    path = HERE / "original-package.json"
    require(path == path.resolve() and digest(path) == HASH, "Review the clean original package")
    new = checked(path)
    require(
        different(old, new) == ["archiveSha256", "archiveSize", "packageTestsSha256", "receipts", "run"]
        and different(old["receipts"], new["receipts"]) == sorted(base.SUITES),
        "Unexpected build difference",
    )
    require(
        new["archiveSize"] == 50158935 and new["dirty"] is False and new["profile"] == base.PROFILES["A"],
        "Different package",
    )
    return old, new


def inspect(path, record):
    require(
        path.resolve() == path.absolute()
        and path.stat().st_size == record["archiveSize"]
        and digest(path) == record["archiveSha256"],
        "Wrong archive",
    )
    data = {}
    with tarfile.open(path, "r:gz") as stream:
        members = stream.getmembers()
        require([m.name for m in members] == MEMBERS, "Unexpected package content")
        for m in members:
            require(
                m.isfile() and m.mode == (0o755 if m.name == "codex-rc" else 0o644), "Changed member type"
            )
            blob = stream.extractfile(m).read()
            data[m.name] = dict(
                bytes=len(blob), sha256=sha256(blob).hexdigest(), mode=oct(m.mode), mtime=m.mtime
            )
            if m.name == "evidence.json":
                evidence = json.loads(blob)
            if m.name == "SHA256SUMS":
                expected = "".join(data[name]["sha256"] + "  " + name + "\n" for name in MEMBERS[:-1])
                require(blob == expected.encode(), "Invalid member checksums")
    require(data["codex-rc"]["sha256"] == record["binarySha256"], "Changed release binary")
    return dict(
        archive=record["archiveSha256"], bytes=record["archiveSize"], run=record["run"], members=data
    ), evidence


def comparison(previous, current):
    old, new = pair()
    first, a = inspect(previous, old)
    second, b = inspect(current, new)
    changes = {k: different(first["members"][k], second["members"][k]) for k in MEMBERS}
    require(
        all(cols == (["mtime", "sha256"] if k in MEMBERS[-2:] else ["mtime"]) for k, cols in changes.items()),
        "Unexpected payload difference",
    )
    require(
        different(a, b) == ["coldRunSeconds"]
        and (a["coldRunSeconds"], b["coldRunSeconds"]) == (5.883, 4.863),
        "New evidence difference",
    )
    return dict(
        first=first,
        second=second,
        memberChanges=changes,
        changedEvidence={"coldRunSeconds": [a["coldRunSeconds"], b["coldRunSeconds"]]},
    )


def npm_and_python(evidence, item, matrix):
    fields = "profile image baseImage binaryBytes binarySha256 frontendFiles frontendSha256".split()
    expect(evidence, matrix=matrix["batch"], group="B", sameBinary=True, **{k: item[k] for k in fields})
    suites = evidence["suites"]
    require(
        suites.keys() == base.SUITES
        and all(suites[k]["status"] == "verified" for k in ("framework", "contract", "integration")),
        "Other failed B gates",
    )
    frontend = expect(suites["frontend"], status="failed", exit=1)
    expect(frontend["tap"]["fe13"], tests=375, failedTests=[319], fail=1)
    require(
        frontend["reports"]["fe13.tap"] == FE13_LOG and suites["backend"] == dict(status="not-run"),
        "Lost B failure",
    )
    backend = expect(
        evidence["separateBackend"],
        commit=matrix["framework"]["commit"],
        profile=item["profile"],
        dirty=True,
        frontendSha256=item["frontendSha256"],
        status="verified",
    )
    expect(backend["python"], tests=1011, skipped=10)
    for suite, scanner in ((frontend, "npm"), (backend, "pip-audit")):
        audit = dict(scanner=scanner, attempts=1, status="verified")
        receipt = sha256((json.dumps(audit, indent=2, sort_keys=True) + "\n").encode()).hexdigest()
        require(suite["reports"]["audit.json"] == receipt, "Wrong original audit receipt")
    return dict(
        run=evidence["run"],
        frontend="failed",
        frontendExit=1,
        backend="not-run",
        separateRun=backend["run"],
        separateBackend=backend["status"],
        backendAuditRun=backend["run"],
        audit={"npm": "verified", "pip-audit": "verified"},
    )


def report():
    old, record = pair()
    tool = base.main_profile()
    # The frozen old reader checks its own archive byte count. pair() compares all source,
    # lock, inventory, upgrade, notice, service and release-binary fields to that exact build.
    base.package(old, base.files(base.MAIN))
    pins, matrix = fixed(NUMBER)
    versions = checked(HERE / "versions.json")
    require(
        digest(HERE / "versions.json") == matrix["versions"]
        and digest(HERE / "matrix.json") == CANDIDATES[NUMBER][1]
        and matrix["snapshot"] != record["snapshot"],
        "Wrong release or trial sources",
    )
    base.manifest(pins, matrix, versions, tool)
    groups = matrix["groups"]
    results = {}
    runs = [old["run"], record["run"]]
    for group, item in groups.items():
        path = HERE / f"engineering-{group}.json"
        require(path == path.resolve() and path.is_file(), "Missing original engineering evidence")
        raw = path.read_bytes()
        summary = (
            npm_and_python(json.loads(raw), item, matrix)
            if group == "B"
            else base.audit(NUMBER, group, raw, matrix)
        )
        runs.extend([item["run"], summary["run"]])
        if group == "B":
            runs.append(summary["separateRun"])
        results[group] = dict(
            run=item["run"],
            binarySha256=item["binarySha256"],
            frontendSha256=item["frontendSha256"],
            engineering=summary | dict(sha256=sha256(raw).hexdigest()),
        )
    require(len(runs) == len(set(runs)), "Reused package or test")
    batch = dict(
        batch=matrix["batch"],
        matrix=digest(HERE / "matrix.json"),
        versions=matrix["versions"],
        groups=results,
        matches=base.match(record, groups),
    )
    return dict(
        review="independent-package",
        newBuild=True,
        originalRecordSha256=HASH,
        previousRecordSha256=base.RECEIPT_SHA,
        devtool=tool,
        mainTree=base.oid(base.ROOT, base.MAIN + "^{tree}"),
        package=record,
        matrices={NUMBER: batch},
        releaseApproved=False,
        releaseEvidenceOutstanding=[
            "http_ece-upstream-module-match",
            "manual-component-and-NOTICE-review",
            "public-source-download",
            "linux-release-workflow-and-platforms",
            "tag-and-signed-release",
        ],
        trialEvidenceOutstanding=base.historical_review(NUMBER)["trialEvidenceOutstanding"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--archives", nargs=2, type=Path)
    p.add_argument("--emit", type=Path)
    a = p.parse_args()
    data = comparison(*a.archives) if a.archives else report()
    output = json.dumps(data, sort_keys=True, indent=2) + "\n"
    if a.emit:
        with a.emit.open("x") as out:
            out.write(output)
    else:
        name = "original-members.json" if a.archives else "original-review.json"
        require((HERE / name).read_text() == output, "Different original report")
        print("010 verified", name)
