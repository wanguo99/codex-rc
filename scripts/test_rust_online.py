"""P0-05B F04-010/014. Revalidate in-flight requests on two disposable SSH targets."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile

from websockets.exceptions import ConnectionClosed

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success
from test_rust_accounts import USERS, rotate
from test_rust_shared_reads import Host, blocked


class OnlineHost(Host):
    def __init__(self, root):
        super().__init__(root)
        self.sockets = set()

    async def handle(self, ws):
        self.sockets.add(ws)
        try:
            await super().handle(ws)
        finally:
            self.sockets.discard(ws)

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("archived"):
            check(params["currentAccountOnly"] and params["useStateDbOnly"], "private archive")
            return {"data": [self.meta(SAVED)]}
        return await super().rpc(ws, method, params)

    async def change_account(self):
        # Python may be using a separate history channel. Only its synchronized
        # primary channel receives the native account transition.
        (primary,) = self.sockets - self.history
        self.account = "changed"
        await primary.send(json.dumps({"method": "account/updated", "params": {}}))


def transcript(target):
    return f"targets/{target}/threads/{ACTIVE}/transcript"


def refused(response, statuses, host):
    check(response.status_code in statuses, ("unexpected denial", response.status_code))
    check("x-rc-stub" not in response.headers, "placeholder")
    check(host.private not in response.text, "private native data")
    check(not {"turns", "threads", "items", "nextCursor"} & response.json().keys(), "late read")


def group_ids(response):
    groups = success(response)["items"]
    for group in groups:
        page = group["page"]
        check(group["available"] and page["targetId"] == group["targetId"], "target page")
        check([row["id"] for row in page["threads"]] == [ACTIVE], "catalog membership")
        check(page["epoch"] and page["nextCursor"], "epoch and cursor")
    return [group["targetId"] for group in groups]


async def boundaries(admin, owner, peer, target, host):
    before = len(host.calls("thread/items/list"))
    other = {"X-RC-Device": peer.headers["X-RC-Device"]}
    for route in (f"targets/{target}/threads", transcript(target)):
        refused(await owner.get(route, headers=other), {401}, host)
        refused(await admin.get(route), {404}, host)
    refused(await owner.get("threads", headers=other), {401}, host)
    check(group_ids(await admin.get("threads")) == [], "administrator borrowed a target")
    check(len(host.calls("thread/items/list")) == before, "unauthorized native read")


async def device_revoked(db, owner, peer, target, hosts):
    host, slow = hosts
    route = transcript(target["targetId"])
    async with blocked(host, "thread/items/list", 1) as read, blocked(slow, "catalog", 1) as group:
        old = read(owner, route)
        groups = group(owner, "threads", {"search": "match"})
        await asyncio.gather(host.wait(1), slow.wait(1))
        device = peer.headers["X-RC-Device"]
        db.execute("UPDATE devices SET last_seen=0 WHERE id=?", (device,))
        db.commit()
        other = read(peer, route)
        async with asyncio.timeout(3):
            while not db.execute("SELECT last_seen FROM devices WHERE id=?", (device,)).fetchone()[0]:
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.1)
        check(len(host.held) == 1 and not old.done() and not other.done(), "shared page")
        # Revoke the *first* reader and originating SSH device. The surviving
        # reader must not inherit its authorization or lose the common channel.
        retired = owner.headers["X-RC-Device"]
        check(device != retired, "separate sessions")
        with db:
            check(
                db.execute("UPDATE devices SET revoked_at=unixepoch() WHERE id=?", (retired,)).rowcount == 1,
                "revoked",
            )
            db.execute("DELETE FROM web_sessions WHERE device_id=?", (retired,))
        await asyncio.gather(host.release(), slow.release())
        refused(await old, {401, 403}, host)
        refused(await groups, {401, 403}, slow)
        valid = success(await other)
        check(valid["turns"][0]["items"][0]["text"] == host.private + ACTIVE, "peer response")
        check(valid["epoch"] == target["connectionEpoch"], "peer connection replaced")
    refused(await owner.get(route), {401}, host)
    check(success(await peer.get(route))["epoch"] == target["connectionEpoch"], "peer no longer online")


async def aggregate(peer, targets, hosts):
    ids = [t["targetId"] for t in targets]
    query = {"search": "  match "}
    response = await peer.get("threads", params=query)
    check(group_ids(response) == ids, "label order")
    cursor = response.json()["items"][0]["page"]["nextCursor"]
    older = success(await peer.get(f"targets/{ids[0]}/threads", params=dict(query, cursor=cursor)))
    check([item["id"] for item in older["threads"]] == [SAVED], "aggregate cursor")
    refused(await peer.get(f"targets/{ids[1]}/threads", params=dict(query, cursor=cursor)), {409}, hosts[1])
    for host in hosts:
        check(any(p.get("searchTerm") == "match" for p in host.calls("thread/list")), "search normalization")
    check((await peer.get("threads", params={"search": "界" * 161})).status_code == 422, "search bound")
    archived = await peer.get("threads", params={"archived": "true"})
    check("x-rc-stub" not in archived.headers, "archive placeholder")
    groups = success(archived)["items"]
    check([g["targetId"] for g in groups] == ids, "archive order")
    for g in groups:
        check(g["available"] and not g["page"]["loadedIds"], "archive is passive")
        check([row["id"] for row in g["page"]["threads"]] == [SAVED], "independent archive")
    async with blocked(hosts[0], "catalog", 1) as read:
        task = read(peer, "threads", query)
        await hosts[0].wait(1)
        await hosts[0].release(fail=True)
        failed, healthy = success(await task)["items"]
        check(
            failed["targetId"] == ids[0] and not failed["available"] and failed["page"] is None,
            "failed group",
        )
        check(healthy["targetId"] == ids[1] and healthy["available"], "unaffected group")


async def approval_revoked(db, peer, targets, hosts):
    fast, slow = hosts
    target, survivor = [t["targetId"] for t in targets]
    # Both requests start before revocation. The fast group completes its
    # native read first while a slow peer holds the aggregate response open.
    fast.block = "catalog"
    async with blocked(slow, "catalog", 1) as read:
        groups = read(peer, "threads", {"search": "match"})
        await asyncio.gather(fast.wait(1), slow.wait(1))
        await fast.release()
        fast.block = None
        async with blocked(fast, "thread/items/list", 1) as detail:
            page = detail(peer, transcript(target))
            await fast.wait(1)
            check(not groups.done() and not page.done(), "expected two in-flight reads")
            with db:
                check(
                    db.execute("UPDATE approved_bindings SET enabled=0 WHERE target_id=?", (target,)).rowcount
                    == 1,
                    "approval",
                )
                db.execute("UPDATE targets SET status='disabled' WHERE id=?", (target,))
            await fast.release()
            refused(await page, {404}, fast)
        await slow.release()
        response = await groups
        check(group_ids(response) == [survivor] and target not in response.text, "stale aggregate")
    refused(await peer.get(f"targets/{target}/threads"), {404}, fast)
    check(group_ids(await peer.get("threads", params={"search": "match"})) == [survivor], "remaining grant")


async def account_changed(peer, host, target):
    async with blocked(host, "thread/items/list", 1) as read:
        page = read(peer, transcript(target))
        await host.wait(1)
        await host.change_account()
        async with asyncio.timeout(4):
            while success(await peer.get(f"targets/{target}/status"))["state"] == "online":
                await asyncio.sleep(0.02)
        try:
            await host.release()
        except ConnectionClosed:
            pass
        refused(await page, {409, 503}, host)
    check(not group_ids(await peer.get("threads")), "retired connection visible")


async def exercise(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with OnlineHost(root / "a").listen() as a, OnlineHost(root / "b").listen() as b:
        hosts = [a, b]
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            server as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
        ):
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                temporary, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": temporary}))
                async with login(url, cert.parent, temporary, "worker") as owner:
                    await rotate(owner, temporary, password)
                    async with login(url, cert.parent, password, "worker") as peer:
                        targets = []
                        for host, label in ((b, "Beta"), (a, "Alpha")):
                            body = host.enrollment(False) | {"label": label}
                            targets.insert(0, success(await owner.post(ENROLL, json=body)))
                        target = targets[0]["targetId"]
                        await boundaries(admin, owner, peer, target, a)
                        await device_revoked(db, owner, peer, targets[0], hosts)
                        async with blocked(a, "thread/items/list", 1) as read:
                            before = read(peer, transcript(target))
                            await a.wait(1)
                            success(
                                await peer.patch(
                                    f"targets/{target}",
                                    json={"expectedRevision": 1, "label": "Alpha renamed"},
                                )
                            )
                            await a.release()
                            check(
                                success(await before)["epoch"] == targets[0]["connectionEpoch"],
                                "rename replaced the active connection",
                            )
                        check(
                            success(await peer.get(transcript(target)))["epoch"]
                            == targets[0]["connectionEpoch"],
                            "label revision",
                        )
                        await aggregate(peer, targets, hosts)
                        await approval_revoked(db, peer, targets, hosts)
                        await account_changed(peer, b, targets[1]["targetId"])
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
            for host in hosts:
                check(not host.unexpected and len(host.auth) == 1, "unexpected connection or method")
                for method in ("thread/resume", "turn/start", "turn/steer", "turn/interrupt"):
                    check(not host.calls(method), f"unexpected {method}")
    print("PASS", "Rust" if binary else "Python", "F04-010/014 online readers and aggregate", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(exercise(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
