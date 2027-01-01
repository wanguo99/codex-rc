"""INT-037. Same-epoch first login and actual account replacement on isolated SSH."""

import argparse
import asyncio
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile

from rust_contract import finish
from rust_diff import check, private_environment
from rust_fixture import eventually, success, workbench
from test_rust_capabilities import run
from test_rust_credential_setup import connect, disconnect, online
from test_rust_native_identity import event
from test_rust_order import version
from test_rust_preferences import Directory


class Login(Directory):
    replace_after_read = None

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("includedThreadIds") and "useStateDbOnly" not in params:
            # Resume admission consults the live catalog. Keep the separate
            # state-only preference checks in Directory intact.
            check(params["currentAccountOnly"] and not params["archived"], "resume scope")
            check(params["includedThreadIds"] == self.threads[:1], "resume thread")
            return dict(data=[self.meta(self.threads[0])])
        if method == "account/read":
            check(params == {"refreshToken": False}, "no native token refresh")
            if self.account is None:
                return {"account": None, "requiresOpenaiAuth": True}
            if self.account == "unavailable":
                return {"requiresOpenaiAuth": True}
        value = await super().rpc(ws, method, params)
        if method == "account/read" and self.replace_after_read is not None:
            self.account = self.replace_after_read
            self.replace_after_read = None
        return value


async def exercise(t, peer, outsider):
    h, c = t.host, t.client
    path = t.base + "/preferences"
    status = t.base + "/status"
    a, b, pin = h.threads[:3]

    def sort(view):
        item = dict(**version(view), targetId=t.id, positions={a: 1, b: 0})
        return c.patch("session-order", json=dict(pinned=False, targets=[item]))

    named = h.account
    first = success(await c.get(path))
    (ordered,) = success(await sort(first))
    saved = success(await c.patch(path, json=dict(**version(ordered), data=dict(pins=[pin]))))
    check(saved["revision"] == 2 and saved["manualRanks"] == {a: 1, b: 0}, "formal order stored")
    await t.switch(None)
    temporary = success(await peer.get(path))
    check(not temporary["writable"] and not temporary["scope"], "temporary scope")
    check(not temporary["data"]["pins"] and not temporary.get("manualRanks"), "no private data")
    check((await sort(saved | dict(epoch=t.epoch))).status_code == 409, "no temporary write")
    initial = success(await c.get(status))
    connections = len(h.auth)
    (cert,) = h.root.glob("*/tls.crt")

    async def confirmed():
        value = success(await c.get(path))
        return value if value["writable"] else None

    # Hold the actual account reply on the original RPC, then let the WSS
    # scanner prove the first login. Only the held reply is out of order.
    async with h.hold("account/read", [peer.get(t.base + "/account")]) as stale:
        h.pause = None
        h.account = named
        async with workbench(c, c.headers["Origin"], cert.parent, c.headers["X-RC-Device"]) as ws:
            formal = await eventually(confirmed, seconds=10)
            check(formal == saved | dict(epoch=t.epoch), "same epoch loads only server preferences")
            current = success(await c.get(status))
            check(
                current["connectionEpoch"] == t.epoch
                and current["operationId"] == initial["operationId"]
                and len(h.auth) == connections,
                "no reconnect",
            )
            async with asyncio.timeout(6):
                while True:
                    versions = (await event(ws, "targets.changed"))["targets"]
                    if t.id in versions and versions[t.id]["preferencesRevision"] > 0:
                        check(versions[t.id]["epoch"] == t.epoch, "WSS same-epoch preference refresh")
                        break
            check(ws.close_code is None, "workbench still open")
    check(stale[0].result().status_code == 409, "late temporary response refused")
    check(success(await peer.get(t.base + "/account"))["type"] == "chatgpt", "new account view")
    check((await outsider.get(path)).status_code in (403, 404), "owner isolation")

    h.account = "unavailable"
    check((await sort(formal)).status_code == 409, "unknown account refuses order")
    h.account = named
    check(success(await peer.get(path)) == formal, "unknown identity cannot mutate preferences")

    # A named login announcement is only a reason to recheck account/read.
    # Exercise the preference-read path without a workbench subscription.
    await disconnect(c, t.base, h, current)
    h.account = None
    await connect(c, t.base, h.enrollment(remember=True)["credential"])
    confirmed_link = await online(c, t.base)
    t.epoch = confirmed_link["connectionEpoch"]

    def proof(identity):
        with closing(
            sqlite3.connect((cert.parent / "central.sqlite3").as_uri() + "?mode=ro", uri=True)
        ) as db:
            row = db.execute(
                """SELECT b.id,r.binding_digest,r.operation_id,p.revision,r.password_revision
                FROM target_recovery r JOIN approved_bindings b USING(target_id)
                JOIN target_passwords p USING(target_id)
                WHERE r.target_id=? AND r.policy='legacy'""",
                (t.id,),
            ).fetchone()
        check(row and row[2] == confirmed_link["operationId"] and row[3] == row[4], "unchanged grant")
        value = sha256(json.dumps([row[0], identity]).encode()).hexdigest()
        check(row[1] == value, "verified recovery scope")
        return row[2:]

    check(not success(await peer.get(path))["writable"], "second temporary connection")
    grant = proof("none")
    h.account = named
    notice = {"method": "account/updated", "params": {"authMode": "chatgpt"}}
    await h.broadcast(notice)
    formal = await eventually(confirmed)
    check(formal == saved | dict(epoch=t.epoch), "announced first login")
    check(proof([named, "team"]) == grant, "complete only the existing verified grant")
    h.account = "other"
    await h.broadcast(notice)

    async def retired():
        view = success(await c.get(status))
        return view if view["state"] == "failed" else None

    final = await eventually(retired)
    check(not final["connectionEpoch"] and final["errorCode"] == "codex_account_changed", "real switch")

    # An announcement can precede account/read. Never write as the temporary
    # account in that window or accept A followed by two matching B replies.
    h.account = None
    await connect(c, t.base, h.enrollment(remember=False)["credential"])
    t.epoch = (await online(c, t.base))["connectionEpoch"]
    check(not success(await peer.get(path))["writable"], "temporary before conflicting login")
    # The request has already passed account/read and is checking the
    # native catalog. Send the notice before releasing the reply.
    async with h.hold("thread/list", [t.resume(0, t.body())]) as active:
        h.pause = None
        await h.broadcast(notice)
    prior = active[0].result()
    check(
        prior.status_code == 404
        and prior.json()["code"] == "HTTP_404"
        and prior.json()["phase"] == "unverified"
        and prior.json()["nextAction"] == "reconcile",
        ("in-flight login", prior.status_code, prior.json().get("code"), prior.json().get("state")),
    )
    check(not h.calls("thread/resume"), "notice blocks the pending dispatch")
    refused = await t.resume(0, t.body())
    check(refused.status_code == 409 and not h.calls("thread/resume"), "pending login refuses writes")
    h.account = "first"
    h.replace_after_read = "second"
    response = await peer.get(path)
    check(response.status_code == 409 and h.replace_after_read is None, "conflicting first login")
    final = await eventually(retired)
    check(not final["connectionEpoch"] and final["errorCode"] == "codex_account_changed", "A/B/B")
    check(not h.calls("thread/resume") and not h.calls("turn/start") and not h.unexpected, "no writes")


