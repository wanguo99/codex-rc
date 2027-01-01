"""INT-100. Hold a synthetic H064 reply while changing one authorization or transport condition."""

import argparse
import asyncio
from contextlib import closing, suppress
from functools import partial
from pathlib import Path
import sqlite3
import tempfile

from websockets.exceptions import ConnectionClosed

from rust_contract import finish
from rust_diff import check, private_environment
from rust_fixture import success
from test_rust_accounts import USERS
from test_rust_capabilities import run
from test_rust_usage import Fixture, LIMITS, PRIVATE


def denied(response, *allowed):
    body = response.json()
    actual = response.status_code, body.get("code")
    check(actual in allowed, ("H064 refusal", actual, allowed))
    check(set(body) == {"detail", "code", "requestId"} and body["requestId"], "refusal envelope")
    check(PRIVATE not in response.text and "x-rc-stub" not in response.headers, "private quota")


async def check_scope(t, peer, admin, case):
    host, path = t.host, t.base + "/limits"
    identity = success(await peer.get("auth/session"))
    user, device = identity["user"]["id"], identity["deviceId"]
    check(device != t.client.headers["X-RC-Device"], "distinct devices")
    signed_out = (401, "AUTH_REQUIRED")
    unavailable = (503, "TARGET_READ_UNAVAILABLE")
    if case == "disable":
        success(await t.client.post("auth/logout"))
        denied(await t.client.get(path), signed_out)
        check(not host.calls(LIMITS), "signed out read")
    async with host.hold(LIMITS, [peer.get(path)]) as tasks:
        ws, frame = host.held.pop()
        check(not tasks[0].done() and len(host.calls(LIMITS)) == 1, "one pending quota read")
        if case == "disable":
            changed = success(await admin.patch(f"{USERS}/{user}", json={"enabled": False}))
            check(changed["enabled"] is False, "disabled before release")
        elif case == "logout":
            success(await peer.post("auth/logout"))
        elif case == "epoch":
            await t.switch(host.account)
        elif case == "transport":
            ws.transport.abort()
        else:
            # Only these Rust controls modify the disposable service's database.
            check(host.is_rust, "Rust fixture required")
            sql, key = {
                "expire": ("UPDATE web_sessions SET expires_at=0 WHERE device_id=?", device),
                "renew": ("UPDATE web_sessions SET issued_at=issued_at+1 WHERE device_id=?", device),
                "grant": ("UPDATE target_grants SET role='read' WHERE target_id=?", t.id),
            }[case]
            db = host.root / "state" / "central.sqlite3"
            with closing(sqlite3.connect(db.as_uri() + "?mode=rw", uri=True)) as conn, conn:
                check(conn.execute(sql, (key,)).rowcount == 1, "one fixture row changed")
        if case != "transport":
            with suppress(ConnectionClosed):
                await ws.send(frame)

    response = tasks[0].result()
    if case in ("disable", "logout", "expire"):
        # Keep the pinned Python difference explicit. Rust must prioritize loss of login.
        denied(response, signed_out if host.is_rust else unavailable)
        denied(await peer.get(path), signed_out)
        if case != "disable":
            check(success(await t.client.get(path))["available"], "other device retains access")
    else:
        check(success(await peer.get("auth/session")) == identity, "same authenticated device")
        if case == "grant":
            denied(response, (404, "HTTP_404"))
            denied(await peer.get(path), (404, "HTTP_404"))
        elif case == "renew":
            denied(response, (403, "HTTP_403"))
            check(success(await peer.get(path))["available"], "renewed session")
        else:
            denied(response, (409, "STALE_SCOPE"), unavailable)
            if case == "epoch":
                host.sample = 2
                items = success(await peer.get(path))["items"]
                check([item["id"] for item in items] == ["legacy"], "new epoch sample")
    count = len(host.calls(LIMITS))
    check(count == (2 if case == "epoch" else 1), (case, "quota reads", count))
    check(not host.responses and not host.unexpected, "unexpected native response")
    for method in ("turn/start", "turn/steer", "thread/resume", "thread/settings/update"):
        check(not host.calls(method), "unexpected native write")
    label = "Python reference difference" if case == "disable" and not host.is_rust else "H064"
    print(label, case, response.status_code, response.json()["code"], "native", count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        cases = ["disable", "epoch", "transport"]
        if binary:
            cases.extend(["logout", "expire", "renew", "grant"])
        for case in cases:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                verify = partial(check_scope, case=case)
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), Fixture, verify))
    finish()
