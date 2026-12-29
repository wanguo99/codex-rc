"""Prepare locally verified candidates. No credentials, publication or service management."""

import hashlib
import os
from pathlib import Path
import re
import runpy
import shutil
import sys
import tarfile
import tempfile

from . import dependencies, rust
from .artifacts import copy_assets, export, frontend, manifest, output_path, receipt
from .common import Task, digest, fresh, git, main, private, read, require, write
from .containers import image, run, workspace

DEFAULT_PREVIOUS = "7be4d14fe02e481562cd72bd9f836e92c7154103"
# Use the same reader as the managed updater, without invoking the signing CLI.
RELEASE = runpy.run_path(str(Path(__file__).resolve().parents[1] / "binary-release.py"))
MEMBERS = RELEASE["FILES"]


def ancestor(task, previous, current):
    require(
        isinstance(previous, str) and re.fullmatch("[a-f0-9]{40}", previous) and previous != current,
        "Expected a distinct predecessor commit",
    )
    git(task.src, "merge-base", "--is-ancestor", previous, current)
    return previous


def stage_executable(task, path, number):
    origin = Path(path)
    if not origin.is_absolute():
        origin = task.root / origin
    require(
        origin.is_file() and origin.resolve() == origin and os.access(origin, os.X_OK),
        "Provide a regular, trusted PREVIOUS_EXE or RECOVERY_EXE",
    )
    target = private(task.check / "prior" / str(number))
    binary = target / "codex-rc"
    shutil.copyfile(origin, binary)
    binary.chmod(0o500)
    checksum = digest(binary)
    require(digest(origin) == checksum, "Predecessor changed during staging")
    expected = os.environ.get("PREVIOUS_SHA256") if number == 0 else None
    if task.rust:
        for name in ("build-evidence.json", "package-info.json"):
            read(origin.with_name(name))
            shutil.copyfile(origin.with_name(name), target / name)
        evidence = read(target / "build-evidence.json")
        require(
            evidence["binarySha256"] == checksum
            and evidence["packageInfoSha256"] == digest(target / "package-info.json"),
            "Rust predecessor evidence mismatch",
        )
        info = read(target / "package-info.json")
        require(
            info["os"] == "linux"
            and info["arch"] == "x86_64"
            and info["apiVersion"] == 2
            and info["buildProfile"] in ("build", "package", "update")
            and info["buildProfile"] == evidence.get("buildProfile", evidence.get("profile"))
            and evidence.get("dirty", False) is False
            and evidence.get("trackedSourceModified", False) is False
            and info["commit"] == info["rustCommit"] == evidence["sourceCommit"]
            and info["webCommit"] == evidence.get("webCommit", evidence["sourceCommit"])
            and re.fullmatch("[0-9a-f]{40}", info["webCommit"])
            and (not evidence.get("frontendSha256") or evidence["frontendSha256"] == info["frontendSha256"]),
            "Unsupported Rust predecessor",
        )
    elif origin.with_name("evidence.json").exists():
        evidence = read(origin.with_name("evidence.json"))
        require(
            not evidence["trackedSourceModified"] and evidence["packageSha256"] == checksum,
            "Previous binary digest mismatch",
        )
    if expected:
        require(expected == checksum, "PREVIOUS_SHA256 mismatch")
    return checksum


def preflight(task, mode):
    require(not task.data["dirty"], "Candidates require a clean, committed checkout")
    output_path(task)
    inputs = {}
    if mode == "package" and not task.rust:
        inputs["baseline"] = ancestor(
            task, os.environ.get("PORTABLE_BASELINE", DEFAULT_PREVIOUS), task.commit
        )
    if mode == "update":
        previous = os.environ.get("PREVIOUS_EXE")
        require(previous, "Set PREVIOUS_EXE to the verified previous executable")
        recovery = os.environ.get("RECOVERY_EXE", "")
        binaries = [previous] + (recovery.split(os.pathsep) if recovery else [])
        require(
            len(binaries) <= 4 and all(binaries) and (not task.rust or len(binaries) == 1),
            "Invalid recovery source list",
        )
        if os.environ.get("RC_PREVIOUS_IMAGE"):
            compatible = os.environ["RC_PREVIOUS_IMAGE"]
            require(
                re.fullmatch("sha256:[0-9a-f]{64}", compatible), "Use a verified compatible builder image ID"
            )
            inputs["previousImage"] = compatible
        inputs["previous"] = [stage_executable(task, path, i) for i, path in enumerate(binaries)]
        require(len(set(inputs["previous"])) == len(binaries), "Duplicate predecessor")
    path = task.check / "candidate.json"
    write(path, task.record(mode=mode, **inputs))
    return digest(path)


