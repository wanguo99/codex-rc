"""Compare the 001 original-package record to pinned Git trees and the 001/007 trials, offline."""

import argparse
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

from batch import ROOT, INT, git, read_pins, require
from observations import JOINT, ORIGINAL, inputs_for
from prepare_matrix import DEVTOOL_VERSION, LOCKS, PROFILES, SOURCES, oid, tracked
from scripts.build.common import digest, key
from verify_matrix import checked, expect

BOOK = ROOT / "docs/acceptance"
REVIEW = BOOK / "007/original-review.json"
MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
PRIOR = "91a7096a5f8d24a3277621ad53b84c1f2bfaa533"
EVIDENCE = "43bf05076b42063df40865fd1aaa6d0db490c90c"
RECEIPT_SHA = "715cee4a34a2fa33ee9f3cf8f58ca0e8b37540ac7194d5ae4a93ca599b533c49"
COPY = "packaging/notices/http_ece-1.2.1.LICENSE"
GAP = "python/http_ece==1.2.1"
SUITES = {"framework", "contract", "backend", "frontend", "integration"}
MEMBERS = [
    "README.md",
    "SHA256SUMS",
    "codex-rc",
    "codex-rc.service",
    "codex-rc.toml.example",
    "evidence.json",
]
TOOLS = ("scripts/build", "scripts/binary-release.py", "tests/build", "scripts/check-release-source.py")


def committed(path):
    """Only published inputs from the integration commit, never the product checkout."""
    data = git(ROOT, "show", f"{EVIDENCE}:{path.relative_to(ROOT)}")
    require(path.resolve() == path and path.read_bytes() == data, "Changed evidence: " + path.name)
    return data


def original(receipt, recheck=None):
    require(sha256(receipt).hexdigest() == RECEIPT_SHA, "Wrong original package record")
    if recheck is not None:
        require(receipt == recheck, "007 must recheck the identical run and archive byte for byte")
    return json.loads(receipt)


