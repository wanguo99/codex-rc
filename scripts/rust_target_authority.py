"""Python P1-04 authority reference. No system files, credentials or network traffic."""

from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import socket
from types import SimpleNamespace
from unittest.mock import patch

import asyncssh
from fastapi import HTTPException

from codex_rc.server import config, first_use_ssh
from codex_rc.server.first_use_ssh import FirstUseSSH
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.trusted_hosts import DirectSSHHosts
from rust_diff import check


def identity(**change):
    return SimpleNamespace(
        **({"user_id": "owner", "workspace_id": "workspace", "device_id": "device"} | change)
    )


def rejected(call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except HTTPException as exc:
        check(exc.status_code == 409, "confirmation failure classification")
        return exc.detail
    raise AssertionError("invalid confirmation accepted")


async def confirmations(root):
    owner = identity()
    key = asyncssh.generate_private_key("ssh-ed25519")
    public = key.export_public_key().decode().strip()
    address = ("10.23.4.2", 22)
    version = ""
    now = 500.0
    allowed = True

    async def mock_key(*args, **kwargs):
        check(args == address and kwargs["server_host_key_algs"] == ["ssh-ed25519"], "key lookup scope")
        check(kwargs["config"] is None, "no SSH profile")
        options = kwargs.get("options")
        if options is not None:
            options.client_factory().connection_made(
                SimpleNamespace(
                    get_extra_info=lambda name, default: version if name == "server_version" else default
                )
            )
        return key

    async def challenge(index, platform, automatic=True):
        path = root / f"known-{index}"
        use = FirstUseSSH(path, (), ("10.23.4.0/24",)) if automatic else FirstUseSSH(path, ("10.23.4.0/24",))
        use.permits = lambda endpoint: allowed and endpoint == address
        result = await use.discover(owner, address, "Worker", set())
        check(
            result["sshPlatform"] == platform and result["fingerprint"] == key.get_fingerprint(), "platform"
        )
        code = result["confirmationId"]
        check(use.confirmations[code].expires == now + 120 and not path.exists(), "120s ephemeral challenge")
        return use, code

    with (
        patch.object(first_use_ssh, "monotonic", side_effect=lambda: now),
        patch.object(asyncssh, "get_server_host_key", mock_key),
        patch.object(asyncssh, "SSHClientConnectionOptions", SimpleNamespace),
    ):
        for index, (version, platform) in enumerate(
            (
                ("SSH-2.0-OpenSSH_for_Windows_9.5", "windows"),
                ("SSH-2.0-OpenSSH_9.6p1 Ubuntu", "linux"),
                ("SSH-2.0-OpenSSH_9.2p1 Debian", "linux"),
                ("SSH-2.0-OpenSSH_9.2p1", "unknown"),
                ("SSH-2.0-Other Ubuntu", "unknown"),
                ("", "unknown"),
            )
        ):
            use, code = await challenge(index, platform)
            call = use.confirm
            valid = (owner, address, "Worker", code, None)
            windows = platform == "windows"
            if platform != "unknown":
                rejected(call, *valid, windows=not windows)
            for actor in (
                identity(user_id="other"),
                identity(workspace_id="other"),
                identity(device_id="other"),
            ):
                rejected(call, actor, *valid[1:], windows=windows)
            rejected(call, owner, ("10.23.4.3", 22), *valid[2:], windows=windows)
            rejected(call, owner, address, "worker", code, None, windows=windows)
            allowed = False
            rejected(call, *valid, windows=windows)
            allowed = True
            check(
                code in use.confirmations and not use.pins and not use.windows_pins,
                "invalid scope consumed challenge",
            )
            now += 119.999
            check(call(*valid, windows=windows) == public, "valid scope before deadline")
            rejected(call, *valid, windows=windows)
            path = use.windows_path if windows else use.path
            check(path.stat().st_mode & 0o077 == 0, "pin permissions")
            if windows:
                path.unlink()  # distinct FirstUseSSH instances share this fixed file name
        version = "SSH-2.0-OpenSSH_for_Windows_9.5"
        use, code = await challenge("fixed", "linux", automatic=False)
        now += 120
        rejected(use.confirm, owner, address, "Worker", code, None)
        check(not use.path.exists(), "expired challenge persisted")
        use, code = await challenge("changed", "windows")
        detail = rejected(use.confirm, owner, address, "Worker", code, "changed", windows=True)
        check(
            "指纹已变化" in detail and code not in use.confirmations and not use.windows_path.exists(),
            "key race",
        )
        use, code = await challenge("same", "windows")
        check(
            use.confirm(owner, address, "Worker", code, public, windows=True) == public
            and not use.windows_path.exists(),
            "already pinned",
        )
    print("PASS Python mock platform, first-use scope, 120s boundary and key race", flush=True)


def aliases(root):
    endpoint = ("127.0.0.1", 2222)
    public = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()
    hosts = DirectSSHHosts({endpoint: public})

    def registry(alias):
        cfg = config.SelfSSHConfig(endpoint, alias)
        reg = TargetRegistry(None, direct_hosts=hosts, self_ssh=cfg)
        binding = ApprovedSSHBinding(*endpoint, "worker", str(alias), public)
        return reg, binding

    def verify(reg, binding, expected):
        check(reg._verified_self_socket(binding) == expected, "protected alias resolution")
        if expected:
            with patch.object(hosts, "allows_account", return_value=False):
                check(
                    reg.transport_binding(binding)
                    == replace(binding, socket_path=str(expected), service_uid=os.geteuid()),
                    "physical path and service UID",
                )

    link = root / "link"
    target = root / "socket"
    other = root / "other"
    with socket.socket(socket.AF_UNIX) as first, socket.socket(socket.AF_UNIX) as second:
        first.bind(str(target))
        second.bind(str(other))
        target.chmod(0o600)
        other.chmod(0o600)
        link.symlink_to(target)
        reg, binding = registry(link)
        verify(reg, binding, target)
        link.unlink()
        link.symlink_to(other)
        verify(reg, binding, None)
        link.unlink()
        link.symlink_to(target)
        target.chmod(0o620)
        verify(reg, binding, None)
        target.chmod(0o600)
        root.chmod(0o720)
        try:
            verify(reg, binding, None)
        finally:
            root.chmod(0o700)
        with patch.object(os, "geteuid", return_value=os.geteuid() + 1):
            verify(reg, binding, None)
        verify(reg, binding, target)
        alias = root / "app-server-control" / "app-server-control.sock"
        with patch.object(config, "_CODEX_DAEMON_ROOT", root):
            reg, binding = registry(alias)
        verify(reg, binding, None)
        alias.parent.mkdir(mode=0o700)
        physical = root / f"codex-daemon-{os.geteuid()}" / sha256(os.fsencode(alias)).hexdigest()
        check(reg.self_ssh.late_native_socket == physical, "precomputed protected native path")
        physical.parent.mkdir(mode=0o700)
        with socket.socket(socket.AF_UNIX) as native:
            native.bind(str(physical))
            physical.chmod(0o600)
            for wrong in (other, Path(os.path.relpath(physical, alias.parent))):
                alias.symlink_to(wrong)
                verify(reg, binding, None)
                alias.unlink()
            alias.symlink_to(physical)
            verify(reg, binding, physical)
            for file, bad, good in (
                (physical.parent, 0o750, 0o700),
                (physical, 0o640, 0o600),
                (alias.parent, 0o702, 0o700),
            ):
                file.chmod(bad)
                verify(reg, binding, None)
                file.chmod(good)
            verify(reg, binding, physical)
        physical.unlink()
        physical.touch(mode=0o600)
        verify(reg, binding, None)
    print("PASS Python private canonical and late-native alias permissions", flush=True)
