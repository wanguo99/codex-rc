"""F24-082/083. Prepare an offline private Linux update. Never install or restart.

Only trusted owner code calls dispatch(CALLER, ACTION, ...) from the fixed
launcher. Its prepare callback can send the selected digests to a separate
build job. Supply a pinned local image ID, a private TMPDIR and an unused
output outside the checkout. The signer receives testedSha256 via a trusted
job channel, reads the measured files separately and never executes them.
No key, configuration, deployment path or caller is part of a receipt.
"""

import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_linux_candidate as linux
import rust_linux_gate as gate
import rust_publish_source as source
from rust_publish_source import directory, git, require
from rust_publish_window import UNIT
import rust_release_sign as signing

LOCKS = ("rust/Cargo.toml", "rust/Cargo.lock", "frontend/package.json", "frontend/package-lock.json")
IMAGE = re.compile("sha256:[a-f0-9]{64}")
OUTPUTS = (*signing.TESTED, signing.SUMS, linux.ARCHIVE, linux.OUTER)
TOOLS = (
    "rust_linux_gate.py",
    "rust_publish_source.py",
    "rust_linux_candidate.py",
    "rust_previous_commit.py",
    "rust_previous_index.py",
    "rust_retained_history.py",
)
# Match the preflight in rust-builder-image.sh, including dependency resolution
# with an empty home. The predecessor may have a different frontend lock.
CACHE = """
set -euo pipefail
umask 077
cd "$1"
sha256sum -c --strict /opt/rc-locks >&2
mkdir -p "$TMPDIR/rust/src" "$TMPDIR/frontend" "$TMPDIR/previous"
cp rust/Cargo.toml rust/Cargo.lock "$TMPDIR/rust/"
touch "$TMPDIR/rust/src/main.rs"
cp frontend/package{,-lock}.json "$TMPDIR/frontend/"
cp "$2"/package{,-lock}.json "$TMPDIR/previous/"
cd "$TMPDIR"
cargo metadata --manifest-path rust/Cargo.toml --format-version 1 --frozen >/dev/null
cp -r /opt/rc-npm "$npm_config_cache"
for folder in frontend previous; do
    npm --prefix "$folder" ci --offline --ignore-scripts --no-audit --no-fund >&2
done
cat /opt/rc-locks
"""
SMOKE = """
import json, sys
from pathlib import Path
sys.path.insert(0, '/tools')
import rust_linux_gate as gate
candidate = Path('/candidate')
result = gate.smoke(Path('/source'), candidate, Path('/prior/codex-rc'), candidate, json.load(sys.stdin))
print(json.dumps(result))
"""


def snapshot(repository, commit, work):
    """Copy only reachable committed objects. No origin, external object store or checkout hooks."""
    require(source.SHA.fullmatch(commit), "Expected exact snapshot commit")
    target = work / "source"
    target.mkdir(mode=0o700)
    git(target, "init", "-q", "--template=", "--initial-branch=main")
    # Stream the pack via a private file to bound memory for long histories.
    with tempfile.TemporaryFile(dir=work) as revs, tempfile.TemporaryFile(dir=work) as pack:
        revs.write(commit.encode("ascii") + b"\n")
        revs.seek(0)
        git(repository, "pack-objects", "--stdout", "--revs", stdin=revs, stdout=pack, timeout=900)
        pack.seek(0)
        git(target, "index-pack", "--stdin", "--strict", stdin=pack, timeout=900)
    git(target, "update-ref", "HEAD", commit)
    git(target, "read-tree", "-m", "-u", "HEAD")
    source.checkout(target)
    source.clean(target)
    for name in ("scripts/container-build-rust.sh", "scripts/rust_scratch.sh", *LOCKS):
        require(
            signing.read(target / name, 16 << 20)
            == git(target, "cat-file", "blob", f"{commit}:{name}", raw=True),
            "Build input differs from selected commit",
        )
    return target


def run(command, work, *, cwd=None, data=b"", extra=None, timeout=3600):
    # Never inherit caller-selected Docker endpoints, credential helpers,
    # executable search paths, Git overrides, caches or output locations.
    env = {k: str(work) for k in ("TMPDIR", "TEMP", "TMP", "RUST_TMPDIR", "HOME", "XDG_CACHE_HOME")}
    env.update(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_ALLOW_PROTOCOL="",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_OPTIONAL_LOCKS="0",
        PYTHONDONTWRITEBYTECODE="1",
    )
    result = subprocess.run(
        command,
        cwd=cwd or work,
        env=env | (extra or {}),
        input=data,
        capture_output=True,
        timeout=timeout,
        umask=0o077,
    )
    require(result.returncode == 0, "Build or offline verification failed")
    return result.stdout


