"""Bounded synthetic SSH targets and authenticated clients for the Rust soak."""

import asyncio
from collections import deque
from contextlib import asynccontextmanager, closing
import json
import secrets
import sqlite3
import ssl
from time import monotonic, time
from uuid import UUID

import httpx

from rust_contract import async_response
from rust_fixture import ACTIVE, login, success
from rust_recovery_fixture import Target
from rust_soak_evidence import require
from test_rust_accounts import USERS, rotate


class ControlWire:
    """Rust counts every application envelope, including replies on this socket only."""

    def __init__(self, ws):
        self.ws = ws
        self.sequence = 0

    def __aiter__(self):
        return self.ws.__aiter__()

    async def send(self, message):
        self.sequence += 1
        await self.ws.send(message)

    async def close(self):
        await self.ws.close()


class Host(Target):
    def __init__(self, root, index, threads):
        super().__init__(root)
        self.index = index
        self.account = f"synthetic-{index}"
        # Identical thread IDs across owners and targets expose wrong-scope reads.
        self.ids = [ACTIVE] + [str(UUID(int=i)) for i in range(1, threads)]
        self.saved = set(self.ids)
        self.frames = deque(maxlen=64)
        self.slow = 0
        self.delaying = False
        self.delays = 0
        self.mutations = 0

    async def handle(self, ws):
        wire = ControlWire(ws)
        try:
            await super().handle(wire)
        finally:
            self.history.discard(wire)

    async def rpc(self, ws, method, params):
        if method not in {
            "initialize",
            "account/read",
            "thread/list",
            "thread/read",
            "thread/loaded/list",
            "thread/turns/list",
            "thread/items/list",
        }:
            self.mutations += 1
            raise AssertionError("Unexpected native action")
        if method == "thread/list":
            require(params["currentAccountOnly"] and params["useStateDbOnly"], "Unscoped catalog")
            if params["archived"]:
                return {"data": []}
            if "includedThreadIds" not in params:
                if self.slow and params["sortKey"] == "recency_at":
                    self.delays += 1
                    self.delaying = True
                    try:
                        await asyncio.sleep(self.slow / 1000)
                    finally:
                        self.delaying = False
                start = int(params.get("cursor") or 0)
                end = min(start + params["limit"], len(self.ids))
                return dict(
                    data=[self.meta(t) | {"name": self.account} for t in self.ids[start:end]],
                    nextCursor=str(end) if end < len(self.ids) else None,
                )
        return await super().rpc(ws, method, params)

    async def pulse(self, ledger):
        (wire,) = self.sockets - self.history
        # Register both recipients before yielding to the network or another RPC.
        ledger.expect(self.target, self.epoch, wire.sequence + 1, monotonic())
        await wire.send(json.dumps({"method": "account/rateLimits/updated", "params": {}}))

    def clean(self):
        require(
            not self.mutations
            and not self.responses
            and not self.unexpected
            and set(self.commands) == {"/usr/bin/id -u"}
            and set(self.paths) == {self.expected_path},
            "Unexpected native mutation or transport",
        )


async def listen(stack, root, settings):
    hosts = []
    for i in range(settings["targets"]):
        host = Host(root / str(i), i, settings["metadata"] // settings["targets"])
        hosts.append(await stack.enter_async_context(host.listen()))
    pins = root / "known_hosts"
    pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
    pins.chmod(0o600)
    return hosts


@asynccontextmanager
async def remembered(url, state, name, password):
    # The ordinary fixture login expires after eight hours. Exercise the public
    # remember option, without extending any session or changing service clocks.
    tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
    async with httpx.AsyncClient(
        base_url=url + "/api/v2/",
        verify=tls,
        trust_env=False,
        timeout=15,
        event_hooks={"response": [async_response]},
    ) as client:
        version = success(await client.get("auth/session"))["loginVersion"]
        client.headers.update({"Origin": url, "X-RC-Login": version})
        success(await client.post("auth/login", json=dict(username=name, password=password, remember=True)))
        client.headers["X-RC-Device"] = success(await client.get("auth/session"))["deviceId"]
        yield client


async def provision(stack, url, db, initial, hosts, seconds):
    devices = []
    identities = []
    for i in range(len(hosts) // 2):
        name = f"reader{i}" if i else "admin"
        if i:
            initial = secrets.token_urlsafe(24)
            success(await devices[0].post(USERS, json=dict(username=name, password=initial)))
        actor = await stack.enter_async_context(login(url, db.parent, initial, name))
        password = secrets.token_urlsafe(24)
        await rotate(actor, initial, password)
        peer = await stack.enter_async_context(remembered(url, db.parent, name, password))
        devices.extend((actor, peer))
        identities.append((name, password))
        for host in hosts[2 * i : 2 * i + 2]:
            await host.enroll(actor)
            host.target = host.base.split("/")[1]
            host.owner = actor
            host.peer = peer
    ids = {c.headers["X-RC-Device"] for c in devices}
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        valid = dict(conn.execute("SELECT device_id, expires_at FROM web_sessions"))
        require(
            len(ids) == len(devices) and all(valid[i] > time() + seconds + 120 for i in ids),
            "Insufficient device lifetime",
        )
    return devices, identities


async def revoke(url, state, identity):
    name, password = identity
    async with login(url, state, password, name) as other:
        success(await other.get("targets"))
        cookies = httpx.Cookies(other.cookies)
        success(await other.post("auth/logout"))
        other.cookies = cookies
        require((await other.get("targets")).status_code == 401, "Retired device accepted")


async def write(host, old=None):
    path = host.base + "/preferences"
    current = success(await host.owner.get(path))
    require(current["epoch"] == host.epoch and current["writable"], "Invalid preference epoch")
    body = dict(
        revision=current["revision"],
        scope=current["scope"],
        connectionEpoch=host.epoch,
        data={"pins": [] if current["data"]["pins"] else [ACTIVE]},
    )
    if old is not None:
        stale = await host.owner.patch(path, json=body | {"connectionEpoch": old})
        require(stale.status_code == 409, "Accepted stale generation")
    start = monotonic()
    changed = success(await host.owner.patch(path, json=body))
    ms = (monotonic() - start) * 1000
    require(
        changed["revision"] == current["revision"] + 1
        and changed["data"]["pins"] == body["data"]["pins"]
        and changed == success(await host.peer.get(path)),
        "Write missing on second device",
    )
    return ms
