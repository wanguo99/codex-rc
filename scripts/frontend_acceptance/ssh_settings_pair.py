"""Modify and remove only a fresh synthetic target owned by this process."""

from ssh_fixture import paired, success


async def offline(reader, hosts, before, mode):
    (state,) = before
    path = "targets/" + state["targetId"]
    result = success(
        await reader.post(path + "/disconnect", json={"connectionEpoch": state["connectionEpoch"]})
    )
    assert result["manuallyDisconnected"] and result["state"] == "offline"


async def verify(reader, hosts, before, mode):
    (state,) = before
    (host,) = hosts
    path = "targets/" + state["targetId"]
    assert not success(await reader.get("targets"))["items"]
    for suffix in ("/status", "/credentials"):
        assert (await reader.get(path + suffix)).status_code in (403, 404)
    # The reconnect with no credential must not reach SSH.
    assert host.auth == [(host.login, "password")]


if __name__ == "__main__":
    paired("ssh_settings_pair.mjs", verify, prepare=offline)
