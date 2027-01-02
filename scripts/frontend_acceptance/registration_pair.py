"""Exercise private Linux environment requests without opening any SSH transport."""

import argparse
import asyncio
from pathlib import Path
import tempfile
from unittest.mock import patch

import asyncssh

from codex_rc.server.ssh_connector import ApprovedSSHBinding
import runtime_pair


async def run(home, binary):
    script = "registration_pair.mjs"
    if binary:
        await runtime_pair.rust_pair(home, binary, script)
        return
    create = runtime_pair.create_app
    attempted = []

    def never(*args, **kwargs):
        attempted.append(True)
        raise AssertionError("No SSH operations in the approval-only fixture")

    def private(config):
        nonlocal registry
        app = create(config)
        app.state.connections.transport_factory = never
        registry = app.state.connections.registry
        return app

    def seed(_, admin):
        for suffix, label in ((41, "seeded"), (42, "automatic")):
            public = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
            binding = ApprovedSSHBinding(f"192.0.2.{suffix}", 22, "fixture", "/fixture/control.sock", public)
            assert registry.approve(admin["id"], label, binding)

    registry = None
    with patch.object(runtime_pair, "create_app", private):
        await runtime_pair.python_pair(home, script, seed)
    assert not attempted


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = options.rust_binary.resolve(strict=True) if options.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe3-enroll-") as directory:
        asyncio.run(run(Path(directory), binary))
