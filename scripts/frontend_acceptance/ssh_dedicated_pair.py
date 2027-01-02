"""Pair dedicated-credential actions with in-memory, explicitly synthetic SSH peers."""

from functools import wraps
from unittest.mock import patch

import asyncssh

from codex_rc.server.vault import CredentialVault
from ssh_fixture import paired, success


def main():
    generated = []
    issuer = {}

    def observe(operation):
        # Leave authorization, key generation, storage and response intact.
        # Only the ephemeral test peer learns the public verification key.
        @wraps(operation)
        def call(vault, identity, target, expected):
            result = operation(vault, identity, target, expected)
            assert target == issuer["target"] and result["hasPrivateKey"]
            key = asyncssh.import_public_key(result["publicKey"])
            assert key.get_fingerprint() == result["fingerprint"]
            issuer["peer"].client = key
            generated.append(result["fingerprint"])
            return result

        return call

    async def prepare(reader, hosts, before, mode):
        issuer.update(target=before[1]["targetId"], peer=hosts[1])
        for state in before:
            path = "targets/" + state["targetId"]
            offline = success(
                await reader.post(path + "/disconnect", json={"connectionEpoch": state["connectionEpoch"]})
            )
            assert offline["manuallyDisconnected"] and offline["state"] == "offline"
            saved = success(await reader.get(path + "/credentials"))["savedPassword"]
            assert success(
                await reader.delete(path + "/saved-password", params={"revision": saved["revision"]})
            )["accepted"]

    async def verify(reader, hosts, before, mode):
        for host, state in zip(hosts, before, strict=True):
            path = "targets/" + state["targetId"]
            keys = success(await reader.get(path + "/credentials"))
            status = success(await reader.get(path + "/status"))
            assert not keys["candidate"] and not keys["savedPassword"]
            if mode == "rust" or host.title == "catalog":
                assert status["state"] == "offline" and status["manuallyDisconnected"]
                assert host.auth == [(host.login, "password")]
                if mode == "rust":
                    assert not keys["active"] and not generated
                else:
                    assert keys["active"]["kind"] == "public_only" and not keys["active"]["hasPrivateKey"]
                    assert keys["active"]["fingerprint"] == host.client.get_fingerprint()
            else:
                assert status["state"] == "online" and status["connectionEpoch"] != state["connectionEpoch"]
                assert len(set(generated)) == len(generated) == 3
                assert keys["active"]["fingerprint"] == generated[-1] and keys["active"]["revision"] == 2
                assert host.auth[0] == (host.login, "password")
                assert len(host.auth) >= 4 and set(host.auth[1:]) == {(host.login, "key")}

    with (
        patch.object(CredentialVault, "generate", observe(CredentialVault.generate)),
        patch.object(CredentialVault, "prepare_rotation", observe(CredentialVault.prepare_rotation)),
    ):
        paired(
            "ssh_dedicated_pair.mjs",
            verify,
            labels=("catalog", "issuer"),
            prepare=prepare,
            public_key="catalog",
        )


if __name__ == "__main__":
    main()
