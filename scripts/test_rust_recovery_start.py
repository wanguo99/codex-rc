"""F07-023/024. Observe an independent WSS/login restore from a pre-restart browser session."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import json
import secrets
from time import monotonic
from uuid import uuid4

from rust_diff import check
from rust_fixture import ACTIVE, login, success, workbench
from rust_recovery_fixture import main, targets
from test_rust_accounts import USERS, rotate


async def workspace(owner, url, cert):
    async with asyncio.timeout(4):
        async with workbench(owner, url, cert.parent, owner.headers["X-RC-Device"]) as ws:
            check(ws.subprotocol == "codex-rc-v2", "workbench negotiation")
            await ws.send(json.dumps({"type": "workbench.ping", "sequence": 1}))
            while True:
                event = json.loads(await ws.recv())
                if event["type"] == "workbench.pong" and event["sequence"] == 1:
                    break


@asynccontextmanager
async def restart(root, server, url, count, *, remember=True):
    """Keep real HTTPS clients and their device identities alive across a clean RC restart."""
    async with targets(root, count) as hosts, AsyncExitStack() as clients:
        with server() as (initial, cert, _):
            admin = await clients.enter_async_context(login(url, cert.parent, initial))
            password = secrets.token_urlsafe(24)
            await rotate(admin, initial, password)
            owners = [admin]
            for i, host in enumerate(hosts):
                if i and i % 4 == 0:
                    username = f"worker{i}"
                    temp = secrets.token_urlsafe(24)
                    success(await admin.post(USERS, json=dict(username=username, password=temp)))
                    member = await clients.enter_async_context(login(url, cert.parent, temp, username))
                    await rotate(member, temp, secrets.token_urlsafe(24))
                    owners.append(member)
                host.owner = owners[-1]
                await host.enroll(host.owner, remember=remember)
                host.prefs = host.base + "/preferences"
                host.view = success(await host.owner.get(host.prefs))
        with server() as (_, cert, _):
            started = monotonic()
            for owner in owners:
                view = success(await owner.get("auth/session"))
                check(view["deviceId"] == owner.headers["X-RC-Device"], "pre-restart device")
            check(all(len(host.auth) == 1 for host in hosts), "restored without login or WSS")
            yield hosts, password, cert, started


async def login_attempts(root, server, url):
    async with restart(root, server, url, 2) as (hosts, password, cert, _):
        # Change each disposable server's accepted value. The saved secrets are
        # unchanged. No password guessing or new input is involved.
        saved = [h.password for h in hosts]
        for host in hosts:
            host.password = secrets.token_urlsafe(24)
        async with login(url, cert.parent, password) as actor:
            for host in hosts:
                await host.auth.next()
                status = await host.wait_for(actor, "failed")
                check(status["errorCode"] == "ssh_authentication", "synthetic authentication refusal")
            for _ in range(2):
                await workspace(actor, url, cert)
                success(await actor.get("targets"))
                await asyncio.sleep(0.25)
            check(all(len(h.auth) == 2 for h in hosts), "same device reattempted a failed login")
            for host, value in zip(hosts, saved, strict=True):
                host.password = value
            await workspace(hosts[0].owner, url, cert)
            await asyncio.sleep(0.25)
            check(all(len(h.auth) == 2 for h in hosts), "older device reattempted a later failure")
            manual, automatic = hosts
            await manual.explicit(actor)
            check(len(manual.auth) == 3, "explicit reconnect after rejection")
            async with login(url, cert.parent, password) as fresh:
                check(fresh.headers["X-RC-Device"] != actor.headers["X-RC-Device"], "fresh device")
                try:
                    await automatic.auth.next()
                except TimeoutError:
                    raise AssertionError("fresh login did not retry a previous device's rejection") from None
                await automatic.online(fresh)
                await workspace(fresh, url, cert)
                await workspace(actor, url, cert)
            check(all(len(host.auth) == 3 for host in hosts), "new login must try once and reuse online")


async def fast(response, expected):
    async with asyncio.timeout(1):
        result = await response
    check(result.status_code == expected, ("immediate response", result.status_code))


async def replacement(host):
    owner = host.owner
    await host.wait(1)
    epoch = (await host.status(owner))["connectionEpoch"]
    pending = asyncio.create_task(owner.get(host.prefs))
    try:
        await asyncio.sleep(0.15)
        check(not pending.done() and epoch, "old automatic epoch must be pending")
        success(await owner.post(host.base + "/disconnect", json={"connectionEpoch": epoch}))
        host.held.clear()  # The previous native channel is retired.
        manual = success(await owner.post(host.base + "/reconnect", json={"operationId": str(uuid4())}))
        check(manual["connectionEpoch"] != epoch, "replacement epoch")
        await host.wait(1)
        await fast(owner.get(host.prefs), 409)
        host.block = None
        await host.release()
        await host.online(owner)
        check((await pending).status_code == 409 and len(host.auth) == 3, "GET followed replacement")
    finally:
        await asyncio.gather(pending, return_exceptions=True)


async def preference_startup(root, server, url):
    async with restart(root, server, url, 2) as (hosts, _, cert, _):
        host, other = hosts
        owner = host.owner
        view = host.view
        host.block = other.block = "initialize"
        first = asyncio.create_task(owner.get(host.prefs))
        pending = [first]
        try:
            await asyncio.sleep(0.18)
            check(not first.done() and len(host.auth) == 1, "ordinary GET must wait without dialing")
            await workspace(owner, url, cert)
            await host.wait(1)
            verifying = asyncio.create_task(owner.get(host.prefs))
            pending.append(verifying)
            body = dict(
                connectionEpoch=view["epoch"], scope=view["scope"], revision=0, data={"pins": [ACTIVE]}
            )
            reading = host.base + f"/threads/{ACTIVE}/reading"
            await asyncio.gather(
                fast(owner.patch(host.prefs, json=body), 409),
                fast(owner.get(reading, params=dict(epoch=view["epoch"], scope=view["scope"])), 409),
            )
            check(not first.done() and not verifying.done(), "verification pending")
            host.block = None
            await host.release()
            await host.online(owner)
            for response in await asyncio.gather(first, verifying):
                result = success(response)
                check(
                    result["epoch"] == host.epoch
                    and result["scope"] == view["scope"]
                    and result["revision"] == view["revision"],
                    "preference read missed the published automatic epoch",
                )
            check(len(host.auth) == 2, "WSS must be the sole restore trigger")
            await replacement(other)
        finally:
            host.block = None
            if host.held:
                await host.release()
            await asyncio.gather(*pending, return_exceptions=True)


async def preference_limits(root, server, url):
    async with restart(root, server, url, 9, remember=False) as (hosts, _, _, started):

        async def offline(host):
            before = monotonic()
            result = await host.owner.get(host.prefs)
            elapsed = monotonic() - before
            check(result.status_code == 409 and "仍在连接" in result.json()["detail"], "bounded timeout")
            check(1.42 < elapsed < 2.6, ("startup delay", elapsed))

        pending = []
        try:
            for host in hosts[:-1]:
                pending.extend(asyncio.create_task(offline(host)) for _ in range(4))
                if host is hosts[0]:
                    await asyncio.sleep(0.14)
                    await fast(host.owner.get(host.prefs), 409)
                    await fast(hosts[-1].owner.get(host.prefs), 404)
            await asyncio.sleep(0.25)
            await fast(hosts[-1].owner.get(hosts[-1].prefs), 409)
            check(not any(t.done() for t in pending), "expected 32 pending GETs")
            await asyncio.gather(*pending)
            await offline(hosts[-1])
            await asyncio.sleep(max(0, started + 15.2 - monotonic()))
            await fast(hosts[-1].owner.get(hosts[-1].prefs), 409)
            check(all(len(h.auth) == 1 for h in hosts), "preference GET initiated restoration")
        finally:
            await asyncio.gather(*pending, return_exceptions=True)


if __name__ == "__main__":
    main(__doc__, {"login": login_attempts, "startup": preference_startup, "limits": preference_limits})