def observe(task, control, work):
    """Previous programs run with no network and no access to the current checkout."""
    records = []
    current = task.data["sources"][task.backend]["commit"]
    for i, sha in enumerate(control["previous"]):
        binary = task.check / "prior" / str(i) / "codex-rc"
        require(digest(binary) == sha, "Changed previous executable")
        with workspace(task, source=False) as isolated:
            run(
                task,
                isolated,
                "/previous --package-info >/work/info.json"
                + ("" if task.rust else "\n/previous --export-public-assets /work/export"),
                mounts=[(binary, "/previous", False)],
                builder=control.get("previousImage"),
                label="predecessor",
            )
            info = read(isolated / "info.json")
            older = ancestor(task, info["commit"], current)
            if task.rust:
                require(
                    binary.with_name("package-info.json").read_bytes()
                    == (isolated / "info.json").read_bytes()
                    and older == info["rustCommit"]
                    and info["coreSessionsOnly"] is True,
                    "Previous Rust identity mismatch",
                )
            else:
                assets = isolated / "export"
                require(
                    manifest(assets)["sha256"] == info["frontendSha256"], "Invalid export from prior version"
                )
                assets.rename(work / ("previous" if i == 0 else f"recovery-{i}"))
            current = older
            records.append(info)
        if i == 0:
            shutil.copyfile(binary, work / "prior-service")
            (work / "prior-service").chmod(0o500)
            require(digest(work / "prior-service") == sha, "Previous executable changed")
    return records


def verify_archive(root):
    """Check the managed reader's limits and identity, then RC permissions and both manifests."""
    archive = root / "dist" / RELEASE["ARCHIVE"]
    require(0 < archive.stat().st_size <= RELEASE["LIMIT"], "Invalid Linux archive size")
    checksum = digest(archive)
    require(
        (root / "dist/SHA256SUMS").read_text().split() == [checksum, archive.name], "Invalid outer checksum"
    )
    with tempfile.TemporaryDirectory(prefix="rc-archive-") as tmp:
        RELEASE["unpack"](archive, Path(tmp) / "program")
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        require(
            len(members) == len(MEMBERS)
            and {m.name for m in members} == MEMBERS
            and all(
                m.isfile() and m.mode == (0o755 if m.name == "codex-rc" else 0o644) and m.uid == m.gid == 0
                for m in members
            ),
            "Invalid Linux archive members",
        )
        expected = {}
        for m in members:
            if m.name != "SHA256SUMS":
                with tar.extractfile(m) as f:
                    expected[m.name] = hashlib.file_digest(f, "sha256").hexdigest()
        with tar.extractfile("SHA256SUMS") as stream:
            pairs = [line.split() for line in stream.read().decode().splitlines()]
        require(
            len(pairs) == len(expected) and {k: v for v, k in pairs} == expected, "Invalid inner checksums"
        )
    for name, file in (("codex-rc", "codex-rc-linux-amd64"), ("evidence.json", "evidence.json")):
        require(expected[name] == digest(root / "release-bin" / file), "Candidate changed after assembly")
    return checksum


def package_tests(task, path):
    """A clean packaging environment must exercise the same backend suite as development."""
    reference = read(task.reports / "test-backend/python-tests.json")

    def coverage(report):
        rows = report["modules"]
        require(
            not report["failed"]
            and 0 < report["tests"] == report["discovered"] == sum(r["tests"] for r in rows)
            and report["skipped"] == sum(r["skipped"] for r in rows)
            and all(
                r["status"] is True
                and r["exitCode"] == 0
                and isinstance(r.get("skippedIdsSha256"), str)
                and re.fullmatch("[a-f0-9]{64}", r["skippedIdsSha256"])
                for r in rows
            ),
            "Incomplete Python tests",
        )
        return sorted(
            (r["module"], r["tests"], r["idsSha256"], r["skipped"], r["skippedIdsSha256"]) for r in rows
        )

    require(coverage(read(path)) == coverage(reference), "Package test coverage differs")
    return digest(path)


