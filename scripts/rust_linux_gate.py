"""F24-102/133. Offline Linux candidate and tag rehearsal. Never publish or create refs.

Run plan on the trusted checkout before container-build-rust.sh update. Use the
selected predecessor as PREVIOUS_EXE. Run check on its verified build outputs
in a non-root, network-none builder with NO signing material. Deliver only
check's testedSha256 over a trusted job channel to a separate sign invocation.
sign never executes candidate code. Independently run verify on the delivered
four files with the same trusted check digest and inputs, without a signing key.
The workflow must supply event, ref and approval independently of the artifact.
Manual dispatch is always candidate-only.
"""

import argparse
import http.client
import json
import os
from pathlib import Path
import pty
import select
import signal
import socket
import ssl
import subprocess
import tarfile
import tempfile
import time
import tomllib
import zlib

import rust_linux_candidate as linux
from rust_previous_commit import BASELINES as WORKFLOW_REFS, DEFAULT
from rust_publish_source import SHA, ancestor, checkout, clean, directory, git, require

# Keep the explicit historical decisions of linux-release.yml. A Python-only
# baseline cannot pass the independent Rust predecessor checks below.
BASELINES = {ref.removeprefix("refs/tags/"): value for ref, value in WORKFLOW_REFS.items()}
PUBLIC_KEY = "scripts/github-release.pub"


def plan(source, event, ref, commit, baseline=None):
    import rust_release_sign as signing

    tag = ref.removeprefix("refs/tags/") if ref.startswith("refs/tags/") else None
    require(
        SHA.fullmatch(commit)
        and (event == "workflow_dispatch" or (event == "push" and tag))
        and (tag or ref.startswith("refs/heads/")),
        "Expected workflow_dispatch or a tag push",
    )
    if tag:
        require(tag.startswith("v") and signing.VERSION.fullmatch(tag[1:]), "Invalid Linux version tag")
    previous = BASELINES.get(tag, baseline or DEFAULT)
    require(SHA.fullmatch(previous) and previous != commit, "Invalid baseline")
    checkout(source)
    git(source, "check-ref-format", ref)
    clean(source)
    for revision in (ref, "HEAD"):
        require(
            git(source, "rev-parse", "--verify", revision + "^{commit}") == commit.encode(),
            "Event and checkout disagree",
        )
    ancestor(source, previous, commit)

    def committed(name):
        value = signing.read(source / name, 16 << 20)
        require(
            value == git(source, "cat-file", "blob", f"{commit}:{name}", raw=True),
            "Source metadata differs from commit",
        )
        return value

    version = tomllib.loads(committed("rust/Cargo.toml").decode())["package"]["version"]
    signing.version_key(version)
    key_hash = signing.digest(committed(PUBLIC_KEY))
    result = dict(
        event=event,
        ref=ref,
        commit=commit,
        previous=previous,
        version=version,
        tag=tag,
        buildMode="update",
        signing=event == "push",
        publish=False,
        publicKeySha256=key_hash,
    )
    if tag:
        require(tag == "v" + version, "Rust version differs from tag")
        for name in ("frontend/package.json", "docs/api-v2.json", "backend/codex_rc/__init__.py"):
            committed(name)
        result["notesSha256"] = signing.digest(committed(f"docs/releases/{tag}.md"))
        signing.release_plan({**result, "channel": "preview" if "-rc" in tag else "stable"}, source, key_hash)
    return result