def offline(image, work, inputs, command, *, data=b""):
    require(IMAGE.fullmatch(image), "Expected pinned local image ID")
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        job = "/builder/RAN/job"
        args = [
            "/usr/bin/docker",
            "run",
            "--rm",
            "--pull",
            "never",
            "--network",
            "none",
            "--read-only",
            "-i",
            "--platform",
            "linux/amd64",
            "--security-opt=no-new-privileges",
            "--cap-drop=ALL",
            "--user",
            f"{os.geteuid()}:{os.getegid()}",
            "--workdir",
            job,
            "--mount",
            f"type=bind,src={tmp},dst={job}",
        ]
        for dst, src in inputs.items():
            directory(src)
            args.extend(["--mount", f"type=bind,src={src},dst=/{dst},readonly"])
        for key in ("HOME", "TMP", "TEMP", "TMPDIR", "XDG_CACHE_HOME"):
            args.extend(["-e", f"{key}={job}"])
        args.extend(
            [
                "-e",
                f"CARGO_HOME={job}/cargo",
                "-e",
                f"npm_config_cache={job}/npm",
                "-e",
                "CARGO_NET_OFFLINE=true",
                "-e",
                "npm_config_offline=true",
            ]
        )
        return run([*args, image, *command], work, data=data, timeout=600)


def cache_locks(root):
    return b"".join(signing.checksum(name, linux.digest(root / name)) for name in LOCKS)


def baseline(previous):
    old, binary, info = signing.predecessor(previous)
    return dict(previous=old["rustCommit"], previousBinary=binary, previousPackageInfoSha256=info)


def expected_smoke(manifest):
    return dict(
        fresh=manifest["binary"],
        upgrade=manifest["binary"],
        rollback=manifest["previousBinary"],
        archive=manifest["sha256"],
    )


def receipt(manifest, image):
    require(
        IMAGE.fullmatch(image) and manifest["channel"] == "private" and manifest["tag"] is None,
        "Expected private Linux build",
    )
    evidence = dict(
        purpose="rust-local-update-v1", image=image, manifest=manifest, smoke=expected_smoke(manifest)
    )
    return {
        **{
            k: manifest[k]
            for k in (
                "commit",
                "previous",
                "previousBinary",
                "previousPackageInfoSha256",
                "binary",
                "packageInfoSha256",
            )
        },
        "archiveSha256": manifest["sha256"],
        "manifestSha256": signing.digest(signing.encoded(manifest)),
        "builderSha256": image.removeprefix("sha256:"),
        "freshSha256": evidence["smoke"]["fresh"],
        "upgradeSha256": evidence["smoke"]["upgrade"],
        "rollbackSha256": evidence["smoke"]["rollback"],
        "testedSha256": signing.digest(signing.encoded(evidence)),
    }


def measured(candidate, previous, commit, version, *, expected_history=...):
    require(set(os.listdir(candidate)) == set(OUTPUTS), "Unexpected candidate directory")
    route = dict(commit=commit, version=version, tag=None, publicKeySha256=None, **baseline(previous))
    manifest, archive = gate.validate(route, candidate, previous, candidate)
    members, hashes, _ = signing.unpack(archive)
    evidence = signing.document(members[signing.EVIDENCE])
    if expected_history is not ...:
        require(
            evidence.get("previousEvidenceSha256") == expected_history,
            "Candidate omitted or changed the previous evidence digest",
        )
    require(
        evidence["release"] is False
        and evidence["componentInventorySha256"] == hashes[signing.INVENTORY]
        and evidence["noticeReviewSha256"] == hashes[signing.REVIEW],
        "Missing update build evidence",
    )
    return manifest


def stage_history(previous, prior, expected):
    """The digest comes from the trusted build job, independently of the supplied files."""
    receipt = signing.read(prior / signing.EVIDENCE, signing.MEMBERS[signing.EVIDENCE])
    require(signing.digest(receipt) == expected, "Unexpected previous build evidence")
    evidence = signing.document(receipt)
    for name, field in (
        (signing.INVENTORY, "componentInventorySha256"),
        (signing.REVIEW, "noticeReviewSha256"),
    ):
        data = signing.read(previous.with_name(name), signing.MEMBERS[name])
        require(signing.digest(data) == evidence.get(field), "Previous report mismatch")
        with (prior / name).open("xb") as stream:
            stream.write(data)