@cache
def files(ref):
    """Recompute snapshot.py's path, SHA-256 and executable map. No extraction or source execution."""
    result = {}
    command = ["git", "--no-replace-objects", "-C", ROOT, "cat-file", "--batch"]
    env = os.environ | {"GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env) as proc:
        for name, (blob, executable) in tracked(ROOT, ref):
            proc.stdin.write((blob + "\n").encode())
            proc.stdin.flush()
            obj, kind, size = proc.stdout.readline().split()
            require(obj.decode() == blob and kind == b"blob" and name not in result, "Invalid Git entry")
            data = proc.stdout.read(int(size))
            require(len(data) == int(size) and proc.stdout.read(1) == b"\n", "Truncated Git entry")
            result[name] = [sha256(data).hexdigest(), executable]
        proc.stdin.close()
        require(not proc.wait() and result, "Cannot read committed sources")
    return result


def selected(name, pins):
    branch, path = SOURCES[name]
    commit = pins[branch]
    tree = oid(ROOT, f"{commit}:{path}")
    group = files(tree)
    entry = dict(commit=commit, path=path)
    return entry | dict(tree=tree, digest=key(group)), group


def main_profile():
    def source(path):
        return git(ROOT, "show", f"{MAIN}:{path}").decode()

    profile = PROFILES["A"]
    config = tomllib.loads(source(f"configs/build/{profile}.toml"))
    expect(config, include="build-baseline.toml", parameters=dict(backend="origin", frontend="origin"))
    for name in ("backend", "frontend"):
        selector = config["env"]["RC_" + name.upper()]
        require(selector["select"] == name and selector["choices"]["origin"] == name, "Changed A selection")
    tasks = tomllib.loads(source("configs/build/build-baseline.toml"))["tasks"]
    require(
        tasks["package"]["dependencies"] == ["check-package", "test"]
        and sorted(tasks["test"]["dependencies"]) == sorted("test-" + name for name in SUITES),
        "Changed package requirements",
    )
    workflow = source(".github/workflows/linux-release.yml")
    command = "./devtool build package -b " + profile
    require(
        command in workflow
        and command in source("docs/release-checklist.md")
        and PRIOR in workflow
        and '[[ "$(./devtool --version)" == ' + DEVTOOL_VERSION + " ]]" in workflow,
        "Changed release entry",
    )
    instructions = git(ROOT, "show", EVIDENCE + ":integration/README.md").decode().splitlines()
    require(
        "previous=" + PRIOR in instructions
        and "  ./devtool config set -b " + profile in instructions
        and '  OUT=.local/exports/candidate-01 PORTABLE_BASELINE="$previous" RC_ONLINE_AUDIT=1 '
        "./devtool build package --jobs 3"
        in instructions,
        "Changed independent build instructions",
    )
    inputs = files(MAIN)
    require(
        not {p.split("/")[0] for p in inputs} & {"versions.json", "rust-frontend", "rust-backend", "rust"}
        and inputs["devtool"][1]
        and source("devtool.sha256").split() == [inputs["devtool"][0], "devtool"],
        "Unexpected original tree or Devtool",
    )
    for entry in TOOLS:
        require(oid(ROOT, EVIDENCE + ":" + entry) == oid(ROOT, MAIN + ":" + entry), "Different build tools")
    git(ROOT, "merge-base", "--is-ancestor", PRIOR, MAIN)
    return dict(version=DEVTOOL_VERSION, sha256=inputs["devtool"][0])


def package(record, inputs):
    expected = {}
    for name in ("frontend", "backend"):
        part = {p[len(name) + 1 :]: item for p, item in inputs.items() if p.startswith(name + "/")}
        require(part, "Missing original subtree")
        expected[name] = dict(path=name, commit=MAIN, digest=key(part))
    expect(
        record,
        mode="package",
        dirty=False,
        commit=MAIN,
        previousCommit=PRIOR,
        profile=PROFILES["A"],
        sources=expected,
        snapshot=key(inputs),
        archiveMembers=MEMBERS,
        archiveSize=50158923,
        tests=1011,
        skipped=10,
        retained=46,
        files=221,
        verifiedPublicFiles=351,
        components=dict(code=125, fonts=19, shared=46, pythonModules=1183, native=94),
    )
    expect(record["localSource"], files=len(inputs))
    expect(
        record["notices"],
        components=122,
        requiresManualReview=True,
        missingTexts=[GAP],
        repositoryCopies={GAP: inputs[COPY][0]},
    )
    require(
        record["receipts"].keys() == SUITES
        and len({record[k] for k in ("binarySha256", "serviceSha256", "previousBinarySha256")}) == 3
        and record["stagedFrontendSha256"] != record["frontendSha256"],
        "Incomplete tests or mixed build and release stages",
    )


def manifest(pins, matrix, versions, tool):
    require(pins["main"] == MAIN, "A new main needs a fresh package")
    branches = {k: dict(commit=c, rootTree=oid(ROOT, c + "^{tree}")) for k, c in pins.items()}
    expect(matrix, branches=branches, framework=branches[INT])
    expect(
        versions,
        batch=matrix["batch"],
        branches=branches,
        framework=branches[INT],
        profiles=PROFILES,
        devtool=tool,
        contracts={k: files(MAIN)["docs/" + k][0] for k in ("api-v2.json", "events-v2.json")},
    )
    require(matrix["sources"].keys() == versions["sources"].keys() == SOURCES.keys(), "Source count")
    trees = {}
    for name, (branch, path) in SOURCES.items():
        source, trees[name] = selected(name, pins)
        require(source == matrix["sources"][name], "Different source tree or snapshot: " + name)
        expected = dict(branch=branch, path=path, tree=source["tree"], **branches[branch])
        require(expected == versions["sources"][name], "Different branch mapping: " + name)
    locks = {}
    for path in LOCKS:
        name, _, rest = path.partition("/")
        locks[path] = trees[name][rest][0] if rest else files(MAIN)[name][0]
    expect(versions, locks=locks)


def match(record, groups):
    require(groups.keys() == PROFILES.keys(), "Require one complete matrix")
    for group, item in groups.items():
        expect(item, profile=PROFILES[group])
        if group in "AB":
            expect(item, image=record["image"])
    binaries = {g: item["binarySha256"] for g, item in groups.items()}
    web = {g: item["frontendSha256"] for g, item in groups.items()}
    for g in "AC":
        expect(groups[g], frontendFiles=record["files"], frontendSha256=record["frontendSha256"])
    expect(groups["D"], frontendFiles=groups["B"]["frontendFiles"], frontendSha256=web["B"])
    require(
        len(set(binaries.values())) == 4
        and binaries["A"] == record["serviceSha256"]
        and record["binarySha256"] not in binaries.values()
        and web["B"] != web["A"]
        and record["stagedFrontendSha256"] not in web.values(),
        "Wrong original or staged digest match",
    )
    return {
        field: [g for g in "ABCD" if values[g] == record[field]]
        for field, values in (
            ("serviceSha256", binaries),
            ("frontendSha256", web),
            ("binarySha256", binaries),
            ("stagedFrontendSha256", web),
        )
    }


def historical_review(number):
    """Retain the published trial findings byte-for-byte, separate from new engineering runs."""
    path, expected = {
        "007": (REVIEW, "4f1c82c363694a52f5d7db7e633a92755c5f4b8bf2bd2a3d076705f8b88ab941"),
        "010": (
            BOOK / "010/original-review.json",
            "33542b65a6dd9184aae6b7fde7beca7aa99c055cdb0d4ac1777ad7c8b687bb5c",
        ),
    }[number]
    require(path == path.resolve() and path.is_file(), "Missing original review")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "Changed original review")
    return json.loads(raw)


