"""F24-102. Offline Linux candidate and tag rehearsal. Never publish or create refs.

Run plan on the trusted checkout before container-build-rust.sh update. Use the
selected predecessor as PREVIOUS_EXE. Run check on its verified build outputs
in a non-root, network-none builder with NO signing material. Deliver only
check's testedSha256 over a trusted job channel to a separate sign invocation.
sign never executes candidate code. Event and ref must come from the workflow,
not from the artifact. Manual dispatch is always candidate-only.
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
import rust_release_sign as signing
from rust_publish_source import SHA, checkout, clean, directory, git, require

# Keep the explicit historical decisions of linux-release.yml. A Python-only
# baseline cannot pass the independent Rust predecessor checks below.
DEFAULT = "7be4d14fe02e481562cd72bd9f836e92c7154103"
BASELINES = {
    "v0.0.5": "91a7096a5f8d24a3277621ad53b84c1f2bfaa533",
    "v0.0.5-rc.2": "91a7096a5f8d24a3277621ad53b84c1f2bfaa533",
    "v0.0.5-rc.1": "0ea9d680365c88439c49e35cc67c8d64a1d4d94a",
    "v0.0.4": "b0c3e1af0b735ddb3ab37605679c3490c3f4076c",
    "v0.0.4-rc.2": "75e3843e4dfb28e7cb22cdf7732208c7aa53f349",
    "v0.0.4-rc.1": "47a994c75ec0d1456bc063e0d9c381783cc7e3a3",
    "v0.0.3": DEFAULT,
}
PUBLIC_KEY = "scripts/github-release.pub"


def plan(source, event, ref, commit, baseline=None):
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
    git(source, "merge-base", "--is-ancestor", previous, commit)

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


def web_check(root, port, index_sha, assets):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_verify_locations(cadata=signing.read(root / "state/tls.crt", 65536).decode("ascii"))
    client = http.client.HTTPSConnection("127.0.0.1", port, context=tls, timeout=5)

    def get(path, expected=200):
        client.request("GET", path, headers={"Accept-Encoding": "identity"})
        response = client.getresponse()
        body = response.read((16 << 20) + 1)
        require(response.status == expected and len(body) <= 16 << 20, "Unexpected loopback response")
        return body

    try:
        require(signing.document(get("/api/v2/health/ready"))["status"] == "ready", "Not ready")
        get("/api/v2/targets", 401)
        require(signing.digest(get("/")) == index_sha, "Wrong workbench")
        for path, digest in assets.items():
            require(
                linux.FINGERPRINT.fullmatch(path) and signing.digest(get("/" + path)) == digest,
                "Old asset mismatch",
            )
    finally:
        client.close()


def startup(binary, root, index_sha, assets, *, fresh):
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
                web_check(root, port, index_sha, assets)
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
        exe = work / signing.BINARY
        upgrade = work / "upgrade"
        fresh = work / "fresh"
        for path in (upgrade, fresh):
            path.mkdir(mode=0o700)
        prior = inventory["frontend"]["previous"]
        current = inventory["frontend"]["current"]
        assets = {path: inventory["embedded"][path] for path in inventory["previousAssets"]}

        def stage(binary, digest, info):
            data = signing.read(binary, signing.LIMIT)
            require(signing.digest(data) == digest, "Executable changed")
            next_exe = work / "next"
            with next_exe.open("xb") as output:
                output.write(data)
            next_exe.chmod(0o500)
            next_exe.replace(exe)
            require(signing.digest(linux.package_info(exe)) == info, "Predecessor or replacement mismatch")

        def restore():
            stage(previous, manifest["previousBinary"], manifest["previousPackageInfoSha256"])

        def install():
            stage(candidate / signing.BINARY, manifest["binary"], manifest["packageInfoSha256"])

        restore()
        startup(exe, upgrade, prior["indexSha256"], assets, fresh=True)
        cert = signing.read(upgrade / "state/tls.crt", 65536)
        install()
        startup(exe, upgrade, current["indexSha256"], assets, fresh=False)
        require(signing.read(upgrade / "state/tls.crt", 65536) == cert, "Replaced TLS state")
        restore()
        startup(exe, upgrade, prior["indexSha256"], assets, fresh=False)
        require(signing.read(upgrade / "state/tls.crt", 65536) == cert, "Rollback changed TLS state")
        install()
        startup(exe, fresh, current["indexSha256"], assets, fresh=True)


def validate(route, candidate, previous, archive_dir):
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
    # Hash the event and exact manifest, not just the executable. A dispatch
    # receipt can never be used as the approval for a separate push event.
    return signing.digest(signing.encoded({"format": 1, "route": route, "manifest": manifest}))


def check(*, source, event, ref, commit, baseline, candidate, previous, archive_dir, dist):
    linux.offline()
    route = plan(source, event, ref, commit, baseline)
    manifest, archive = validate(route, candidate, previous, archive_dir)
    linux.assemble(candidate, archive_dir, commit, dist, root=source, verify_only=True)
    inventory = signing.document(signing.unpack(archive)[0][signing.INVENTORY])
    replacement(candidate, previous, manifest, inventory)
    require(
        plan(source, event, ref, commit, baseline) == route
        and validate(route, candidate, previous, archive_dir) == (manifest, archive),
        "Tested inputs changed",
    )
    return {**route, "archiveSha256": manifest["sha256"], "testedSha256": tested_digest(route, manifest)}


def sign(
    *, source, event, ref, commit, baseline, candidate, previous, archive_dir, tested_sha256, key, output
):
    require(event == "push" and ref.startswith("refs/tags/"), "Dispatch cannot sign")
    scratch = linux.offline()
    directory(scratch)
    route = plan(source, event, ref, commit, baseline)
    manifest, archive = validate(route, candidate, previous, archive_dir)
    require(tested_digest(route, manifest) == tested_sha256, "Missing or wrong tested archive approval")
    require(
        not os.path.lexists(output)
        and not output.resolve().is_relative_to(source)
        and not output.resolve().is_relative_to("/tmp"),
        "Expected unused private signing output outside the checkout",
    )
    options = dict(
        previous=previous,
        public_key=source / PUBLIC_KEY,
        commit=commit,
        version=route["version"],
        tag=route["tag"],
        source_root=source,
    )
    # The signing process gets the immutable bytes already checked above. No
    # rebuild, tar extraction, tag action or execution of candidate programs.
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        stage = Path(tmp)
        (stage / linux.ARCHIVE).write_bytes(archive)
        (stage / linux.OUTER).write_bytes(signing.checksum(linux.ARCHIVE, manifest["sha256"]))
        bundle = stage / "signed"
        signed = signing.sign(candidate, bundle, key=key, archive_dir=stage, **options)
        verified = signing.verify(bundle, **options)
        require(
            signed == verified
            and verified["manifest"] == manifest
            and plan(source, event, ref, commit, baseline) == route,
            "Signed handoff changed",
        )
        signing.write_bundle(
            output,
            {
                signing.ARCHIVE: archive,
                signing.SUMS: signing.read(bundle / signing.SUMS),
                signing.MANIFEST: signing.read(bundle / signing.MANIFEST),
                signing.SIGNATURE: signing.read(bundle / signing.SIGNATURE, 64),
            },
        )
    return verified


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("plan", "check", "sign"):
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
            sub.add_argument("--dist", type=Path, required=True)
        if action == "sign":
            sub.add_argument("--tested-sha256", required=True)
            sub.add_argument("--key", type=Path, required=True)
            sub.add_argument("--output", type=Path, required=True)
    args = vars(parser.parse_args())
    operation = {"plan": plan, "check": check, "sign": sign}[args.pop("action")]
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