async def temporary(t):
    await t.switch(None)

    async def settled():
        active = success(await t.client.get(t.base + "/active-threads"))
        return active["epoch"] == t.epoch and active["loadedComplete"]

    await eventually(settled)


async def scan_notice(t, peer, _outsider):
    h = t.host
    named = h.account
    await temporary(t)
    h.loaded.add(h.threads[0])
    async with h.hold("thread/read", [t.client.post(t.base + "/scan")]) as scans:
        h.pause = None
        await h.broadcast({"method": "account/updated", "params": {"authMode": "chatgpt"}})
    check(not h.calls("thread/resume"), "no temporary attachment")
    check(scans[0].result().status_code == 409, "scan interrupted")
    h.account = named
    formal = success(await peer.get(t.base + "/preferences"))
    check(formal["writable"] and formal["epoch"] == t.epoch, "scan reused the same connection")
    success(await t.client.post(t.base + "/scan"))
    check(len(h.calls("thread/resume")) == 1, "one confirmed attachment")


async def late_notice(t, peer, _outsider):
    h = t.host
    named = h.account
    await temporary(t)
    h.account = named
    async with h.hold("thread/list", [peer.get(t.base + "/preferences")]) as reads:
        h.pause = None
        await h.broadcast({"method": "account/updated", "params": {"authMode": "chatgpt"}})
    formal = success(reads[0].result())
    check(formal["writable"] and formal["epoch"] == t.epoch, "first notification during proof")


async def withdrawn(t, peer, _outsider):
    h = t.host
    await temporary(t)
    h.account = "candidate"
    path = t.base + "/account"
    check((await peer.get(path)).status_code == 409, "candidate requires confirmation")
    h.account = None
    check((await peer.get(path)).status_code == 409, "candidate withdrawn before confirmation")

    async def retired():
        view = success(await t.client.get(t.base + "/status"))
        return view if view["state"] == "failed" else None

    final = await eventually(retired)
    check(not final["connectionEpoch"] and final["errorCode"] == "codex_account_changed", "logout")
    check(not h.calls("thread/resume") and not h.calls("turn/start") and not h.unexpected, "no writes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for verify in (late_notice, scan_notice, withdrawn, exercise):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), args.binary.resolve(strict=True), args.dist, Login, verify))
    finish()
