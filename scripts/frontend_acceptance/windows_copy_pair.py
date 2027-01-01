"""Python only. A pinned synthetic Windows target speaks solely through FakeWire."""

import argparse
import asyncio
from dataclasses import replace
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch
from uuid import uuid4

import asyncssh

from catalog_fixture import FakeWire, T
from codex_rc.server.ssh_connector import PasswordAuth
from rust_fixture import login
import runtime_pair


async def exercise(home, narrow):
    address = "192.0.2.51"
    key = asyncssh.generate_private_key("ssh-ed25519").convert_to_public()
    secret = secrets.token_urlsafe(30)
    login_name = "copyfixture"
    wires = []
    create = runtime_pair.create_app
    browser = runtime_pair.probe

    def transport(binding, credential, *, authorize_start):
        assert (binding.address, binding.port) == (address, 22)
        assert binding.windows and binding.username == login_name
        assert asyncssh.import_public_key(binding.host_public_key) == key
        assert isinstance(credential, PasswordAuth) and credential.secret == secret
        authorize_start()
        wire = FakeWire("Copy fixture")
        wires.append(wire)
        return wire

    def prepare(config):
        pin = key.export_public_key().decode().strip()
        # Direct enrollment also requires an ordinary pin. Both keys are
        # synthetic documentation endpoints. Only the Windows fixture can bind.
        unused = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()
        app = create(
            replace(
                config,
                ssh_direct_only=True,
                ssh_hosts={("192.0.2.52", 22): unused},
                windows_ssh_hosts={(address, 22): pin},
            )
        )
        app.state.connections.transport_factory = transport
        return app

    async def probe(mode, port, cert, password, script):
        async with login(f"https://127.0.0.1:{port}", home, password) as client:
            response = await client.post(
                "enroll-windows-ssh",
                json={
                    "address": address,
                    "port": 22,
                    "windowsUser": login_name,
                    "label": "Windows copy fixture",
                    "credential": {
                        "method": "password",
                        "password": secret,
                        "remember": False,
                        "operationId": str(uuid4()),
                    },
                },
            )
            assert response.status_code in (200, 201), response.status_code
            value = response.json()
            assert value["state"] == "online" and value["binding"]["socketPath"] == "windows-default"
            await browser(mode, port, cert, password, script, narrow=narrow)

    with (
        patch.object(runtime_pair, "create_app", prepare),
        patch.object(runtime_pair, "probe", probe),
        patch("asyncssh.connect", side_effect=AssertionError("No SSH connections")) as ssh,
        patch("asyncssh.get_server_host_key", side_effect=AssertionError("No SSH discovery")) as discovery,
    ):
        await runtime_pair.python_pair(home, "windows_copy_pair.mjs")
        ssh.assert_not_called()
        discovery.assert_not_called()
    assert wires and all(not wire.responses for wire in wires)
    methods = [(method, params) for wire in wires for method, params in wire.calls]
    assert any(method == "thread/list" for method, _ in methods)
    for method, params in methods:
        assert not method.startswith(("turn/", "command/"))
        assert method not in {
            "thread/start",
            "thread/delete",
            "thread/rename",
            "thread/archive",
            "thread/name/set",
        }
        if method == "thread/resume":
            assert params["threadId"] == T


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    options = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="fe2-fake-windows-") as folder:
        asyncio.run(exercise(Path(folder), options.narrow))