def web_check(root, port, index_sha, assets, *, predecessor=None):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_verify_locations(cadata=linux.read(root / "state/tls.crt", 65536).decode("ascii"))
    client = http.client.HTTPSConnection("127.0.0.1", port, context=tls, timeout=5)

    def get(path, expected=200):
        client.request("GET", path, headers={"Accept-Encoding": "identity"})
        response = client.getresponse()
        body = response.read((16 << 20) + 1)
        require(response.status == expected and len(body) <= 16 << 20, "Unexpected loopback response")
        return body

    try:
        require(linux.document(get("/api/v2/health/ready"))["status"] == "ready", "Not ready")
        get("/api/v2/targets", 401)
        if predecessor is None:
            require(linux.sha(get("/")) == index_sha, "Wrong workbench")
        else:
            from rust_previous_index import probe_rust

            binary, manifest, inventory = predecessor
            receipt = probe_rust(
                binary, manifest, inventory, fixture_port=port, tls_cert=root / "state/tls.crt"
            )
            require(
                receipt["previousIndexSha256"] == index_sha
                and receipt["firstSha256"] == inventory.get("previousIndexSha256", index_sha),
                "Unverified previous index",
            )
        for path, digest in assets.items():
            require(
                linux.FINGERPRINT.fullmatch(path) and linux.sha(get("/" + path)) == digest,
                "Old asset mismatch",
            )
    finally:
        client.close()


