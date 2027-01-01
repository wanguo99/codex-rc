"""P3-04. Independent model selection after creation, scoped reads and receipts."""

import argparse
import asyncio
from contextlib import closing
import hmac
import json
import sqlite3
from pathlib import Path
import secrets
import tempfile

from codex_rc.server.controls import SettingsBody

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Host, Target, refused
from test_rust_intent import conflict, hidden
from test_rust_roles import create

UPDATE = "thread/settings/update"


class Models(Host):
    visible = None
    cycle = False

    def meta(self, thread):
        return dict(super().meta(thread), model="fixture", modelProvider="local", reasoningEffort="low")

    async def rpc(self, ws, method, p):
        if method == "thread/list" and p["archived"]:
            check(p["currentAccountOnly"] and p["useStateDbOnly"], "archived identity")
            thread = self.threads[-1]
            return dict(
                data=[dict(self.meta(thread), archived=True)]
                if thread in p.get("includedThreadIds", [])
                else []
            )
        if method == "model/list":
            check(p["limit"] == 100 and p["includeHidden"] is False, "catalog bounds")
            if self.cycle:
                return dict(data=[], nextCursor="first" if p.get("cursor") != "first" else "second")
            if self.visible is not None:
                page = int(p.get("cursor", 0))
                check(0 <= page <= 5, "model page budget exceeded")
                if page == 5:
                    return dict(data=[dict(model="tail", displayName=" \x1c\x1f")])
                rows = [
                    dict(model=f"fixture-{i}" if i < self.visible else " \x1d\x1e")
                    for i in range(page * 100, (page + 1) * 100)
                ]
                return dict(data=rows, nextCursor=str(page + 1))
            if not p.get("cursor"):
                first = [dict(model="secret", hidden=True)]
                first.extend([{}, dict(model=""), dict(model=" \t"), dict(model=None)])
                return dict(data=first, nextCursor="next")
            check(p["cursor"] == "next", "model cursor")
            return dict(
                data=[
                    dict(
                        model="fixture",
                        private="secret",
                        supportedReasoningEfforts=[dict(reasoningEffort="high", private="secret")],
                        serviceTiers=[dict(id="fast", private="secret"), dict(id="priority", name="Fast")],
                    ),
                    dict(model="model-default", displayName="  "),
                ]
            )
        if method in ("thread/name/set", UPDATE):
            return {}
        result = await super().rpc(ws, method, p)
        if method == "thread/start":
            self.saved.remove(result["thread"]["id"])
        return result


async def pagination(t, visible):
    h = t.host
    h.saved.remove(h.threads[-1])
    for path, params, provider in (
        (t.base + "/models", dict(epoch=t.epoch), None),
        (t.thread(-1) + "/models", dict(archived=True), "local"),
    ):
        # Conflicts must not populate the 120-second provider cache.
        for h.cycle, h.visible, count in ((True, None, 3), (False, 500, 5), (False, visible, 6)):
            before = len(h.calls("model/list"))
            response = await t.client.get(path, params=params)
            calls = h.calls("model/list")[before:]
            expected = [None, "first", "second"] if h.cycle else [None, *map(str, range(1, count))]
            check([p.get("cursor") for p in calls] == expected, ("catalog cursors", provider, h.visible))
            check(all(p.get("modelProvider") == provider for p in calls), "catalog provider")
            if h.cycle or h.visible == 500:
                check(
                    response.status_code == 409
                    and response.json()["code"] == "HTTP_409"
                    and "模型目录分页异常" in response.json()["detail"],
                    "catalog conflict",
                )
                continue
            view = success(response)
            check(view["available"] and view["provider"] == provider, "catalog scope")
            names = [f"fixture-{i}" for i in range(visible)] + ["tail"]
            check([row["model"] for row in view["items"]] == names, "visible models and tail")
            check([row["displayName"] for row in view["items"]] == names, "catalog display fallback")
            check(success(await t.client.get(path, params=params)) == view, "cached catalog")
            check(len(h.calls("model/list")) == before + count, "cache re-read")
    check(not h.loaded and not h.unexpected, "history awakened")
    for method in ("thread/read", "thread/resume", "thread/start", UPDATE, "turn/start"):
        check(not h.calls(method), "implicit catalog activity")