def python_release(task, work, control):
    web = task.frontend
    copy_assets(task, work / "src" / web)
    mode = control["mode"]
    dependencies.python(task, work, candidate=mode == "package")
    dependencies.npm(task, work, "/work/src/" + web)
    args = []
    provenance = {}
    env = {"WEB": web, "REVISION": task.commit, "MODE": mode}
    if mode == "package":
        env["PREVIOUS"] = control["baseline"]
        run(task, work, 'git worktree add --detach /work/previous "$PREVIOUS"', env=env, label="history")
        dependencies.npm(task, work, "/work/previous/frontend")
        dependencies.browsers(task, work, web)
        prior = "/work/previous/frontend/dist"
    else:
        reports = observe(task, control, work)
        env["PREVIOUS"] = reports[0]["commit"]
        prior = "/work/previous"
        provenance["recovery"] = []
        for i, info in enumerate(reports[1:], 1):
            args.extend([f"/work/recovery-{i}", info["commit"]])
            provenance["recovery"].append(
                dict(
                    commit=info["commit"],
                    binarySha256=control["previous"][i],
                    frontendSha256=info["frontendSha256"],
                )
            )
    env["PRIOR"] = prior
    command = """if [[ $MODE == package ]]; then
  VITE_CODEX_RC_BUILD="$PREVIOUS" npm --prefix /work/previous/frontend run build
fi
node "$WEB/scripts/prepare-portable-release.mjs" "$PRIOR" "$WEB/dist" "$PREVIOUS" "$REVISION" """
    run(task, work, command + " ".join(args), env=env, label="retain")
    # The final directory also contains prior lazy chunks and a private release stamp.
    staged = work / "staged-assets.json"
    assets = manifest(work / "src" / web / "dist")
    require("portable-release.json" in assets["files"], "Missing candidate release stamp")
    write(staged, assets)
    run(task, work, "bash scripts/build/python-release.sh", env=env, label="candidate")
    if mode == "package":
        provenance["packageTestsSha256"] = package_tests(task, work / "result/python-tests.json")
        previous = "/work/result/baseline-bin/codex-rc"
        provenance["previousBinarySha256"] = digest(work / "result/baseline-bin/codex-rc")
    else:
        previous = "/work/prior-service"
        provenance["previousBinarySha256"] = control["previous"][0]
    run(
        task,
        work,
        'python -B scripts/portable-bundle-smoke.py "$OLD" --replacement /work/result/release-bin/codex-rc-linux-amd64 --manifest /work/result/frontend/dist/portable-release.json',
        env={"OLD": previous},
        builder=control.get("previousImage"),
        label="upgrade-rollback",
    )
    require(
        read(staged) == assets == manifest(work / "src" / web / "dist"),
        "Candidate assets changed during verification",
    )
    evidence = read(work / "result/release-bin/evidence.json")
    require(
        evidence["commit"] == task.commit
        and evidence["resources"]["previousCommit"] == env["PREVIOUS"]
        and evidence["resources"]["frontendSha256"] == assets["sha256"]
        and evidence["verifiedWebFiles"] == len(assets["files"]),
        "Candidate Web mismatch",
    )
    return dict(
        binarySha256=evidence["packageSha256"],
        stagedFrontendSha256=assets["sha256"],
        verifiedPublicFiles=len(assets["files"]) - 1,
        previousCommit=env["PREVIOUS"],
        previousImage=control.get("previousImage") or image(task),
        archiveSha256=verify_archive(work / "result"),
        **provenance,
    )


def check_shared_stamp(previous, clean, revision):
    """Only a previous update with no third-party asset generation can be replayed."""
    from .rust_candidate_assets import FINGERPRINT

    before = manifest(clean)
    observed = manifest(previous)
    stamp = read(previous / "portable-release.json")
    require(
        stamp["retained"] == [] and isinstance(stamp["shared"], list) and stamp["shared"],
        "Previous build contains inherited assets without source review",
    )
    require(
        type(stamp["format"]) is int
        and stamp["format"] == 1
        and stamp["commit"] == revision
        and re.fullmatch("[a-f0-9]{40}", stamp["previousCommit"])
        and stamp["previousCommit"] != revision
        and re.fullmatch("[a-f0-9]{64}", stamp["previousIndexSha256"])
        and stamp["currentIndexSha256"] == observed["files"]["index.html"],
        "Invalid previous release stamp",
    )
    index = (clean / "index.html").read_bytes()
    marker = f'<meta name="codex-rc-build" content="{revision}">\n</head>'.encode("ascii")
    require(
        index.count(b"</head>") == 1
        and b"codex-rc-build" not in index.lower()
        and (previous / "index.html").read_bytes() == index.replace(b"</head>", marker)
        and observed["files"].keys() == before["files"].keys() | {"portable-release.json"}
        and all(observed["files"][k] == sha for k, sha in before["files"].items() if k != "index.html"),
        "Previous assets differ from the reviewed source",
    )
    seen = set()
    for item in stamp["shared"]:
        name = "assets/" + item["name"]
        require(
            FINGERPRINT.fullmatch(name)
            and name not in seen
            and before["files"].get(name) == item["sha256"]
            and type(item["bytes"]) is int
            and (clean / name).stat().st_size == item["bytes"],
            "Unknown shared asset",
        )
        seen.add(name)
    current = {p for p in before["files"] if FINGERPRINT.fullmatch(p)}
    expected = [] if current == seen else [sorted(p.removeprefix("assets/") for p in seen)]
    require(stamp["assetHistory"] == expected, "Unexpected retained history")
    return observed