def prepare_update(root, previous, request, work, image, previous_evidence_sha256=None):
    """Run the existing update recipe only in the independent committed checkout."""
    prior = work / "prior"
    prior.mkdir(mode=0o700)
    for name in linux.INPUTS:
        (prior / name).write_bytes(signing.read(previous.with_name(name), signing.MEMBERS[name]))
    extra = {}
    if previous_evidence_sha256 is not None:
        stage_history(previous, prior, previous_evidence_sha256)
        extra["PREVIOUS_EVIDENCE_SHA256"] = previous_evidence_sha256
    exe = prior / signing.BINARY
    exe.chmod(0o500)
    require({"commit": request["commit"], **baseline(exe)} == request, "Previous build changed")
    for name in ("package.json", "package-lock.json"):
        (prior / name).write_bytes(
            git(root, "cat-file", "blob", f"{request['previous']}:frontend/{name}", raw=True)
        )
    mounts = {"source": root, "prior": prior}
    locks = cache_locks(root)
    observed = offline(image, work, mounts, ["bash", "-c", CACHE, "cache", "/source", "/prior"])
    require(observed == locks, "Unexpected offline cache lock set")

    candidate = work / "candidate"
    run(
        ["/bin/bash", "scripts/container-build-rust.sh", "update"],
        work,
        cwd=root,
        extra=dict(OUT=str(candidate), PREVIOUS_EXE=str(exe), RUST_BUILDER_IMAGE=image, **extra),
    )
    require(
        git(root, "rev-parse", "--verify", "HEAD") == request["commit"].encode("ascii")
        and {"commit": request["commit"], **baseline(exe)} == request,
        "Build changed the selected snapshot or predecessor",
    )
    source.clean(root)
    version = tomllib.loads(linux.read(root / "rust/Cargo.toml").decode())["package"]["version"]
    manifest = measured(candidate, exe, request["commit"], version, expected_history=previous_evidence_sha256)
    require(request.items() <= manifest.items(), "Unexpected build baseline")
    prior_web = signing.document(linux.read(candidate / signing.INVENTORY))["frontend"]["previous"]
    require(
        prior_web["lockSha256"] == linux.digest(prior / "package-lock.json")
        and prior_web["version"] == signing.document(linux.read(prior / "package.json"))["version"],
        "Previous Web input mismatch",
    )
    tools = work / "tools"
    tools.mkdir(mode=0o700)
    for name in TOOLS:
        (tools / name).write_bytes(signing.read(Path(__file__).resolve().with_name(name), 1 << 20))
    result = offline(
        image,
        work,
        {**mounts, "candidate": candidate, "tools": tools},
        ["python", "-IB", "-c", SMOKE],
        data=signing.encoded(manifest),
    )
    require(signing.document(result) == expected_smoke(manifest), "Missing replacement evidence")
    require(
        cache_locks(root) == locks and measured(candidate, previous, request["commit"], version) == manifest,
        "Tested candidate changed",
    )
    return candidate, manifest


def export_candidate(candidate, output, previous, manifest):
    """Reserve fresh output and copy bounded inputs. Discard only the files we created on failure."""
    limits = {**signing.MEMBERS, linux.ARCHIVE: signing.LIMIT, linux.OUTER: 256}
    output.mkdir(mode=0o700)
    reserved = output.lstat()
    created = {}
    try:
        for name in OUTPUTS:
            path = output / name
            with path.open("xb") as stream:
                created[path] = os.fstat(stream.fileno())
                os.fchmod(stream.fileno(), 0o500 if name == signing.BINARY else 0o600)
                stream.write(signing.read(candidate / name, limits[name]))
        require(
            os.path.samestat(reserved, output.lstat())
            and measured(output, previous, manifest["commit"], manifest["version"]) == manifest,
            "Export differs from tested candidate",
        )
    except BaseException:
        if not source.absent(output) and os.path.samestat(reserved, output.lstat()):
            for path, original in created.items():
                if not source.absent(path) and os.path.samestat(path.lstat(), original):
                    path.unlink()
            if not any(output.iterdir()):
                output.rmdir()
        raise