async def exercise(t, peer, outsider, key, binary):
    c, h = t.client, t.host
    models, epoch = t.base + "/models", dict(epoch=t.epoch)
    hidden(await outsider.get(models, params=epoch))
    check((await c.get(models, params=dict(epoch="old"))).status_code == 409, "stale catalog")
    check(not h.calls("model/list"), "unauthorized model query")

    async def catalog(path, provider, **params):
        view = success(await c.get(path, params=params))
        check(view["available"] and view["provider"] == provider and "secret" not in str(view), "model scope")
        row, bare = view["items"]
        check(row["displayName"] == "fixture", "missing display name")
        check(bare["displayName"] == "model-default", "blank display name")
        check(bare["model"] == "model-default" and not bare.get("supportedReasoningEfforts"), "default only")
        check(row["serviceTiers"][1]["id"] == "priority", "priority tier")
        check(row["model"] == "fixture" and row["serviceTiers"][0]["id"] == "fast", "public model")
        check(row["supportedReasoningEfforts"][0]["reasoningEffort"] == "high", "efforts")
        check(h.calls("model/list")[-1].get("modelProvider") == provider, "native provider")

    await catalog(models, None, **epoch)
    h.saved.remove(h.threads[-1])
    archived = t.thread(-1)
    hidden(await c.get(archived + "/settings"))
    hidden(await c.get(archived + "/models"))
    settings = success(await c.get(archived + "/settings", params={"archived": True}))
    check(settings["model"] == "fixture" and settings["threadId"] == h.threads[-1], "archive projection")
    await catalog(archived + "/models", "local", archived=True)
    check(not h.loaded and not h.calls("thread/read"), "history awakened")
    check((await t.create(t.body(cwd=h.cwd, model="fixture"))).status_code == 422, "embedded model")
    created = success(await t.create(t.body(cwd=h.cwd)))
    ident = created["threadId"]
    root = f"{t.base}/threads/{ident}"
    path = root + "/settings"
    title = t.body(name="Chosen")
    for client in (c, peer):
        check(success(await client.post(root + "/rename", json=title))["state"] == "confirmed", "rename")
    check(h.calls("thread/name/set") == [dict(threadId=ident, name="Chosen")], "name replay")
    control = success(await c.get(root + "/control"))
    check(control["thread"]["title"] == "Chosen" and control["thread"]["attached"], "fresh title")
    await catalog(root + "/models", "local")
    view = success(await c.get(path))
    check((view["threadId"], view["epoch"], view["modelProvider"]) == (ident, t.epoch, "local"), "scope")
    check(view["model"] == "fixture" and view["reasoningEffort"] == "low", "initial settings")
    check(h.calls("thread/start") == [dict(cwd=h.cwd)] and not h.calls(UPDATE), "implicit config")
    fields = dict(model="fixture", effort="high")
    body = t.body(**fields)
    hidden(await outsider.get(path))
    hidden(await outsider.patch(path, json=body))
    refused(await c.patch(path, json=dict(body, connectionEpoch="old")), "STALE_SCOPE")
    for invalid in ({}, dict(model=None), dict(effort=None), dict(model="fixture", permissions="x")):
        check((await c.patch(path, json=t.body(**invalid))).status_code == 422, "invalid settings")
    for invalid in (dict(model="secret"), dict(effort="unsupported"), dict(serviceTier="unsupported")):
        check(success(await c.patch(path, json=t.body(**invalid)))["state"] == "rejected", "unsupported")
    invalid_id = success(await c.patch(path, json=t.body(model="  ")))
    check(invalid_id["state"] == "rejected" and not h.calls(UPDATE), "blank model was dispatched")
    receipt = success(await c.patch(path, json=body))
    check(receipt["state"] == "confirmed" and receipt["action"] == "settings", "settings receipt")
    check(success(await peer.patch(path, json=body)) == receipt, "peer retry")
    record = t.row(body)
    intent = SettingsBody.model_validate(body).intent()

    def sign(value):
        fields = [record["workspace_id"], record["user_id"], t.id, ident, "settings", value]
        payload = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
        return hmac.digest(key, payload, "sha256").hex()

    check(record["fingerprint"] == sign(intent), "v2 settings fingerprint")
    if binary:
        # Synthetic pre-P4-02 receipt. A retry must leave the original record intact.
        old = sign(dict(intent, settings=dict(version=2, settings=fields)))
        t.db.execute(
            "UPDATE central_operations SET fingerprint=? WHERE target_id=? AND operation_id=?",
            (old, t.id, body["operationId"]),
        )
        check(success(await peer.patch(path, json=body)) == receipt, "legacy retry")
        check(t.row(body)["fingerprint"] == old, "legacy receipt modified")
    for tier in (None, "fast"):
        conflict(await peer.patch(path, json=dict(body, serviceTier=tier)))
        result = success(await c.patch(path, json=t.body(serviceTier=tier)))
        check(result["state"] == "confirmed", "explicit tier change")
    for option in (dict(effort="high"), dict(serviceTier="fast")):
        invalid = t.body(model="model-default", **option)
        check(success(await c.patch(path, json=invalid))["state"] == "rejected", "invented capabilities")
    extras = [dict(model="fixture", serviceTier="priority"), dict(model="model-default")]
    for extra in extras:
        check(success(await c.patch(path, json=t.body(**extra)))["state"] == "confirmed", "model parameters")
    late = t.body(**fields)
    async with h.hold("thread/read", [peer.patch(path, json=late)]) as tasks:
        h.pause = None
        success(await peer.post("auth/logout"))
    check(tasks[0].result().status_code == 403, "revoked response")
    check(success(await c.get(t.record(late)))["state"] == "rejected", "revoked dispatch")
    h.loaded.clear()
    await t.switch("another-fixture")
    hidden(await c.get(t.record(body)))
    hidden(await c.patch(path, json=body))
    expected = [dict(threadId=ident, **fields)] + [
        dict(threadId=ident, serviceTier=x) for x in (None, "fast")
    ]
    expected.extend(dict(threadId=ident, **extra) for extra in extras)
    check(h.calls(UPDATE) == expected, "wrong native settings or replay")
    check(not h.unexpected and not h.calls("turn/start") and not h.calls("thread/resume"), "implicit work")


async def run(root, binary, dist, visible=None):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Models(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            server as (initial, cert, database),
            closing(sqlite3.connect(database, isolation_level=None)) as db,
        ):
            db.row_factory = sqlite3.Row
            key = (database.parent / "session-key").read_bytes()
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                _, secret = await create(admin, url, cert.parent, "worker")
                async with (
                    login(url, cert.parent, secret, "worker") as actor,
                    login(url, cert.parent, secret, "worker") as peer,
                ):
                    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                    target = Target(actor, host, db, link)
                    if visible is None:
                        await exercise(target, peer, admin, key, binary)
                    else:
                        await pagination(target, visible)
    case = (
        "creation, model receipts and revocation"
        if visible is None
        else f"H065/H097 cycle, 500, {visible} + tail"
    )
    print("PASS", "Rust" if binary else "Python", case, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        for visible in (0, 499, None):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), visible))
    finish()
