"""Authenticate a stamped Rust predecessor before inheriting its Web assets.

The offline builder supplies the trusted evidence digest separately, runs the
measured binary and rebuilds its clean Web source. This reader never executes
the binary or changes either tree. The caller audits compressed streams and
third-party component attribution before accepting any inherited assets.
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat

import rust_linux_candidate as linux
from rust_build_source import validate
from rust_linux_candidate import require, sha
from rust_previous_index import verify_packaged_predecessor
from rust_retained_history import INDEX, MANIFEST, verify_previous_index


@dataclass(frozen=True, slots=True)
class PreviousExport:
    files: dict[str, bytes]
    inventory: dict
    review: dict
    manifest: dict


def _document(raw):
    def invalid(_):
        raise linux.Rejected("Invalid JSON number in predecessor evidence")

    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=linux.unique, parse_constant=invalid)
    require(isinstance(obj, dict), "Expected predecessor metadata object")
    return obj


def _snapshot(work):
    """Reject aliases, links and changes while measuring the two independent trees."""
    prior = linux.directory(work / "previous")
    paths = [prior / name for name in (*linux.INPUTS, *linux.REPORTS)]
    paths.append(work / "observed.json")
    directory_ids = set()
    stamps = {}
    folders = [linux.directory(work / "exported"), linux.directory(prior / "frontend/dist")]
    while folders:
        folder = folders.pop()
        info = folder.lstat()
        key = info.st_dev, info.st_ino
        require(stat.S_ISDIR(info.st_mode) and key not in directory_ids, "Aliased predecessor directory")
        directory_ids.add(key)
        stamps[folder] = (*key, info.st_ctime_ns)
        with os.scandir(folder) as entries:
            for entry in entries:
                target = folders if entry.is_dir(follow_symlinks=False) else paths
                target.append(Path(entry.path))
    for path in paths:
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Expected independent predecessor files")
        stamps[path] = (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size)
    return stamps


def _materials(work, commit, evidence_sha256):
    prior = work / "previous"
    raw = linux.read(prior / "build-evidence.json", 65536)
    require(sha(raw) == evidence_sha256, "Untrusted previous build evidence")
    evidence = _document(raw)
    require(
        evidence["sourceCommit"] == commit and evidence.get("trackedSourceModified", False) is False,
        "Wrong predecessor source",
    )
    binary = prior / "codex-rc"
    size = binary.stat().st_size
    require(size > 0 and linux.digest(binary) == evidence["binarySha256"], "Previous executable mismatch")

    def measured(name, field, limit=64 << 20):
        raw = linux.read(prior / name, limit)
        require(sha(raw) == evidence[field], f"Previous {name} digest mismatch")
        if name == "package-info.json":
            require(raw == linux.read(work / "observed.json", limit), "Previous executable report changed")
        return _document(raw)

    info = measured("package-info.json", "packageInfoSha256", 65536)
    validate(info, commit, evidence["profile"])
    inventory = measured("component-inventory.json", "componentInventorySha256")
    review = measured("notice-review.json", "noticeReviewSha256")
    for report in (inventory, review):
        require(
            report["commit"] == commit
            and report["packageSha256"] == evidence["binarySha256"]
            and report["requiresManualReview"] is True,
            "Previous report identity mismatch",
        )
    require(
        type(inventory["packageBytes"]) is int
        and inventory["packageBytes"] == size
        and review["missingTexts"] == [],
        "Incomplete previous reports",
    )
    return evidence, info, inventory, review


def _check_history_sources(evidence, inventory, review, manifest):
    """Use the same source identities and shared-set checks as the packager."""
    groups = linux.history_from_reports(evidence, inventory, review)
    rows = inventory["historySources"]
    require(
        groups == manifest["assetHistory"] and review.get("historySources", rows) == rows,
        "Previous history differs from the manifest or source reports",
    )
    expected = {"current": manifest["commit"], "previous": manifest["previousCommit"]}
    expected.update({row["tag"]: row["commit"] for row in rows})
    sources = inventory["frontend"]
    for tag, commit in expected.items():
        web = sources[tag]
        require(
            isinstance(web, dict)
            and web.get("commit", commit) == commit
            and linux.SHA256.fullmatch(web["indexSha256"])
            and linux.SHA256.fullmatch(web["lockSha256"]),
            "Invalid predecessor frontend identity",
        )


def _check_origin(evidence, info, inventory, review, manifest):
    """Bind the previous package's own predecessor without confusing Web and Rust inputs."""
    older = manifest["previousCommit"]
    index = manifest["previousIndexSha256"]
    prior = inventory["frontend"]["previous"]
    if "previousEvidenceSha256" in evidence:
        _check_history_sources(evidence, inventory, review, manifest)
        # The frontend report covers the clean rebuild. The manifest records
        # the index served by the actual, possibly already stamped executable.
        measured = inventory["previousIndexSha256"]
    else:
        measured = prior["indexSha256"]
        # A two-source report can explain only the immediate predecessor:
        # either the same active set or exactly the shared and retained names.
        groups = manifest["assetHistory"]
        direct = sorted(path.removeprefix("assets/") for path in inventory["previousAssets"])
        rows = [{"tag": "previous", "commit": older}] if groups else []
        require(
            inventory.get("previousIndexSha256", measured) == measured
            and inventory["frontend"].keys() == {"current", "previous"}
            and (not groups or groups == [direct])
            and inventory.get("historySources", rows) == rows
            and inventory.get("assetHistory", groups) == groups,
            "Unexpected unbound predecessor history",
        )
    require(
        inventory["previousCommit"] == review["previousCommit"] == info.get("previousCommit", older) == older
        and measured == info.get("previousIndexSha256", index) == index,
        "Previous manifest disagrees with the audited predecessor",
    )
    if evidence["profile"] == "update":
        require(
            "webBaseline" not in evidence
            and evidence["previousCommit"] == older
            and linux.SHA256.fullmatch(evidence["previousBinarySha256"]),
            "Invalid previous update identity",
        )
    else:
        proof = evidence["webBaseline"]
        require(
            evidence["profile"] == "package"
            and "previousBinarySha256" not in evidence
            and "previousCommit" not in evidence
            and proof["currentCommit"] == manifest["commit"]
            and proof["previousWebCommit"] == older
            and proof["indexSha256"] == index
            and proof["lockSha256"] == prior["lockSha256"]
            and proof["webVersion"] == prior["version"]
            and all(
                linux.SHA256.fullmatch(proof[key])
                for key in ("lockSha256", "webSourceSha256", "archiveSha256", "frontendSha256")
            ),
            "Invalid previous Web baseline",
        )