def build_candidate(
    *,
    repository,
    previous,
    commit,
    previous_binary,
    previous_info,
    output,
    image,
    previous_evidence_sha256=None,
):
    directory(output.parent)
    scratch = source.scratch_path()
    require(
        source.SHA.fullmatch(commit)
        and IMAGE.fullmatch(image)
        and (previous_evidence_sha256 is None or signing.DIGEST.fullmatch(previous_evidence_sha256))
        and not os.path.lexists(output)
        and not output.resolve().is_relative_to(repository)
        and not scratch.is_relative_to(repository)
        and "," not in str(scratch),
        "Expected isolated private build locations and pinned inputs",
    )
    selected = source.checkout(repository)
    expected = dict(previousBinary=previous_binary, previousPackageInfoSha256=previous_info)
    request = {"commit": commit, **baseline(previous)}
    require(expected.items() <= request.items(), "Previous artifact differs from active package")

    def recheck():
        require(
            source.checkout(repository) == selected
            and git(repository, "symbolic-ref", "-q", "HEAD") == b"refs/heads/main"
            and git(repository, "rev-parse", "--verify", "HEAD") == commit.encode()
            and source.changed(repository, request["previous"], commit),
            "Expected an authorized main update",
        )
        source.clean(repository)

    recheck()
    with tempfile.TemporaryDirectory(dir=scratch) as tmp, source.scratch_directory(Path(tmp)):
        work = Path(tmp)
        root = snapshot(repository, commit, work)
        candidate, manifest = prepare_update(root, previous, request, work, image, previous_evidence_sha256)
        recheck()
        export_candidate(candidate, output, previous, manifest)
    return receipt(manifest, image)


def sign_private(*, candidate, previous, commit, image, tested_sha256, key, public_key, output):
    """Separate network-none job. Authorize only the already-tested private archive."""
    scratch = linux.offline()
    directory(scratch)
    directory(output.parent)
    directory(candidate)
    require(not os.path.lexists(output), "Expected unused signing output")
    version = signing.document(signing.read(candidate / signing.INFO, 65536))["version"]
    manifest = measured(candidate, previous, commit, version)
    proof = receipt(manifest, image)
    require(proof["testedSha256"] == tested_sha256, "Missing trusted smoke receipt")
    archive = signing.read(candidate / linux.ARCHIVE, signing.LIMIT)
    require(signing.digest(archive) == proof["archiveSha256"], "Archive changed before signing")
    options = dict(commit=commit, version=version, previous=previous, public_key=public_key)
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        stage = Path(tmp)
        (stage / linux.ARCHIVE).write_bytes(archive)
        (stage / linux.OUTER).write_bytes(signing.checksum(linux.ARCHIVE, manifest["sha256"]))
        bundle = stage / "signed"
        signed = signing.sign(
            candidate, bundle, archive_dir=stage, key=key, approved_manifest=manifest, **options
        )
        verified, files = signing.verified_bundle(bundle, **options)
        require(
            signed == verified and signed["manifest"] == manifest and files[signing.ARCHIVE] == archive,
            "Signed candidate mismatch",
        )
        # Export exactly the verified bytes. Do not re-open any bundle member.
        signing.write_bundle(output, files)
    return proof