def startup(binary, root, index_sha, assets, *, fresh, predecessor=None):
    """Bootstrap via a private PTY and reuse only this disposable profile on replacement."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    require(port > 10000, "Expected ephemeral port")
    config = root / "fixture.toml"
    config.write_text(f"port={port}\nconfig_dir='state'\n")
    env = {name: str(root) for name in ("HOME", "TMPDIR", "TMP", "TEMP", "SQLITE_TMPDIR", "XDG_CACHE_HOME")}
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(
            [binary, "-c", config],
            cwd=root,
            env=env,
            umask=0o077,
            stdin=slave if fresh else subprocess.DEVNULL,
            stdout=slave,
            stderr=slave,
        ) as child:
            try:
                startup_log = bytearray()
                deadline = time.monotonic() + 40
                marker = f"Codex RC is available at https://127.0.0.1:{port}/login".encode()
                while marker not in startup_log:
                    require(child.poll() is None and time.monotonic() < deadline, "Startup failed")
                    if select.select([master], [], [], 0.2)[0]:
                        startup_log.extend(os.read(master, 4096))
                        require(len(startup_log) <= 65536, "Excessive startup output")
                require(startup_log.count(b"Initial admin password") == int(fresh), "Unexpected bootstrap")
                web_check(root, port, index_sha, assets, predecessor=predecessor)
                child.send_signal(signal.SIGINT)
                require(child.wait(timeout=15) == 0, "Shutdown failed")
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    finally:
        os.close(master)
        os.close(slave)


def replacement(candidate, previous, manifest, inventory):
    """Only the isolated copies of the two measured executables ever run."""
    with tempfile.TemporaryDirectory(dir=linux.offline()) as tmp:
        work = Path(tmp)
        exe = work / "codex-rc"
        upgrade = work / "upgrade"
        fresh = work / "fresh"
        for path in (upgrade, fresh):
            path.mkdir(mode=0o700)
        prior = inventory["frontend"]["previous"]
        current = inventory["frontend"]["current"]
        assets = {path: inventory["embedded"][path] for path in inventory["previousAssets"]}

        def stage(binary, digest, info):
            data = linux.read(binary, 160 << 20)
            require(linux.sha(data) == digest, "Executable changed")
            next_exe = work / "next"
            with next_exe.open("xb") as output:
                output.write(data)
            next_exe.chmod(0o500)
            next_exe.replace(exe)
            require(linux.sha(linux.package_info(exe)) == info, "Predecessor or replacement mismatch")

        def exercise(root, *, old, bootstrap):
            if old:
                digest = manifest["previousBinary"]
                stage(previous, digest, manifest["previousPackageInfoSha256"])
            else:
                digest = manifest["binary"]
                stage(candidate / "codex-rc", digest, manifest["packageInfoSha256"])
            startup(
                exe,
                root,
                (prior if old else current)["indexSha256"],
                assets,
                fresh=bootstrap,
                predecessor=(exe, manifest, inventory) if old else None,
            )
            observed = linux.digest(exe)
            require(observed == digest, "Executed binary changed during smoke")
            return observed

        exercise(upgrade, old=True, bootstrap=True)
        cert = linux.read(upgrade / "state/tls.crt", 65536)
        updated = exercise(upgrade, old=False, bootstrap=False)
        require(linux.read(upgrade / "state/tls.crt", 65536) == cert, "Replaced TLS state")
        restored = exercise(upgrade, old=True, bootstrap=False)
        require(linux.read(upgrade / "state/tls.crt", 65536) == cert, "Rollback changed TLS state")
        installed = exercise(fresh, old=False, bootstrap=True)
        return dict(fresh=installed, upgrade=updated, rollback=restored)


def smoke(source, candidate, previous, archive_dir, manifest):
    """Check a finished update without a retained build tree or signing dependencies.

    The caller mounts only read-only inputs and passes a measured manifest.
    Export the embedded files from an isolated copy of that exact binary.
    """
    with tempfile.TemporaryDirectory(dir=linux.offline()) as tmp:
        root = Path(tmp)
        binary = root / "codex-rc"
        binary.write_bytes(linux.read(candidate / binary.name, 160 << 20))
        binary.chmod(0o500)
        require(
            linux.digest(binary) == manifest["binary"]
            and linux.digest(archive_dir / linux.ARCHIVE) == manifest["sha256"]
            and linux.digest(previous) == manifest["previousBinary"],
            "Unmeasured update input",
        )
        env = {key: tmp for key in ("HOME", "TMPDIR", "TMP", "TEMP", "SQLITE_TMPDIR", "XDG_CACHE_HOME")}
        dist = root / "dist"
        result = subprocess.run(
            [binary, "--export-public-assets", dist],
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=70,
            umask=0o077,
        )
        require(result.returncode == 0 and not result.stderr, "Asset export failed")
        linux.assemble(candidate, archive_dir, manifest["commit"], dist, root=source, verify_only=True)
        inventory = linux.document(linux.read(candidate / "component-inventory.json"))
        require(inventory["previousCommit"] == manifest["previous"], "Unexpected previous frontend")
        tested = replacement(candidate, previous, manifest, inventory)
        measured = linux.digest(archive_dir / linux.ARCHIVE)
        require(measured == manifest["sha256"], "Archive changed during replacement")
        return {**tested, "archive": measured}


def validate(route, candidate, previous, archive_dir):
    import rust_release_sign as signing

    archive = signing.read(archive_dir / linux.ARCHIVE, signing.LIMIT)
    require(
        signing.read(archive_dir / linux.OUTER) == signing.checksum(linux.ARCHIVE, signing.digest(archive)),
        "Candidate archive digest mismatch",
    )
    manifest = signing.manifest(
        archive,
        previous,
        route["commit"],
        route["version"],
        route["tag"],
        route["publicKeySha256"],
        candidate,
    )
    require(manifest["previous"] == route["previous"], "Wrong predecessor")
    return manifest, archive


def tested_digest(route, manifest):
    import rust_release_sign as signing

    # Hash the event and exact manifest, not just the executable. A dispatch
    # receipt can never be used as the approval for a separate push event.
    return signing.digest(signing.encoded({"format": 1, "route": route, "manifest": manifest}))


def check(*, source, event, ref, commit, baseline, candidate, previous, archive_dir, dist=None):
    import rust_release_sign as signing

    linux.offline()
    route = plan(source, event, ref, commit, baseline)
    manifest, archive = validate(route, candidate, previous, archive_dir)
    if dist is None:
        smoke(source, candidate, previous, archive_dir, manifest)
    else:
        linux.assemble(candidate, archive_dir, commit, dist, root=source, verify_only=True)
        inventory = signing.document(signing.unpack(archive)[0][signing.INVENTORY])
        replacement(candidate, previous, manifest, inventory)
    require(
        plan(source, event, ref, commit, baseline) == route
        and validate(route, candidate, previous, archive_dir) == (manifest, archive),
        "Tested inputs changed",
    )
    return {**route, "archiveSha256": manifest["sha256"], "testedSha256": tested_digest(route, manifest)}


def _handoff(
    output, key, /, *, source, event, ref, commit, baseline, candidate, previous, archive_dir, tested_sha256
):
    import rust_release_sign as signing

    require(event == "push" and ref.startswith("refs/tags/"), "Dispatch cannot sign or approve a release")
    scratch = linux.offline()
    directory(scratch)
    route = plan(source, event, ref, commit, baseline)
    manifest, archive = validate(route, candidate, previous, archive_dir)
    require(tested_digest(route, manifest) == tested_sha256, "Missing or wrong tested archive approval")
    options = dict(
        previous=previous,
        public_key=source / PUBLIC_KEY,
        commit=commit,
        version=route["version"],
        tag=route["tag"],
        source_root=source,
    )

    def inspect(bundle):
        verified, files = signing.verified_bundle(bundle, **options)
        require(
            verified["manifest"] == manifest
            and files[signing.ARCHIVE] == archive
            and plan(source, event, ref, commit, baseline) == route,
            "Signed handoff changed",
        )
        return verified, files

    if key is None:
        verified, _ = inspect(output)
        return verified

    require(
        not os.path.lexists(output)
        and not output.resolve().is_relative_to(source)
        and not output.resolve().is_relative_to("/tmp"),
        "Expected unused private signing output outside the checkout",
    )
    # The signing process gets the immutable bytes already checked above. No
    # rebuild, tar extraction, tag action or execution of candidate programs.
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        stage = Path(tmp)
        (stage / linux.ARCHIVE).write_bytes(archive)
        (stage / linux.OUTER).write_bytes(signing.checksum(linux.ARCHIVE, manifest["sha256"]))
        bundle = stage / "signed"
        signed = signing.sign(
            candidate, bundle, key=key, archive_dir=stage, approved_manifest=manifest, **options
        )
        verified, files = inspect(bundle)
        require(signed == verified, "Signed release plan changed")
        signing.write_bundle(output, files)
    return verified


def sign(*, output, key, **inputs):
    require(key is not None, "Missing signing key")
    return _handoff(output, key, **inputs)


def verify(*, output, **inputs):
    """Recheck a delivered bundle against the separately approved, tested candidate."""
    return _handoff(output, None, **inputs)


def main():
    import rust_release_sign as signing

    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("plan", "check", "sign", "verify"):
        sub = actions.add_parser(action, allow_abbrev=False)
        sub.add_argument("--source", type=Path, required=True)
        sub.add_argument("--event", choices=("workflow_dispatch", "push"), required=True)
        sub.add_argument("--ref", required=True)
        sub.add_argument("--commit", required=True)
        sub.add_argument("--baseline", help="Workflow fallback previous commit for unpinned references")
        if action != "plan":
            sub.add_argument("--candidate", type=Path, required=True)
            sub.add_argument("--previous", type=Path, required=True)
            sub.add_argument("--archive-dir", type=Path)
        if action == "check":
            sub.add_argument("--dist", type=Path, help="If omitted, export from the measured candidate")
        if action in ("sign", "verify"):
            sub.add_argument("--tested-sha256", required=True)
            sub.add_argument("--output", type=Path, required=True)
        if action == "sign":
            sub.add_argument("--key", type=Path, required=True)
    args = vars(parser.parse_args())
    operation = {"plan": plan, "check": check, "sign": sign, "verify": verify}[args.pop("action")]
    if operation != plan and not args["archive_dir"]:
        args["archive_dir"] = args["candidate"]
    try:
        result = operation(**args)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        SyntaxError,
        RuntimeError,
        EOFError,
        subprocess.SubprocessError,
        tarfile.TarError,
        zlib.error,
        linux.ConfigError,
        http.client.HTTPException,
        signing.InvalidSignature,
        signing.UnsupportedAlgorithm,
    ) as exc:
        parser.exit(1, f"Linux gate rejected ({type(exc).__name__}).\n")
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
