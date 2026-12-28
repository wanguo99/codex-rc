"""Real H079. FE_H079_STRICT_ATTEMPT=1 also requires a 12 s HTTP timer.

Compare the caller deadline and the actual request timer. No real SSH targets.
"""

from ssh_fixture import paired, success


async def verify(reader, hosts, before, mode):
    (host,) = hosts
    (record,) = before
    after = success(await reader.get("targets/" + record["targetId"] + "/status"))
    assert after["state"] == "online" and after["connectionEpoch"] == record["connectionEpoch"]
    assert host.auth == [(host.login, "password")]


if __name__ == "__main__":
    paired("status_deadline_pair.mjs", verify)
