"""Pair the first-trust UI with private services, never a real remote SSH host.

Python uses in-memory public-key discovery and the repository's FakeWire only.
Rust can reach only a reserved, untrusted loopback endpoint and must refuse it
before a connection. This is not a positive Rust first-use test.
"""

import argparse
import asyncio
from dataclasses import replace
from pathlib import Path
import secrets
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import asyncssh

from catalog_fixture import FakeWire
from codex_rc.server.ssh_connector import PasswordAuth
import runtime_pair


SCRIPT = "first_trust_pair.mjs"


def host(address, windows, port=22):
    key = asyncssh.generate_private_key("ssh-ed25519").convert_to_public()
    return {
        "address": address,
        "port": port,
        "user": "pairfixture",
        "password": secrets.token_urlsafe(30),
        "platform": "windows" if windows else "linux",
        "fingerprint": key.get_fingerprint(),
    }, key


async def python_case(home):
    linux, linux_key = host("10.254.0.20", False)
    windows, windows_key = host("10.254.0.21", True)
    preset, preset_key = host("192.0.2.51", True)
    objects = {
        row["address"]: (row, key)
        for row, key in ((linux, linux_key), (windows, windows_key), (preset, preset_key))
    }
    mobile = secrets.token_urlsafe(31)
    checked = []
    wires = []
    create = runtime_pair.create_app
    probe = runtime_pair.probe

    async def discover(address, port, *, config, server_host_key_algs, options):
        assert port == 22 and config is None and server_host_key_algs == ["ssh-ed25519"]
        target, key = objects[address]
        assert target is not preset
        version = "SSH-2.0-OpenSSH_for_Windows_9.5" if target is windows else "SSH-2.0-OpenSSH_9.6 Ubuntu"
        # Exercise the service's real banner classifier without network I/O.
        options.protocol_factory().connection_made(SimpleNamespace(get_extra_info=lambda *_: version))
        checked.append(address)
        return key

    def transport(binding, credential, *, authorize_start):
        target, key = objects[binding.address]
        assert binding.username == target["user"] and binding.port == 22
        assert binding.windows == (target["platform"] == "windows")
        assert asyncssh.import_public_key(binding.host_public_key) == key
        assert isinstance(credential, PasswordAuth) and credential.secret == target["password"]
        authorize_start()
        wire = FakeWire("test-only")
        wires.append((binding.address, wire))
        return wire

    repository = None

    def create_private(config):
        nonlocal repository
        app = create(
            replace(
                config,
                ssh_direct_only=True,
                windows_ssh_hosts={(preset["address"], 22): preset_key.export_public_key().decode().strip()},
                ssh_auto_first_use_networks=tuple(target["address"] + "/32" for target in (linux, windows)),
            )
        )
        app.state.connections.transport_factory = transport
        repository = app.state.repository
        return app

    def seed(_, admin):
        repository.create_user("paired-mobile", runtime_pair.hash_password(mobile))

    async def run(*args):
        await probe(*args, synthetic_ssh=[{**linux, "temporaryLogin": mobile}, windows, preset])

    with (
        patch.object(runtime_pair, "create_app", create_private),
        patch.object(runtime_pair, "probe", run),
        patch("codex_rc.server.first_use_ssh.asyncssh.get_server_host_key", discover),
        patch("asyncssh.connect", side_effect=AssertionError("Unexpected attempted SSH")) as external,
    ):
        await runtime_pair.python_pair(home, SCRIPT, seed)
        external.assert_not_called()
    assert checked == [windows["address"]] * 4 + [linux["address"]] * 3
    assert {address for address, _ in wires} == set(objects)
    for _, wire in wires:
        assert not wire.responses
        for method, _ in wire.calls:
            assert not method.startswith(("turn/", "command/", "terminal/"))
            assert method not in {"thread/start", "thread/archive", "thread/delete", "thread/name/set"}


async def rust_case(home, binary):
    import rust_cli

    probe = runtime_pair.probe
    start = rust_cli.start
    incoming = []

    def denied(reader, writer):
        incoming.append(True)
        writer.close()

    # Enable platform policy using only a documentation address. The browser
    # can request a check solely for the reserved, high-numbered loopback port.
    def profile(binary, path):
        _, key = host("192.0.2.51", True)
        pin = path.parent / "synthetic-windows"
        pin.write_text("192.0.2.51 " + key.export_public_key().decode())
        pin.chmod(0o600)
        with path.open("a") as f:
            f.write("windows_ssh_known_hosts='synthetic-windows'\n")
        return start(binary, path)

    async with await asyncio.start_server(denied, "127.0.0.1", 0) as listener:
        endpoint, _ = host("127.0.0.1", False, listener.sockets[0].getsockname()[1])

        async def run(*args):
            await probe(*args, synthetic_ssh=[endpoint])

        with patch.object(runtime_pair, "probe", run), patch.object(rust_cli, "start", profile):
            await runtime_pair.rust_pair(home, binary, SCRIPT)
        assert not incoming


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = options.rust_binary.resolve(strict=True) if options.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe3-trust-") as directory:
        root = Path(directory)
        try:
            asyncio.run(rust_case(root, binary) if binary else python_case(root))
        except Exception as error:
            raise SystemExit(f"First-use fixture failed: {type(error).__name__}") from None
