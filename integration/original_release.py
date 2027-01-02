"""Read original-only offline package evidence. Never invoke a release or install a package."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
from types import SimpleNamespace

from batch import ROOT, read_pins
from prepare_matrix import PROFILES, git, inputs
from verify_matrix import checked, expect, server_evidence
from scripts.build.artifacts import verify_web
from scripts.build.common import digest, key, require
from scripts.build.release import MEMBERS, RELEASE, ancestor, package_tests, verify_archive, verified_tests
from scripts.build.snapshot import DEVTOOL_VERSION, revision, sources

SUITES = ("framework", "contract", "frontend", "backend", "integration")
LOCKS = (
    "frontend/package-lock.json",
    "frontend/package.json",
    "requirements.lock",
    "requirements-dev.txt",
    "requirements-test.txt",
    "requirements-package-probe.txt",
)


def original_inputs(data, commit, selected, files):
    require(re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}", data["run"]), "Wrong build id")
    require(
        selected.keys() == {"backend", "frontend"}
        and all(item["commit"] == commit and item["path"] == name for name, item in selected.items()),
        "Original sources required",
    )
    stamp = dict(run=data["run"], profile=PROFILES["A"], commit=commit, dirty=False, snapshot=key(files))
    expect(
        data,
        **stamp,
        backendDirectory="backend",
        sources=selected,
        contracts={k: files["docs/" + k][0] for k in ("api-v2.json", "events-v2.json")},
        locks={k: files[k][0] for k in LOCKS},
        devtool=dict(sha256=files["devtool"][0], version=DEVTOOL_VERSION),
    )
    return stamp


def portable(data, previous, commit, current_index):
    expect(data, format=1, previousCommit=previous, commit=commit, currentIndexSha256=current_index)
    require(
        re.fullmatch("[a-f0-9]{64}", data["previousIndexSha256"])
        and current_index != data["previousIndexSha256"],
        "Missing retained page",
    )
    require(
        isinstance(data["retained"], list) and data["retained"] and data["assetHistory"], "No prior version"
    )
    return len(data["retained"])


def contents(stamp, inventory, files):
    """Match each JS, CSS and font entry. Previous assets may not mask a current one."""
    kept = {"web/assets/" + row["name"]: row["sha256"] for row in stamp["retained"]}
    shared = {"web/assets/" + row["name"]: row["sha256"] for row in stamp["shared"]}
    actual = {"web/" + path: sha for path, sha in files.items() if path.endswith((".js", ".css", ".woff2"))}
    require(
        len(kept) == len(stamp["retained"])
        and len(shared) == len(stamp["shared"])
        and not (kept.keys() & actual.keys())
        and shared.items() <= actual.items(),
        "Retention conflict",
    )
    require(
        len(stamp["assetHistory"]) == 1
        and sorted(stamp["assetHistory"][0])
        == sorted(x.removeprefix("web/assets/") for x in (shared | kept)),
        "Incomplete history",
    )
    all_items = actual | kept
    for field, exts in (("webCode", (".js", ".css")), ("fonts", (".woff2",))):
        expected = {k: v for k, v in all_items.items() if k.endswith(exts)}
        require(expected and inventory[field] == expected, "Different bundled Web assets")
    require("codex_rc.__main__" in inventory["pythonModules"], "Missing Python implementation")
    return dict(
        code=len(inventory["webCode"]),
        fonts=len(inventory["fonts"]),
        shared=len(shared),
        pythonModules=len(inventory["pythonModules"]),
        native=len(inventory["native"]),
    )


def inspect_source(root, commit, previous):
    require(
        root == root.resolve() and root != ROOT and revision(root) == commit, "Use a clean private checkout"
    )
    require(
        not git(root, "--no-optional-locks", "status", "--porcelain", "--untracked-files=all"),
        "Dirty checkout",
    )
    require(not (root / "versions.json").exists(), "No integration substitutions")
    for entry in (
        "scripts/build",
        "scripts/binary-release.py",
        "tests/build",
        "scripts/check-release-source.py",
    ):
        require(
            git(ROOT, "rev-parse", "HEAD:" + entry) == git(root, "rev-parse", commit + ":" + entry),
            "Review changed build tools",
        )
    profile = PROFILES["A"]
    work = root / "output" / profile
    build, target = work / "build", work / "target"
    data = checked(build / "check/inputs.json")
    files = inputs(root)
    selected = sources(root, root, commit, ("backend", "frontend"), files)
    stamp = original_inputs(data, commit, selected, files)
    reports = root / ".local/acceptance" / stamp["run"] / profile
    require(data == checked(reports / "inputs.json"), "Inputs not archived")
    require(
        (root / "devtool.sha256").read_text().split() == [data["devtool"]["sha256"], "devtool"],
        "Different devtool",
    )

    def current(p):
        return expect(checked(p), **stamp)

    task = SimpleNamespace(
        src=root, reports=reports, target=target, current=current, record=lambda **v: {**stamp, **v}
    )
    ancestor(task, previous, commit)
    control = build / "check/candidate.json"
    expect(current(control), mode="package", baseline=previous)

    def receipt(name, **values):
        return expect(current(reports / (name + ".json")), task=name, status="verified", **values)

    receipt("check-package", controlSha256=digest(control))
    image = current(build / "builder/image.json")["image"]
    require(re.fullmatch("sha256:[0-9a-f]{64}", image), "Missing image")
    expect(current(build / "builder-backend/image.json"), image=image)
    for name in ("builder", "builder-backend"):
        receipt(name, image=image)
    web, server = target / "frontend", target / "backend"
    assets = verify_web(web)
    binary = digest(server / "codex-rc")
    common = dict(image=image, frontendSha256=assets["sha256"])
    for name, fields in (
        ("frontend", dict(frontend=selected["frontend"], frontendFiles=len(assets["files"]))),
        ("backend", dict(**selected, binarySha256=binary, binaryBytes=(server / "codex-rc").stat().st_size)),
    ):
        record = expect(current(target / name / "build-evidence.json"), **common, **fields)
        receipt(name, **{k: v for k, v in record.items() if k not in stamp})
    server_evidence(server, data, "backend", "frontend", assets, binary)
    expect(
        current(target / "reports/integration/integration.json"), **common, **selected, binarySha256=binary
    )
    return task, stamp, selected, common, binary, assets


def report(a):
    commit = read_pins(a.pins)["main"]
    task, stamp, selected, common, binary, assets = inspect_source(a.checkout, commit, a.previous)
    verified_tests(task, common["frontendSha256"], common["image"])
    result = a.export
    require(
        result == result.resolve() and result.is_dir() and not result.is_relative_to(ROOT),
        "Use a separate local export",
    )
    for file in result.rglob("*"):
        require(not file.is_symlink() and (file.is_dir() or file.is_file()), "Unexpected exported entry")
    newfile = result / "release-bin/codex-rc-linux-amd64"
    info = checked(result / "release-bin/evidence.json")
    newsha = digest(newfile)
    expect(
        info,
        commit=commit,
        packageSha256=newsha,
        entry="service",
        help=True,
        maintenanceExitStatus=True,
        trackedSourceModified=False,
        packageBytes=newfile.stat().st_size,
    )
    resource = expect(info["resources"], previousCommit=a.previous)
    previous = digest(result / "baseline-bin/codex-rc")
    require(previous != newsha, "Expected independent release binaries")
    idx = (task.target / "frontend/dist/index.html").read_bytes()
    tag = f'<meta name="codex-rc-build" content="{commit}">'.encode()
    require(idx.count(b"</head>") == 1 and tag not in idx, "Unexpected build stamp")
    index_sha = hashlib.sha256(idx.replace(b"</head>", tag + b"\n</head>")).hexdigest()
    stampfile = result / "frontend/dist/portable-release.json"
    staged = checked(stampfile)
    retained = portable(staged, a.previous, commit, index_sha)
    expect(resource, **staged)
    meta = dict(commit=commit, packageSha256=newsha, previousCommit=a.previous, requiresManualReview=True)
    bundles = contents(staged, expect(checked(result / "component-inventory.json"), **meta), assets["files"])
    review = expect(checked(result / "notice-review.json"), **meta)
    missing = review["missingTexts"]
    require(
        missing == sorted(k for k, v in review["components"].items() if not v)
        and all(re.fullmatch("[a-z]+/[a-zA-Z0-9._@/+=-]+", s) for s in missing),
        "Review component notices",
    )
    archive = verify_archive(result)
    tests = package_tests(task, result / "python-tests.json")
    profile = dict(
        **common,
        sources=selected,
        previousCommit=a.previous,
        previousBinarySha256=previous,
        archiveSha256=archive,
        packageTestsSha256=tests,
        binarySha256=newsha,
        mode="package",
        stagedFrontendSha256=resource["frontendSha256"],
        verifiedPublicFiles=info["verifiedWebFiles"] - 1,
    )
    require(profile["verifiedPublicFiles"] >= len(assets["files"]), "Missing original web files")
    expect(task.current(result / "candidate.json"), **profile)
    expect(task.current(task.reports / "package.json"), task="package", status="verified", **profile)
    test = checked(result / "python-tests.json")
    require(a.source == a.source.resolve() and a.source.is_file(), "Supply local source archive")
    verify_source = runpy.run_path(str(ROOT / "scripts/check-release-source.py"))["verify"]
    sources_in_archive = verify_source(a.source, commit, a.checkout)
    copies = {
        k: digest(a.checkout / "packaging/notices/http_ece-1.2.1.LICENSE")
        for k in missing
        if k == "python/http_ece==1.2.1"
    }
    return dict(
        **stamp,
        **profile,
        receipts={k: digest(task.reports / ("test-" + k + ".json")) for k in SUITES},
        tests=test["tests"],
        skipped=test["skipped"],
        serviceSha256=binary,
        files=len(assets["files"]),
        portable=digest(stampfile),
        retained=retained,
        components=bundles,
        localSource=dict(files=sources_in_archive, sha256=digest(a.source)),
        notices=dict(
            components=len(review["components"]),
            missingTexts=missing,
            repositoryCopies=copies,
            requiresManualReview=True,
            sha256=digest(result / "notice-review.json"),
        ),
        archiveMembers=sorted(MEMBERS),
        archiveSize=(result / "dist" / RELEASE["ARCHIVE"]).stat().st_size,
        inventory=digest(result / "component-inventory.json"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("pins", "checkout", "export"):
        parser.add_argument(k, type=Path)
    parser.add_argument("previous")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    evidence = report(args)
    with args.output.open("x") as out:
        print(json.dumps(evidence, sort_keys=True, indent=2), file=out)
    print(evidence["profile"], evidence["commit"], evidence["archiveSha256"])
