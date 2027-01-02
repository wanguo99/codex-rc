"""Verify six explicit connection forms against disposable, pinned SSH peers."""

from ssh_fixture import paired, success


async def offline(reader, hosts, before, mode):
    for host, state in zip(hosts, before, strict=True):
        path = "targets/" + state["targetId"]
        result = success(
            await reader.post(path + "/disconnect", json={"connectionEpoch": state["connectionEpoch"]})
        )
        assert result["manuallyDisconnected"] and result["state"] == "offline"
        host.revision = success(await reader.get(path + "/credentials"))["savedPassword"]["revision"]


async def verify(reader, hosts, before, mode):
    for host, state in zip(hosts, before, strict=True):
        path = "targets/" + state["targetId"]
        after = success(await reader.get(path + "/status"))
        assert after["state"] == "online" and not after["manuallyDisconnected"]
        assert after["connectionEpoch"] and after["connectionEpoch"] != state["connectionEpoch"]
        assert after["binding"]["hostFingerprint"] == host.key.get_fingerprint()
        assert after["binding"]["port"] == host.port
        saved = success(await reader.get(path + "/credentials"))
        assert saved["active"] is None and saved["candidate"] is None
        assert saved["savedPassword"]["revision"] == host.revision
        assert host.auth[0] == (host.login, "password")
        if host.title == "temporary":
            # A public-key probe and a signed message can both reach the callback.
            assert len(host.auth) >= 3 and set(host.auth[1:]) == {(host.login, "key")}
        else:
            assert host.auth == [(host.login, "password")] * 3


if __name__ == "__main__":
    paired(
        "ssh_forms_pair.mjs",
        verify,
        labels=("typed", "temporary", "saved"),
        prepare=offline,
        password="typed",
        key="temporary",
    )
