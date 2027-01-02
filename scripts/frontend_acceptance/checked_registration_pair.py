"""Check pinned Linux discovery and retries against only two temporary loopback peers."""

from unittest.mock import patch

import asyncssh

import runtime_pair_targets
from ssh_fixture import paired, success


async def verify(reader, hosts, before, mode):
    items = success(await reader.get("targets"))["items"]
    assert len(items) == len(hosts) == 2
    for host in hosts:
        item = next(row for row in items if row["label"] == host.title)
        path = "targets/" + item["id"]
        status = success(await reader.get(path + "/status"))
        assert status["state"] == "online" and status["binding"]["port"] == host.port
        assert status["binding"]["hostFingerprint"] == host.key.get_fingerprint()
        assert not success(await reader.get(path + "/credentials"))["savedPassword"]
        assert host.auth == [(host.login, "password")] * (2 if host.title == "corrected" else 1)


def main():
    # A documentation-only Windows pin enables the platform check. No request
    # may use it. Both enrolled addresses must match the loopback fixtures.
    public = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()
    config = runtime_pair_targets.ServerConfig
    start = runtime_pair_targets.start

    def python_profile(*args, **kwargs):
        return config(*args, **kwargs, windows_ssh_hosts={("192.0.2.51", 22): public})

    def rust_profile(binary, profile):
        pin = profile.parent / "windows_hosts"
        pin.write_text("192.0.2.51 " + public + "\n")
        pin.chmod(0o600)
        with profile.open("a") as f:
            f.write("windows_ssh_known_hosts='windows_hosts'\n")
        return start(binary, profile)

    with (
        patch.object(runtime_pair_targets, "ServerConfig", python_profile),
        patch.object(runtime_pair_targets, "start", rust_profile),
    ):
        paired(
            "checked_registration_pair.mjs",
            verify,
            seed=False,
            password=True,
            labels=("corrected", "delayed"),
        )


if __name__ == "__main__":
    main()
