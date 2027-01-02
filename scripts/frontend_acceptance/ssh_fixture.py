"""Run disposable, pinned loopback targets in front of the paired service.

This fixture accepts no endpoint, socket or Web/SSH credential options. Ephemeral
authentication material, when needed, travels exclusively over the existing
anonymous browser input pipe. Never print raw exceptions, payloads or URLs.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import secrets
import sys
import tempfile

from runtime_pair import probe
from runtime_pair_targets import Target, server
from rust_fixture import ACTIVE, ENROLL, login, success


def endpoint(host, *, password=False, key=False, public_key=False):
    enrollment = host.enrollment()
    assert enrollment["address"] == "127.0.0.1" and 1024 < host.port < 65536
    data = {
        "label": host.title,
        "address": enrollment["address"],
        "port": host.port,
        "user": host.login,
        "fingerprint": host.key.get_fingerprint(),
    }
    if password is True or password == host.title:
        data["password"] = host.password
    if key == host.title:
        data["passphrase"] = secrets.token_urlsafe(30)
        # The Python service supports up to 32 rounds for imported keys.
        # These one-use fixture keys never leave the anonymous local pipe.
        data["privateKey"] = host.client.export_private_key(
            "openssh", passphrase=data["passphrase"], rounds=32, ignore_few_rounds=True
        ).decode()
    if public_key == host.title:
        data["publicKey"] = host.client.export_public_key().decode().strip()
    return data


def verify_host(host):
    # Fixture.listen answers this fixed identity check with an in-memory value.
    # It never invokes the program or opens a shell.
    assert all(command == "/usr/bin/id -u" for command in host.commands)
    assert all(path == host.expected_path for path in host.paths)
    assert not host.responses
    for frame in host.frames:
        method = frame.get("method", "")
        assert not method.startswith(("turn/", "command/", "terminal/"))
        assert method not in {
            "thread/start",
            "thread/archive",
            "thread/unarchive",
            "thread/delete",
            "thread/settings/update",
            "thread/name/set",
        }
        if method == "thread/resume":
            assert frame["params"]["threadId"] == ACTIVE


async def enroll(reader, host, remember=True):
    record = success(await reader.post(ENROLL, json={**host.enrollment(remember), "label": host.title}))
    assert record["state"] == "online" and record["connectionEpoch"]
    assert record["binding"]["hostFingerprint"] == host.key.get_fingerprint()
    return record


async def run(home, binary, script, labels, seed, verify, parameters, factory, prepare):
    mode = "rust" if binary else "python"
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(factory(home / str(i), label).listen())
            for i, label in enumerate(labels)
        ]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        reader = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        assert not success(await reader.get("targets"))["items"]
        before = [await enroll(reader, host) for host in hosts] if seed else []
        if prepare:
            await prepare(reader, hosts, before, mode)
        payload = [endpoint(host, **parameters) for host in hosts]
        await probe(mode, port, root / "tls.crt", password, script, synthetic_ssh=payload)
        for host in hosts:
            verify_host(host)
        await verify(reader, hosts, before, mode)


def paired(
    script,
    verify,
    *,
    labels=("paired",),
    seed=True,
    password=False,
    key=False,
    public_key=False,
    factory=Target,
    prepare=None,
):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    if not __debug__ or not sys.platform.startswith("linux"):
        parser.error("Use Linux with assertions enabled")
    binary = options.rust_binary.resolve(strict=True) if options.rust_binary else None
    try:
        params = dict(password=password, key=key, public_key=public_key)
        with tempfile.TemporaryDirectory(prefix="fe3-") as directory:
            asyncio.run(run(Path(directory), binary, script, labels, seed, verify, params, factory, prepare))
    except Exception as error:
        # The browser report already contains sanitized per-W outcomes.
        raise SystemExit(f"Isolated SSH pairing failed: {type(error).__name__}") from None
