"""Pair detail reads with a manually disconnected test fixture, never a live target."""

from ssh_fixture import paired, success


async def prepare(reader, hosts, before, mode):
    (state,) = before
    (host,) = hosts
    path = "targets/" + state["targetId"]
    offline = success(
        await reader.post(path + "/disconnect", json={"connectionEpoch": state["connectionEpoch"]})
    )
    assert offline["manuallyDisconnected"]
    host.revision = success(await reader.get(path + "/credentials"))["savedPassword"]["revision"]


async def verify(reader, hosts, before, mode):
    (state,) = before
    (host,) = hosts
    path = "targets/" + state["targetId"]
    after = success(await reader.get(path + "/status"))
    assert after["manuallyDisconnected"] and after["state"] == "offline"
    assert success(await reader.get(path + "/credentials"))["savedPassword"]["revision"] == host.revision
    assert host.auth == [(host.login, "password")]


if __name__ == "__main__":
    paired("ssh_status_pair.mjs", verify, prepare=prepare)