def restore_shared_stamp(task, work, control, old, clean):
    require(old["buildProfile"] == "update", "Previous Rust assets differ from their source")
    revision = old["webCommit"]
    binary = work / "prior-service"
    require(digest(binary) == control["previous"][0], "Changed predecessor before export")
    with workspace(task, source=False) as isolated:
        run(
            task,
            isolated,
            "/previous --export-public-assets /work/export",
            mounts=[(binary, "/previous", False)],
            builder=control.get("previousImage"),
            label="prior-assets",
        )
        exported = isolated / "export"
        dist = work / "previous/frontend/dist"
        require(manifest(dist) == clean, "Changed predecessor source")
        previous = check_shared_stamp(exported, dist, revision)
        require(previous["sha256"] == old["frontendSha256"], "Previous Rust export mismatch")
        # Keep the actual stamped index for the next generation's previousIndexSha256.
        dist.rename(work / "previous-clean")
        exported.rename(dist)
        return previous


def rust_release(task, work, control):
    """Create the private Rust review bundle, never a public Linux service archive."""
    mode = control["mode"]
    rust.stage(task, work)
    dependencies.npm(task, work)
    previous = None
    if mode == "update":
        old = observe(task, control, work)[0]
        previous = old["webCommit"]
        current = task.data["sources"][task.frontend]["commit"]
        require(re.fullmatch("[a-f0-9]{40}", previous), "Invalid previous Web revision")
        # Review the exact Web source identified by the previous artifact.
        evidence = read(task.check / "prior/0/build-evidence.json")
        selected = evidence.get("sources", {})
        prior_web = selected.get("rust-frontend", selected.get("frontend", evidence.get("frontend", {})))
        location = prior_web.get("path", "frontend")
        require(
            location in {"frontend", "rust-frontend"} and prior_web.get("commit", previous) == previous,
            "Unsupported previous Web origin",
        )
        git(task.src, "rev-parse", "--verify", previous + "^{commit}")
        run(
            task,
            work,
            """mkdir -p /work/previous/frontend
git archive "$OLD_WEB:$OLD_PATH" | tar -xf - -C /work/previous/frontend""",
            env={"OLD_WEB": previous, "OLD_PATH": location},
            label="prior-source",
        )
        dependencies.npm(task, work, "/work/previous/frontend")
        run(
            task,
            work,
            "npm --prefix /work/previous/frontend run build",
            env={"VITE_CODEX_RC_BUILD": previous},
            label="prior-frontend",
        )
        earlier = manifest(work / "previous/frontend/dist")
        rebuilt = earlier
        if earlier["sha256"] != old["frontendSha256"]:
            earlier = restore_shared_stamp(task, work, control, old, earlier)
        require(
            earlier["sha256"] == old["frontendSha256"]
            and len(earlier["files"]) == old["frontendFiles"]
            and old["webVersion"] == read(work / "previous/frontend/package.json")["version"],
            "Previous Rust assets differ from their source",
        )
        clean = manifest(work / "src/frontend/dist")
        if previous == current:
            require(rebuilt == clean, "Changed frontend with same revision")
            previous = None
        elif earlier != clean:
            run(
                task,
                work,
                'node frontend/scripts/prepare-portable-release.mjs /work/previous/frontend/dist frontend/dist "$OLD" "$NEW"',
                env={"OLD": previous, "NEW": current},
                label="rust-retain",
            )
            require(
                manifest(work / "previous/frontend/dist") == earlier,
                "Previous Web assets changed during staging",
            )
    assets = manifest(work / "src/frontend/dist")
    rust.compile_service(task, work, mode, previous)
    sha = rust.verify(task, work, assets, mode)
    out = work / "result"
    evidence = dict(
        sourceCommit=task.data["sources"][task.backend]["commit"],
        dirty=task.data["dirty"],
        webCommit=task.data["sources"][task.frontend]["commit"],
        profile=mode,
        binarySha256=sha,
        packageInfoSha256=digest(out / "package-info.json"),
        frontendSha256=assets["sha256"],
        sources=task.data["sources"],
        locks=task.data["locks"],
    )
    provenance = {}
    if mode == "update":
        provenance.update(
            previousCommit=old["rustCommit"],
            previousWebCommit=old["webCommit"],
            previousBinarySha256=control["previous"][0],
            previousImage=control.get("previousImage") or image(task),
        )
    write(out / "build-evidence.json", evidence | provenance)
    probe = work / "src/scripts/rust_linux_candidate.py"
    if probe.is_file():
        run(
            task,
            work,
            """args=(--candidate /work/result --dist frontend/dist --commit "$CODEX_RC_RUST_COMMIT" --web-commit "$CODEX_RC_WEB_COMMIT")
python -B scripts/build/rust_archive.py "${args[@]}"
python -B scripts/build/rust_archive.py "${args[@]}" --verify > /work/result/archive-probe.json""",
            env=rust.environment(task, mode),
            label="private-archive",
        )
    else:
        require(not (work / "src/examples/rust-rc.service").exists(), "Missing Rust archive verifier")
        run(
            task,
            work,
            """cd /work/result
files=(codex-rc package-info.json build-evidence.json component-inventory.json notice-review.json)
sha256sum "${files[@]}" > SHA256SUMS
sha256sum -c SHA256SUMS
tar --sort=name --format=ustar --owner=0 --group=0 --mtime=@0 -czf codex-rc-rust-candidate.tar.gz "${files[@]}" SHA256SUMS
mkdir /work/verify
tar -xzf codex-rc-rust-candidate.tar.gz -C /work/verify
cd /work/verify
sha256sum -c SHA256SUMS
./codex-rc --package-info | cmp package-info.json -""",
            label="private-archive",
        )
    return dict(
        binarySha256=sha,
        stagedFrontendSha256=assets["sha256"],
        archiveSha256=digest(out / "codex-rc-rust-candidate.tar.gz"),
        publicRelease=False,
        **provenance,
    )