def running(root, probe):
    """The trusted probe verifies service identity and health and returns PID and raw --package-info."""
    config = root / "config/central.toml"
    raw, stamp = source.read_private(config, 1 << 20)
    state = root / "state/central"
    directory(state.parent)
    identity = directory(state)
    configured = Path(tomllib.loads(raw.decode())["config_dir"])
    require(configured in (state, Path("../state/central")), "Expected managed state directory")
    binary = root / "codex-rc"
    fd = os.open(binary, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = source.private_file(binary, fd)
        require(before.st_mode & stat.S_IXUSR and 0 < before.st_size <= signing.LIMIT, "Invalid executable")
        digest = signing.stream_digest(stream, before.st_size)
        pid, package = probe(UNIT, binary, config)
        require(
            type(pid) is int
            and pid > 0
            and type(package) is bytes
            and 0 < len(package) <= 65536
            and source.private_file(binary, fd).st_ctime_ns == before.st_ctime_ns
            and source.read_private(config, 1 << 20) == (raw, stamp)
            and directory(state) == identity,
            "Running service changed",
        )
    info = signing.document(package)
    commit = info["commit"]
    require(
        source.SHA.fullmatch(commit)
        and info["rustCommit"] == info["webCommit"] == commit
        and info["buildProfile"] in ("build", "package", "update")
        and info["apiVersion"] == 2
        and info["coreSessionsOnly"] is True
        and info["os"] == "linux"
        and info["arch"] == "x86_64",
        "Unexpected running package",
    )
    base = dict(previous=commit, previousBinary=digest, previousPackageInfoSha256=signing.digest(package))
    return base, (pid, stamp, identity, before.st_dev, before.st_ino, before.st_ctime_ns)


def dispatch(
    caller,
    action,
    *,
    scratch,
    probe,
    previous=None,
    image=None,
    public_key=None,
    bundle=None,
    prepare=None,
    accept=None,
):
    """Trusted launcher adapter. Only caller and action are command-line arguments.

    prepare(request) returns the trusted build's testedSha256 after the private
    signer has populated the fixed bundle. accept(proof, recheck) must verify the
    same archive and binary digests just before consuming them under this lock.
    Neither callback is called for check or an unchanged runtime.
    """
    require(
        re.fullmatch("[a-z_][a-z0-9_-]{0,63}", caller) and action in ("check", "publish"),
        "Unexpected launcher arguments",
    )
    root = Path.cwd()

    def select(revision):
        active = running(root, probe)
        request = {"commit": revision.commit, **active[0]}
        rebuild = source.changed(revision.source, request["previous"], revision.commit)
        if action == "check" or not rebuild:
            return (
                active,
                dict(result="checked" if action == "check" else "unchanged", rebuild=rebuild, **request),
                None,
            )
        require(
            callable(prepare)
            and callable(accept)
            and previous
            and bundle
            and public_key
            and image
            and IMAGE.fullmatch(image)
            and baseline(previous) == active[0],
            "Missing trusted build inputs or wrong predecessor",
        )
        key_hash = signing.load_public_key(public_key)[1]
        source.local_source(root, caller, expected=revision)
        source.assert_no_transaction(root)
        tested = prepare(request.copy())
        require(isinstance(tested, str) and signing.DIGEST.fullmatch(tested), "Expected trusted test digest")
        return active, request, (key_hash, tested)

    def handoff(revision, selected, recheck):
        active, request, job = selected

        def guard():
            recheck()
            require(running(root, probe) == active, "Active package or configuration changed")
            if job is None:
                return request
            key_hash, tested = job
            directory(bundle)
            require(signing.load_public_key(public_key)[1] == key_hash, "Trusted public key changed")
            rust = git(revision.source, "cat-file", "blob", revision.commit + ":rust/Cargo.toml", raw=True)
            version = tomllib.loads(rust.decode())["package"]["version"]
            verified = signing.verify(
                bundle,
                previous=previous,
                public_key=public_key,
                commit=revision.commit,
                version=version,
            )
            proof = receipt(verified["manifest"], image)
            require(
                request.items() <= proof.items()
                and proof["testedSha256"] == tested
                and signing.load_public_key(public_key)[1] == key_hash,
                "Signed update differs from the tested candidate",
            )
            recheck()
            return proof

        summary = guard()
        if job is not None:
            source.assert_no_transaction(root)
            accept(summary.copy(), guard)
        return summary

    with source.scratch_directory(scratch):
        return source.with_source(root, caller, build=select, accept=handoff)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("build", "sign"):
        sub = commands.add_parser(action, allow_abbrev=False)
        sub.add_argument("--commit", required=True)
        sub.add_argument("--previous", type=Path, required=True)
        sub.add_argument("--image", required=True, help="Pinned local sha256 image ID")
        sub.add_argument("--output", type=Path, required=True)
        if action == "build":
            sub.add_argument("--repository", type=Path, required=True)
            sub.add_argument("--previous-binary", required=True)
            sub.add_argument("--previous-info", required=True)
            sub.add_argument("--previous-evidence-sha256", help="Trusted digest for a marked predecessor")
        else:
            sub.add_argument("--candidate", type=Path, required=True)
            sub.add_argument("--tested-sha256", required=True)
            sub.add_argument("--key", type=Path, required=True)
            sub.add_argument("--public-key", type=Path, required=True)
    args = vars(parser.parse_args())
    operation = build_candidate if args.pop("action") == "build" else sign_private
    try:
        result = operation(**args)
    except Exception as exc:
        parser.exit(1, f"Private candidate rejected ({type(exc).__name__}).\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
