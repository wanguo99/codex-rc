"""Pair direct enrollment and list navigation with two pinned loopback targets."""

from rust_fixture import success
from ssh_fixture import paired


async def verify(reader, hosts, before, mode):
    assert not before
    rows = success(await reader.get("targets"))["items"]
    assert len(rows) == len(hosts)
    for host in hosts:
        row = next(item for item in rows if item["label"] == host.title)
        status = success(await reader.get("targets/" + row["id"] + "/status"))
        binding = status["binding"]
        assert status["state"] == "online" and status["connectionEpoch"]
        assert binding["address"] == "127.0.0.1" and binding["port"] == host.port
        assert binding["hostFingerprint"] == host.key.get_fingerprint()
        assert host.auth == [(host.login, "password")] and host.paths


if __name__ == "__main__":
    paired("pinned_registration_pair.mjs", verify, labels=("alpha", "beta"), seed=False, password=True)
