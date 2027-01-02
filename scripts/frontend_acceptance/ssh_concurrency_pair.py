"""Check stale edits and stale disconnects with two devices of one temporary owner."""

from ssh_fixture import paired, success


async def verify(reader, hosts, before, mode):
    (host,) = hosts
    (first,) = before
    (item,) = success(await reader.get("targets"))["items"]
    assert item["id"] == first["targetId"] and item["label"] == "peer-update"
    after = success(await reader.get("targets/" + item["id"] + "/status"))
    assert after["state"] == "online" and after["connectionEpoch"] != first["connectionEpoch"]
    assert after["binding"]["hostFingerprint"] == host.key.get_fingerprint()
    assert not after["manuallyDisconnected"] and host.auth == [(host.login, "password")] * 2


if __name__ == "__main__":
    paired("ssh_concurrency_pair.mjs", verify)
