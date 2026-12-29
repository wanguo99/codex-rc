"""Read-only evidence check for one fresh A/B/C/D test-integration batch."""

import argparse
import json
from pathlib import Path
import re
from types import SimpleNamespace

from prepare_matrix import PROFILES, SOURCES, describe, inputs, layout, mapping, read_pins

from scripts.build.artifacts import verify_web, web_key
from scripts.build.common import digest, key, main, read, require
from scripts.build.frontend import cache_files
from scripts.build.snapshot import sources


def expect(record, **fields):
    for field, value in fields.items():
        require(
            field in record and type(record[field]) is type(value) and record[field] == value,
            f"Matrix evidence mismatch: {field}",
        )
    return record


def checked(path):
    require(path == path.resolve(), f"Linked evidence: {path.name}")
    return read(path)


def server_evidence(folder, data, backend, frontend, assets, binary):
    if backend == "backend":
        expect(
            checked(folder / "evidence.json"),
            commit=data["commit"],
            entry="service",
            help=True,
            maintenanceExitStatus=True,
            packageSha256=binary,
            verifiedWebFiles=len(assets["files"]),
        )
        return
    service = data["sources"][backend]["commit"]
    web = data["sources"][frontend]["commit"]
    expect(
        checked(folder / "package-info.json"),
        commit=service,
        rustCommit=service,
        webCommit=web,
        buildProfile="build",
        os="linux",
        arch="x86_64",
        apiVersion=2,
        frontendSha256=assets["sha256"],
        frontendFiles=len(assets["files"]),
    )
    for name in ("component-inventory.json", "notice-review.json"):
        report = expect(checked(folder / name), commit=service, webCommit=web, packageSha256=binary)
        if name == "component-inventory.json":
            expect(report, embedded=assets["files"], requiresManualReview=True)


def verify_cache(complete, web, frontend, cache):
    bundle = complete / "bundle"
    files = cache_files(bundle, frontend == "rust-frontend")
    require(checked(complete / "proof.json") == dict(key=cache, files=files), "Invalid cache metadata")
    for name, sha in files.items():
        require((web / name).resolve() == web / name and digest(web / name) == sha, "Web report changed")


def verify_profile(root, version, selected, freeze, group):
    profile = PROFILES[group]
    frontend = "frontend" if group in "AC" else "rust-frontend"
    backend = "backend" if group in "AB" else "rust-backend"
    path = root / "output" / profile
    build = path / "build"
    target = path / "target"
    web = target / "frontend"
    server = target / "backend"
    data = checked(build / "check/inputs.json")
    run = data["run"]
    require(re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}", run), "Unexpected build ID")
    stamp = dict(
        commit=version["framework"]["commit"],
        run=run,
        profile=profile,
        dirty=True,
        snapshot=freeze["snapshot"],
    )
    locks = {
        k: v for k, v in version["locks"].items() if "/" not in k or k.split("/")[0] in (frontend, backend)
    }
    expect(
        data,
        **stamp,
        locks=locks,
        contracts=version["contracts"],
        devtool=version["devtool"],
        sources={name: selected[name] for name in (frontend, backend)},
    )
    archive = root / ".local/acceptance" / run / profile
    require(checked(archive / "inputs.json") == data, "Active snapshot differs from the archived run")

    def verified(name, file, **fields):
        record = expect(checked(file), **stamp, **fields)
        archived = expect(
            checked(archive / (name + ".json")), **stamp, status="verified", task=name, **fields
        )
        expect(archived, **{k: v for k, v in record.items() if k != "suite"})
        return record

    base = expect(checked(build / "builder/image.json"), **stamp)["image"]
    service = expect(checked(build / "builder-backend/image.json"), **stamp)["image"]
    require(all(re.fullmatch("sha256:[a-f0-9]{64}", s) for s in (base, service)), "Missing Docker image ID")
    if backend == "backend":
        require(base == service, "Unexpected Python builder")
    task = SimpleNamespace(src=root, frontend=frontend, data=data)
    cache = web_key(task, base)
    complete = root / ".local/build-cache/web" / cache / "complete"
    bundle = complete / "bundle"
    actual = verify_web(web)
    require(verify_web(bundle) == actual, "Published frontend differs from the Web cache")
    verify_cache(complete, web, frontend, cache)
    expect(
        checked(web / "dependency-report.json"),
        lockSha256=locks[frontend + "/package-lock.json"],
        version=checked(root / frontend / "package.json")["version"],
        packages=len(checked(root / frontend / "package-lock.json")["packages"]) - 1,
    )
    sizes = checked(web / "budget-report.json")["checks"]
    total = sum((web / "dist" / name).stat().st_size for name in actual["files"])
    expect(sizes["cleanDist"], actual=total)
    for size in sizes.values():
        require(0 <= size["actual"] <= size["max"], "Invalid Web budget")
    digest_web = actual["sha256"]
    fe = verified(
        "frontend",
        web / "build-evidence.json",
        image=base,
        frontend=selected[frontend],
        cacheKey=cache,
        frontendSha256=digest_web,
        frontendFiles=len(actual["files"]),
    )
    executable = server / "codex-rc"
    require(
        executable == executable.resolve() and executable.is_file() and executable.stat().st_mode & 0o100,
        "Expected a regular executable",
    )
    binary = digest(executable)
    be = verified(
        "backend",
        server / "build-evidence.json",
        image=service,
        frontend=selected[frontend],
        backend=selected[backend],
        frontendSha256=digest_web,
        binarySha256=binary,
        binaryBytes=executable.stat().st_size,
    )
    server_evidence(server, data, backend, frontend, actual, binary)
    report = target / "reports/integration"
    probe = verified("test-integration", report / "report.json", image=base, frontendSha256=digest_web)
    expect(probe, suite="integration", status="verified")
    require(
        checked(report / "integration.json") == be == checked(archive / "test-integration/integration.json"),
        "Wrong binary in integration evidence",
    )
    return dict(
        run=run,
        profile=profile,
        image=service,
        baseImage=base,
        cacheKey=cache,
        cacheHit=fe["cacheHit"],
        frontendSha256=digest_web,
        frontendFiles=len(actual["files"]),
        binarySha256=binary,
        binaryBytes=be["binaryBytes"],
        seconds={
            name: checked(archive / (name + ".json"))["seconds"]
            for name in ("frontend", "backend", "test-integration")
        },
    )