def audit(number, group, raw, matrix):
    """A separate engineering run shares artifacts. Its audit cannot replace package evidence."""
    evidence = json.loads(raw)
    item = matrix["groups"][group]
    fields = (
        "profile",
        "image",
        "baseImage",
        "binaryBytes",
        "binarySha256",
        "frontendFiles",
        "frontendSha256",
    )
    expect(evidence, matrix=matrix["batch"], group=group, sameBinary=True, **{k: item[k] for k in fields})
    suites = evidence["suites"]
    front, back = suites["frontend"], suites["backend"]
    extra = number == "001" and group in "BC"
    summary = dict(frontend=front["status"], backend=back["status"], run=evidence["run"])
    if extra:
        expected = ("failed", "not-run") if group == "B" else ("verified", "failed")
        require((front["status"], back["status"]) == expected, "Lost first failure")
        first = "frontend" if group == "B" else "backend"
        expect(suites[first], exit=1)
        summary[first + "Exit"] = 1
        back = evidence["separateBackend"]
        expect(
            back,
            commit=matrix["framework"]["commit"],
            profile=item["profile"],
            frontendSha256=item["frontendSha256"],
            dirty=True,
        )
        summary.update(separateBackend=back["status"], separateRun=back["run"])
    if group in "CD":
        review = historical_review("010" if number == "010" else "007")
        published = review["matrices"][number]["groups"][group]["engineering"]
        expect(back, status="incomplete", exit=2)
        expect(published, sha256=sha256(raw).hexdigest(), **summary)
        return published
    summary["backendAuditRun"] = summary.get("separateRun", summary["run"])
    for suite, scanner in ((front, "npm"), (back, "pip-audit")):
        success = dict(scanner=scanner, attempts=1, status="verified")
        checksum = sha256((json.dumps(success, indent=2, sort_keys=True) + "\n").encode()).hexdigest()
        require(suite["reports"]["audit.json"] == checksum, "Unexpected live audit receipt")
    expect(back, status="verified")
    expect(back["python"], tests=1011, skipped=10)
    if not extra:
        require(
            suites.keys() == SUITES and all(x["status"] == "verified" for x in suites.values()),
            "Missing Python engineering tests",
        )
    return summary | dict(audit={"npm": "verified", "pip-audit": "verified"})


def report(recheck=None):
    record = original(committed(BOOK / "001/original-package.json"), recheck)
    tool = main_profile()
    package(record, files(MAIN))
    batches, runs = {}, [record["run"]]
    for number, batch in (("001", ORIGINAL), ("007", JOINT)):
        folder = BOOK / number
        pinfile = ROOT / f"integration/batches/{number}.json"
        committed(pinfile)
        pins = read_pins(pinfile)
        matrix, _ = inputs_for(folder, pins)
        expect(matrix, batch=batch)
        require(matrix["snapshot"] != record["snapshot"], "Cannot use trial workspace as clean package")
        versions = checked(folder / "versions.json")
        require(digest(folder / "versions.json") == matrix["versions"], "Wrong version manifest")
        manifest(pins, matrix, versions, tool)
        groups = matrix["groups"]
        results = {}
        for group, item in groups.items():
            raw = committed(folder / f"engineering-{group}.json")
            summary = audit(number, group, raw, matrix)
            runs.extend([item["run"], summary["run"]])
            if "separateRun" in summary:
                runs.append(summary["separateRun"])
            results[group] = dict(
                run=item["run"],
                binarySha256=item["binarySha256"],
                frontendSha256=item["frontendSha256"],
                engineering=summary | dict(sha256=sha256(raw).hexdigest()),
            )
        batches[number] = dict(
            batch=batch,
            matrix=digest(folder / "matrix.json"),
            versions=matrix["versions"],
            groups=results,
            matches=match(record, groups),
        )
    require(len(runs) == len(set(runs)), "Package and test runs must remain independent")
    return dict(
        evidenceCommit=EVIDENCE,
        originalRecordSha256=RECEIPT_SHA,
        review="same-package",
        newBuild=False,
        mainTree=oid(ROOT, MAIN + "^{tree}"),
        devtool=tool,
        package=record,
        matrices=batches,
        releaseApproved=False,
        releaseEvidenceOutstanding=[
            "http_ece-upstream-module-match",
            "manual-component-and-NOTICE-review",
            "public-source-download",
            "linux-release-workflow-and-platforms",
            "tag-and-signed-release",
        ],
        trialEvidenceOutstanding=historical_review("007")["trialEvidenceOutstanding"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, help="Also require the 007 recheck of the original package")
    parser.add_argument("--emit", action="store_true", help="Emit JSON after private receipt check")
    args = parser.parse_args()
    require(not args.emit or args.receipt, "Supply the 007 recheck receipt to export")
    if args.receipt:
        require(
            args.receipt.absolute() == args.receipt.resolve()
            and args.receipt.is_file()
            and not args.receipt.resolve().is_relative_to(ROOT),
            "Use a separate verification receipt",
        )
    result = report(args.receipt.read_bytes() if args.receipt else None)
    output = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.emit:
        sys.stdout.write(output)
    else:
        require(REVIEW.read_bytes() == output.encode(), "Review differs")
        scope = "with 007 receipt" if args.receipt else "public records only"
        print("001/007 original-package verified", scope)


if __name__ == "__main__":
    main()