def _check_export(files, clean, commit, info, inventory):
    require(MANIFEST in files and MANIFEST not in clean, "Expected a stamped export and clean rebuild")
    hashes = {name: sha(data) for name, data in files.items()}
    linux.check_package(info, commit, hashes)
    current = inventory["frontend"]["current"]
    encoded = [path for path in files if path.lower().endswith((".gz", ".br"))]
    require(
        type(info["apiVersion"]) is int
        and type(info["frontendFiles"]) is int
        and inventory["embedded"] == hashes
        and current["version"] == info["webVersion"]
        and current["indexSha256"] == hashes[INDEX],
        "Previous embedded tree or index mismatch",
    )
    require(
        all(path.endswith((".gz", ".br")) for path in encoded)
        and (
            "encoded" not in current
            or (type(current["encoded"]) is int and current["encoded"] == len(encoded))
        ),
        "Previous compressed file inventory mismatch",
    )
    for key, suffix in (("webCode", (".css", ".js")), ("fonts", ".woff2"), ("notices", "-license.txt")):
        require(
            inventory[key] == {path: value for path, value in hashes.items() if path.endswith(suffix)},
            "Previous public file list mismatch",
        )

    # This validates the unique stamp, all record bytes, shared membership,
    # compressed-file owners and the bounded history, including backend-only updates.
    baseline = sha(clean[INDEX])
    verify_previous_index(files, commit, baseline)
    manifest = _document(files[MANIFEST])
    # Older reports pin the complete tree including the manifest. Only a
    # missing index field may be supplied from that authenticated manifest.
    stamped = info.copy()
    stamped.setdefault("currentIndexSha256", manifest["currentIndexSha256"])
    verify_packaged_predecessor(
        files[INDEX], stamped, {"previousCommit": commit, "previousIndexSha256": baseline}
    )
    origins = {"assets/" + row["name"]: group for group in ("retained", "shared") for row in manifest[group]}
    require(origins and inventory["previousAssets"] == origins, "Previous asset attribution mismatch")
    original = files.copy()
    del original[MANIFEST]
    original[INDEX] = linux.clean_index(original[INDEX], commit)
    for name, group in origins.items():
        if group == "retained":
            del original[name]
            for suffix in (".gz", ".br"):
                original.pop(name + suffix, None)
    require(original == clean, "Previous source rebuild differs from the exported workbench")
    return manifest


def load_previous(work: Path, previous_commit: str, evidence_sha256: str) -> PreviousExport:
    """Return the authenticated full export, including its original stamped index."""
    require(
        isinstance(previous_commit, str)
        and linux.COMMIT.fullmatch(previous_commit)
        and isinstance(evidence_sha256, str)
        and linux.SHA256.fullmatch(evidence_sha256),
        "Expected a full previous commit and independent evidence SHA-256",
    )
    try:
        work = linux.directory(work)
        before = _snapshot(work)
        evidence, info, inventory, review = _materials(work, previous_commit, evidence_sha256)
        files = linux.workbench(work / "exported")
        clean = linux.workbench(work / "previous/frontend/dist")
        manifest = _check_export(files, clean, previous_commit, info, inventory)
        _check_origin(evidence, info, inventory, review, manifest)
        require(_snapshot(work) == before, "Previous inputs changed during verification")
        return PreviousExport(files, inventory, review, manifest)
    except linux.Rejected:
        raise
    except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        raise linux.Rejected("Missing or invalid predecessor export") from exc