def verified_receipt(task, name, **expected):
    record = task.current(task.reports / (name + ".json"))
    require(
        record["status"] == "verified"
        and record["task"] == name
        and all(record.get(k) == v for k, v in expected.items()),
        "Candidate receipt mismatch: " + name,
    )


def verified_tests(task, web_sha, base):
    for suite in ("framework", "contract", "frontend", "backend", "integration"):
        fields = {} if suite == "framework" else dict(image=base, frontendSha256=web_sha)
        report = task.current(task.target / "reports" / suite / "report.json")
        require(
            report == task.record(suite=suite, status="verified", **fields),
            "Missing or mismatched test: " + suite,
        )
        verified_receipt(task, "test-" + suite, **fields)


def build_candidate(task, mode, details):
    path = task.check / "candidate.json"
    control = task.current(path)
    require(control["mode"] == mode and not task.data["dirty"], "Wrong candidate preflight")
    verified_receipt(task, "check-" + mode, controlSha256=digest(path))
    web = frontend(task)
    web_sha = task.current(web / "build-evidence.json")["frontendSha256"]
    base, service = image(task), image(task, True)
    verified_receipt(task, "builder", image=base)
    verified_receipt(task, "builder-backend", image=service)
    verified_receipt(task, "frontend", image=base, frontendSha256=web_sha)
    verified_receipt(task, "backend", image=service, frontendSha256=web_sha)
    verified_tests(task, web_sha, base)
    details.update(
        mode=mode,
        sources=task.data["sources"],
        image=service,
        frontendSha256=web_sha,
    )
    with workspace(task) as work:
        if task.rust:
            details.update(rust_release(task, work, control))
        else:
            details.update(python_release(task, work, control))
        write(work / "result/candidate.json", task.record(**details))
        fresh(task.result)
        shutil.copytree(work / "result", task.result, dirs_exist_ok=True)
    export(task, task.result)


def release():
    task = Task().load()
    action = sys.argv[1]
    mode = action.removeprefix("check-")
    require(action == task.name and mode in ("package", "update"), "Wrong release action")
    with receipt(task) as details:
        if action.startswith("check-"):
            details["controlSha256"] = preflight(task, mode)
        else:
            build_candidate(task, mode, details)


if __name__ == "__main__":
    main(release)