def compare(results):
    require(set(results) == set(PROFILES), "Missing a matrix profile")
    require(len({r["run"] for r in results.values()}) == 4, "Reused run ID")
    require(len({r["binarySha256"] for r in results.values()}) == 4, "Reused service")
    require(
        len({r["baseImage"] for r in results.values()}) == 1
        and results["C"]["image"] == results["D"]["image"],
        "Mixed builder versions",
    )
    for left, right in (("A", "C"), ("B", "D")):
        a, b = results[left], results[right]
        expect(
            b, cacheKey=a["cacheKey"], frontendSha256=a["frontendSha256"], frontendFiles=a["frontendFiles"]
        )
        require(
            (a["cacheHit"] is False and b["cacheHit"] is True)
            or (a["cacheHit"] is True and b["cacheHit"] is False),
            "Expected one Web compile and one cache hit",
        )
    require(
        results["A"]["frontendSha256"] != results["B"]["frontendSha256"]
        and results["A"]["cacheKey"] != results["B"]["cacheKey"],
        "Swapped or identical frontend builds",
    )


def verify(root, pins=None):
    root = root.resolve(strict=True)
    version = checked(root / "versions.json")
    original = version["freeze"] == "initial"
    requested, _ = mapping(original, pins)
    require(
        {name: info["commit"] for name, info in version["branches"].items()} == requested,
        "Wrong branch commits. Check the independent --pins for this matrix batch.",
    )
    expected = describe(root, original, pins)
    expect(version, **expected)
    files = inputs(root)
    layout(root, version, files)
    freeze = expect(
        checked(root / ".local/matrix/freeze.json"),
        batch=version["batch"],
        versions=digest(root / "versions.json"),
        snapshot=key(files),
    )
    selected = sources(root, root, version["framework"]["commit"], SOURCES, files)
    results = {group: verify_profile(root, version, selected, freeze, group) for group in PROFILES}
    compare(results)
    require(
        {item.name for item in (root / ".local/acceptance").iterdir()}
        == {r["run"] for r in results.values()},
        "Batch contains other build attempts",
    )
    return dict(
        **freeze,
        framework=version["framework"],
        branches=version["branches"],
        sources=selected,
        groups=results,
    )


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--pins", type=Path, help="Independent pins file used for this batch")
    args = parser.parse_args()
    print(
        json.dumps(verify(args.checkout, read_pins(args.pins)), ensure_ascii=False, indent=2, sort_keys=True)
    )


if __name__ == "__main__":
    main(cli)
