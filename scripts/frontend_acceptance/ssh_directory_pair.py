"""The paired connection-directory error cases may not mutate the synthetic target."""

from ssh_fixture import paired, success


async def verify(reader, hosts, before, mode):
    (host,) = hosts
    (state,) = before
    live = success(await reader.get("targets/" + state["targetId"] + "/status"))
    assert live["state"] == "online" and live["connectionEpoch"] == state["connectionEpoch"]
    assert host.auth == [(host.login, "password")]


if __name__ == "__main__":
    paired("ssh_directory_pair.mjs", verify)
