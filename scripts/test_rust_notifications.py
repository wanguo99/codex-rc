"""Per-device settings in temporary services. No external notification is sent."""

import asyncio, base64
from contextlib import closing
import sqlite3
from cryptography.hazmat.primitives.asymmetric import ec
from codex_rc.server.notifications import encode, public
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import Catalog, main


async def verify(t, peer, other):
    c, path = t.client, "notifications"
    (db,) = t.host.root.glob("*/central.sqlite3")

    def rows(table):
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            return conn.execute("SELECT * FROM " + table).fetchall()

    check(not rows("central_push_key"), "eager key")
    check(success(await c.post(path + "/test")) == dict(channel="failed"), "absent channels")
    check((await c.get(path + "/open/absent")).status_code == 404, "unissued ticket")
    a, b = map(success, await asyncio.gather(c.get(path), peer.get(path)))
    check(a == b == dict(publicKey=a["publicKey"], enabled=False, bark=False), "initial")
    ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), base64.urlsafe_b64decode(a["publicKey"] + "=")
    )
    check(len(rows("central_push_key")) == 1, "key race")
    ep = "https://web.push.apple.com/fixture"
    keys = dict(auth=encode(b"a" * 16), p256dh=public(ec.generate_private_key(ec.SECP256R1())))
    sub = dict(endpoint=ep, keys=keys)
    web = dict(subscription=sub)
    bark = dict(barkKey="isolated-fixture")
    for bad in (
        {},
        web | bark,
        dict(x=None),
        dict(barkKey="short"),
        dict(subscription=dict(sub, keys=dict(keys, p256dh=encode(b"\x04" + bytes(64))))),
        dict(subscription=dict(sub, endpoint=ep.replace("apple.com", "apple.com:443"))),
    ):
        check((await c.put(path, json=bad)).status_code == 422, "bad input")
    check(
        (await c.put(path, json=web, headers={"Origin": "https://invalid.test"})).status_code == 403, "origin"
    )
    check(not rows("central_push_subscriptions"), "invalid write")
    check(success(await c.put(path, json=web)) == dict(a, enabled=True), "web")
    check(success(await c.put(path, json=bark)) == dict(a, enabled=True, bark=True), "merge")
    for client in (peer, other):
        check(
            success(await client.get(path)) == a and (await client.put(path, json=web)).status_code == 409,
            "collision",
        )
    check(all(s not in str(rows("central_push_subscriptions")) for s in (ep, bark["barkKey"])), "plaintext")
    check(success(await c.put(path, json={"subscription": None})) == dict(a, bark=True), "one clear")
    check(
        success(await c.put(path, json={"barkKey": None})) == a and not rows("central_push_subscriptions"),
        "empty row",
    )
    check(success(await peer.put(path, json=web)) == dict(a, enabled=True), "rebind")
    success(await peer.post("auth/logout"))
    check(not rows("central_push_subscriptions"), "revocation")


if __name__ == "__main__":
    main(Catalog, verify)
