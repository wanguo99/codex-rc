"""F07-003. Authorized status snapshots are pure reads throughout verification."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, MACOS, login, success
from test_rust_accounts import USERS, rotate
from test_rust_device_switch import closed
from test_rust_online import OnlineHost


async def exercise(db, admin, owner, host, other):
    current = success(await owner.post(ENROLL, json=host.enrollment(False)))
    second = success(await owner.post(ENROLL, json=other.enrollment(True)))
    target = current["targetId"]
    base = "targets/" + target
    key = host.key.export_public_key().decode().strip()
    verified = current["lastVerifiedAt"]
    check(verified > 0 and current["state"] == "online", "verified on first enrollment")
    check(current["binding"]["hostFingerprint"] == host.key.get_fingerprint(), "calculated fingerprint")
    binding = current["binding"]
    check(
        binding["port"] == host.port
        and binding["address"] == "127.0.0.1"
        and binding["linuxUser"] == host.login
        and binding["targetId"] == target
        and binding["sshPlatform"] == ("macos" if MACOS else "linux"),
        "binding identity",
    )

    async def read():
        reply = await owner.get(base + "/status")
        check(
            key not in reply.text and host.password not in reply.text and other.password not in reply.text,
            "sensitive fields",
        )
        data = success(reply)
        check(
            data["binding"] == binding
            and data["targetId"] == target
            and data["recoveryPolicy"] == "legacy"
            and data["recoveryRevision"] == 0,
            "fixed identity and policy",
        )
        return data

    async def polls():
        before = (
            len(host.auth),
            len(other.auth),
            db.execute("SELECT COUNT(*) FROM connection_attempts").fetchone(),
        )
        data = await read()
        for _ in range(3):
            check(data == await read(), "same snapshot")
            foreign = await admin.get(base + "/status")
            check(
                foreign.status_code == 404
                and target not in foreign.text
                and binding["hostFingerprint"] not in foreign.text,
                "private target",
            )
        check(
            before
            == (
                len(host.auth),
                len(other.auth),
                db.execute("SELECT COUNT(*) FROM connection_attempts").fetchone(),
            ),
            "no dial or mutation",
        )
        stable = success(await owner.get("targets/" + second["targetId"] + "/status"))
        check(
            all(
                stable[k] == second[k]
                for k in ("binding", "state", "operationId", "connectionEpoch", "lastVerifiedAt")
            ),
            "peer unaffected",
        )
        return data

    data = await polls()
    check(
        data["state"] == "online"
        and data["connectionEpoch"] == current["connectionEpoch"]
        and data["operationId"] == current["operationId"]
        and data["errorCode"] is None,
        "online snapshot",
    )
    success(await owner.post(base + "/disconnect", json={"connectionEpoch": data["connectionEpoch"]}))
    await closed(host)
    data = await polls()
    check(
        data["state"] == "offline"
        and data["manuallyDisconnected"]
        and data["lastVerifiedAt"] == verified
        and data["connectionEpoch"] is None
        and data["errorCode"] is None,
        "manual stop",
    )

    async def begin(credential):
        response = await owner.post(base + "/connect", json=credential)
        view = success(response)
        check(
            response.status_code == 202
            and view["state"] == "connecting"
            and view["operationId"] == credential["operationId"]
            and view["connectionEpoch"]
            and view.get("progress") is None,
            "new admission",
        )
        return view

    async def settled():
        async with asyncio.timeout(6):
            while (await read())["state"] == "connecting":
                await asyncio.sleep(0.04)
        return await polls()

    wrong = host.enrollment(False)["credential"] | {"password": secrets.token_urlsafe(24)}
    await begin(wrong)
    failed = await settled()
    check(
        failed["state"] == "failed"
        and failed["errorCode"] == "ssh_authentication"
        and failed["operationId"] == wrong["operationId"]
        and failed["lastVerifiedAt"] == verified
        and not failed["manuallyDisconnected"]
        and failed["connectionEpoch"] is None,
        "terminal failure",
    )
    await closed(host)
    host.block = "initialize"
    pending = await begin(host.enrollment(False)["credential"])
    try:
        await host.wait(1)
        data = await polls()
        check(
            data["progress"] == "checking"
            and data["state"] == "connecting"
            and data["errorCode"] is None
            and data["connectionEpoch"] == pending["connectionEpoch"]
            and data["lastVerifiedAt"] == verified,
            "checking",
        )
    finally:
        host.block = None
        await host.release()
    ready = await settled()
    check(
        ready["state"] == "online"
        and ready["lastVerifiedAt"] > verified
        and ready["connectionEpoch"] == pending["connectionEpoch"]
        and ready.get("progress") is None
        and ready["operationId"] == pending["operationId"],
        "published",
    )
    # A verified transport loss has its own cancellable waiting epoch.
    other_base = "targets/" + second["targetId"]
    (primary,) = other.sockets - other.history
    await primary.close()
    async with asyncio.timeout(2.5):
        while True:
            waiting = success(await owner.get(other_base + "/status"))
            if waiting.get("progress") == "waiting":
                break
            await asyncio.sleep(0.04)
    check(
        waiting["state"] == "connecting"
        and waiting["connectionEpoch"]
        and waiting["connectionEpoch"] != second["connectionEpoch"]
        and waiting["lastVerifiedAt"] == second["lastVerifiedAt"]
        and waiting["errorCode"] == "codex_connection_lost",
        "verified loss",
    )
    count = len(other.auth)
    for _ in range(3):
        check(success(await owner.get(other_base + "/status")) == waiting, "stable backoff")
        check(await read() == ready, "independent ready target")
    stop = {"connectionEpoch": waiting["connectionEpoch"]}
    stopped = success(await owner.post(other_base + "/disconnect", json=stop))
    stale = await owner.post(other_base + "/disconnect", json=stop)
    check(stale.status_code == 409, "stale epoch")
    check(success(await owner.post(other_base + "/disconnect", json={})) == stopped, "idempotent stop")
    await asyncio.sleep(3.25)
    manual = success(await owner.get(other_base + "/status"))
    check(
        manual["state"] == "offline"
        and manual["manuallyDisconnected"]
        and manual["connectionEpoch"] is None
        and len(other.auth) == count,
        "backoff cancelled",
    )
    check(not host.responses and not other.responses and not host.calls("turn/start"), "no native action")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with OnlineHost(root / "one").listen() as host, OnlineHost(root / "two").listen() as other:
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in (host, other)))
        pins.chmod(0o600)
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                initial = secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": initial}))
                async with login(url, cert.parent, initial, "worker") as member:
                    await rotate(member, initial, secrets.token_urlsafe(24))
                    await exercise(db, admin, member, host, other)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "status on two targets, identity, manual, credential refusal, pending, online, waiting and cancellation",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
