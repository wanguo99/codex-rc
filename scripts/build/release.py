"""Prepare locally verified candidates. No credentials, publication or service management."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile

from . import dependencies, rust
from .artifacts import copy_assets, export, frontend, manifest, output_path, receipt
from .common import Task, digest, fresh, git, main, private, read, require, write
from .containers import image, run, workspace

DEFAULT_PREVIOUS = "7be4d14fe02e481562cd72bd9f836e92c7154103"
MEMBERS = {
    "codex-rc",
    "README.md",
    "codex-rc.toml.example",
    "codex-rc.service",
    "evidence.json",
    "SHA256SUMS",
}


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
            and info["webCommit"] == evidence.get("webCommit", evidence["sourceCommit"]),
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
    write(task.check / "candidate.json", task.record(mode=mode, **inputs))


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
                    read(binary.with_name("package-info.json")) == info and older == info["rustCommit"],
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
    """Read the public tar in place. Reject links, duplicates and unlisted entries."""
    archive = root / "dist/codex-rc-linux-amd64.tar.gz"
    checksum = digest(archive)
    require(
        (root / "dist/SHA256SUMS").read_text().split() == [checksum, archive.name], "Invalid outer checksum"
    )
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        require(
            len(members) == len(MEMBERS)
            and {m.name for m in members} == MEMBERS
            and all(
                m.isfile()
                and m.size < 256 * 1024 * 1024
                and m.mode == (0o755 if m.name == "codex-rc" else 0o644)
                and m.uid == m.gid == 0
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


def python_release(task, work, control):
    web = task.frontend
    copy_assets(task, work / "src" / web)
    mode = control["mode"]
    dependencies.python(task, work, candidate=True)
    dependencies.npm(task, work, "/work/src/" + web)
    args = []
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
        for i, info in enumerate(reports[1:], 1):
            args.extend([f"/work/recovery-{i}", info["commit"]])
    env["PRIOR"] = prior
    command = """if [[ $MODE == package ]]; then
  VITE_CODEX_RC_BUILD="$PREVIOUS" npm --prefix /work/previous/frontend run build
fi
node "$WEB/scripts/prepare-portable-release.mjs" "$PRIOR" "$WEB/dist" "$PREVIOUS" "$REVISION" """
    run(task, work, command + " ".join(args), env=env, label="retain")
    run(task, work, "bash scripts/build/python-release.sh", env=env, label="candidate")
    previous = "/work/result/baseline-bin/codex-rc" if mode == "package" else "/work/prior-service"
    run(
        task,
        work,
        'python -B scripts/portable-bundle-smoke.py "$OLD" --replacement /work/result/release-bin/codex-rc-linux-amd64 --manifest /work/result/frontend/dist/portable-release.json',
        env={"OLD": previous},
        builder=control.get("previousImage"),
        label="upgrade-rollback",
    )
    assets = manifest(work / "src" / web / "dist")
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
        previousCommit=env["PREVIOUS"],
        archiveSha256=verify_archive(work / "result"),
    )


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
        location = "frontend"
        if task.frontend == "rust-frontend" and git(task.src, "ls-tree", previous, "rust-frontend"):
            location = "rust-frontend"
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
        require(earlier["sha256"] == old["frontendSha256"], "Previous Rust assets differ from their source")
        if previous != current:
            run(
                task,
                work,
                'node frontend/scripts/prepare-portable-release.mjs /work/previous/frontend/dist frontend/dist "$OLD" "$NEW"',
                env={"OLD": previous, "NEW": current},
                label="rust-retain",
            )
        else:
            require(earlier == manifest(work / "src/frontend/dist"), "Changed frontend with same revision")
            previous = None
    assets = manifest(work / "src/frontend/dist")
    rust.compile_service(task, work, mode, previous)
    sha = rust.verify(task, work, assets, mode)
    out = work / "result"
    evidence = dict(
        sourceCommit=task.data["sources"][task.backend]["commit"],
        webCommit=task.data["sources"][task.frontend]["commit"],
        profile=mode,
        binarySha256=sha,
        packageInfoSha256=digest(out / "package-info.json"),
        frontendSha256=assets["sha256"],
        sources=task.data["sources"],
        locks=task.data["locks"],
    )
    if mode == "update":
        evidence.update(
            previousCommit=old["rustCommit"],
            previousWebCommit=old["webCommit"],
            previousBinarySha256=control["previous"][0],
        )
    write(out / "build-evidence.json", evidence)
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
    )


def build_candidate(task, mode, details):
    control = task.current(task.check / "candidate.json")
    require(control["mode"] == mode and not task.data["dirty"], "Wrong candidate preflight")
    for name in ("framework", "contract", "frontend", "backend", "integration"):
        report = task.current(task.target / "reports" / name / "report.json")
        require(
            report["status"] == "verified" and report["suite"] == name, "Missing successful test: " + name
        )
    web = frontend(task)
    details.update(
        mode=mode,
        sources=task.data["sources"],
        image=image(task, task.rust),
        frontendSha256=task.current(web / "build-evidence.json")["frontendSha256"],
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
            preflight(task, mode)
        else:
            build_candidate(task, mode, details)


if __name__ == "__main__":
    main(release)
