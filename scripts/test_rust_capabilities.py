"""P4-01. Compare capability and configuration reads on distinct synthetic backends."""

import argparse
import asyncio
from pathlib import Path
import secrets
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_intent import hidden
from test_rust_models import Models
from test_rust_roles import create

HOME = "/fixture/codex"
PRIVATE = "fixture-private-value"


def layer(kind, value, **name):
    settings = {"update_plan": {"enabled": value}} if value is not None else {}
    return dict(
        name=dict(type=kind, **name),
        config=dict(tools=settings, private=PRIVATE),
        version="sha256:" + "a" * 64,
    )


class Catalog(Models):
    plan = "team"
    modes = ["default", "plan"]
    config = []
    wrong_reader = False
    reader = None
    repeat = False
    model_cycle = False
    version = "0.180.0"

    async def rpc(self, ws, method, p):
        if method == "initialize":
            if p["capabilities"] == {"experimentalApi": True}:
                self.reader = ws
            return dict(userAgent=f"fixture/{self.version}", codexHome=HOME)
        if method == "config/read":
            check(p == dict(includeLayers=True, excludeOrigins=True), "broad config read")
            return dict(config=dict(email=PRIVATE), layers=self.config)
        if method == "collaborationMode/list":
            check(not p, "mode list parameters")
            return dict(data=[dict(mode=mode, private=PRIVATE) for mode in self.modes])
        if method == "model/list" and self.model_cycle:
            return dict(data=[], nextCursor="model-cycle")
        if method == "permissionProfile/list":
            check(p.get("cwd") == "/workspace" and p.get("limit") == 100, "incorrect profile scope")
            if "cursor" not in p or self.repeat:
                return dict(
                    data=[dict(id="one", allowed=True, description="First", private=PRIVATE)],
                    nextCursor="more",
                )
            check(p["cursor"] == "more", "profile cursor")
            return dict(data=[dict(id="two", allowed=False, description="Second", private=PRIVATE)])
        data = await super().rpc(ws, method, p)
        if method == "account/read":
            data["account"].update(planType=self.plan, email=PRIVATE)
            if self.wrong_reader and ws is self.reader:
                data["userId"] = "different-identity"
        if method == "thread/resume":
            data.update(
                model="fixture",
                modelProvider="local",
                reasoningEffort="low",
                activePermissionProfile=dict(id="one"),
                collaborationMode=dict(
                    mode="default", settings=dict(model="fixture", reasoning_effort="low")
                ),
            )
        return data


async def exercise(t, peer, outsider):
    c, h = t.client, t.host
    path = t.base + "/account"
    awaitable = [device.get(path) for device in (c, peer)]
    hidden(await outsider.get(path))
    before = len(h.calls("account/read"))
    first, second = map(success, await asyncio.gather(*awaitable))
    check(
        first == second and first["plan"] == "team" and first["type"] == "chatgpt" and first["updatedAt"] > 0,
        "account",
    )
    check(set(first) == {"plan", "type", "updatedAt"} and PRIVATE not in str(first), "private account")
    check(len(h.calls("account/read")) - before == 1, "summary coalescing")
    h.plan = "enterprise"
    check(success(await c.get(path)) == first, "summary cache")

    thread = t.thread(0)
    profiles = thread + "/permission-profiles"
    mode = thread + "/collaboration"
    query = dict(epoch=t.epoch)
    for url, params in ((profiles, {}), (mode, query)):
        hidden(await outsider.get(url, params=params))
        check((await c.get(url, params=params)).status_code == 409, "history capability")
    check(not h.calls("thread/resume") and not h.calls("permissionProfile/list"), "woke history")
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")
    h.model_cycle = True
    bad_models, good_profiles = await asyncio.gather(c.get(thread + "/models"), peer.get(profiles))
    check(
        bad_models.status_code == 409 and success(good_profiles)["current"] == "one",
        "models failure isolated",
    )
    h.model_cycle = False
    models, options, settings = map(
        success,
        await asyncio.gather(c.get(thread + "/models"), peer.get(profiles), c.get(thread + "/settings")),
    )
    check(models["available"] and settings["model"] == "fixture", "model selection")
    check(
        options
        == dict(
            items=[
                dict(id="one", allowed=True, description="First"),
                dict(id="two", allowed=False, description="Second"),
            ],
            current="one",
        ),
        "profile shape",
    )
    check((await c.get(mode, params=dict(epoch="old"))).status_code == 409, "stale mode")
    modes = list(map(success, await asyncio.gather(c.get(mode, params=query), peer.get(mode, params=query))))
    check(
        modes[0] == modes[1]
        and modes[0]["supported"]
        and modes[0]["revision"]
        and modes[0]["mode"] == "default",
        "verified mode",
    )
    check(len(h.calls("collaborationMode/list")) == 1 and PRIVATE not in str(modes), "mode cache")
    h.repeat = True
    good_models, bad_profiles = await asyncio.gather(c.get(thread + "/models"), peer.get(profiles))
    check(bad_profiles.status_code == 409, "cursor cycle")
    check(success(good_models)["available"], "profiles failure isolated")
    h.repeat = False

    tool = t.base + "/plan-tool"
    hidden(await outsider.get(tool, params=query))
    check((await c.get(tool, params=dict(**query, extra=1))).status_code == 422, "extra parameter")
    check((await c.get(tool, params=dict(epoch="old"))).status_code == 409, "old connection")
    check(not h.calls("config/read"), "unauthorized config")
    user = layer("user", None, file=HOME + "/config.toml")
    for rows, enabled, effective, reason in [
        ([user, layer("system", True)], None, True, None),
        ([layer("user", False, file=HOME + "/config.toml")], False, False, None),
        ([layer("project", True), user], None, True, "overridden"),
        ([layer("user", True, file="/other/config.toml")], None, None, "unverified"),
        ([layer("user", False, profile="p")], None, None, "profile"),
    ]:
        h.config = rows
        views = list(
            map(success, await asyncio.gather(c.get(tool, params=query), peer.get(tool, params=query)))
        )
        for v in views:
            check(
                v["targetId"] == t.id and v["epoch"] == t.epoch and v.get("pendingOperationId") is None,
                "tool scope",
            )
            check(
                (v["enabled"], v["effective"], v["reason"]) == (enabled, effective, reason),
                ("wrong layer", reason, v["reason"]),
            )
            check(v["writable"] == bool(v["revision"]) == (reason is None), "tool revision")
            check(all(s not in str(v) for s in (PRIVATE, HOME, "sha256:")), "configuration leak")
        if reason is None:
            check(views[0]["revision"] != views[1]["revision"], "device binding")
    calls = len(h.calls("config/read"))
    h.wrong_reader = True
    mismatched = await peer.get(tool, params=query)
    h.wrong_reader = False
    check(
        mismatched.status_code == 503 and len(h.calls("config/read")) == calls,
        ("reader identity", mismatched.status_code, mismatched.json().get("code")),
    )
    success(await c.get(tool, params=query))
    h.loaded.clear()
    h.modes = ["default"]
    h.version = "0.179.0"
    await t.switch(h.account)
    check(success(await c.get(path))["plan"] == "enterprise", "old plan reused")
    calls = len(h.calls("config/read"))
    old = success(await c.get(tool, params=dict(epoch=t.epoch)))
    check(
        old["reason"] == "unsupported" and not old["writable"] and len(h.calls("config/read")) == calls,
        "unsupported tool version",
    )
    h.version = "unknown"
    await t.switch(h.account)
    check(success(await c.get(path))["plan"] == "enterprise", "version-independent read")
    unknown = success(await c.get(tool, params=dict(epoch=t.epoch)))
    check(
        not unknown["writable"] and not unknown.get("revision") and unknown["reason"] == "unsupported",
        "unverified native version",
    )
    b = t.body(enabled=True, confirmed=True, expectedRevision="0" * 64)
    check(
        success(await c.patch(tool, json=b))["state"] == "rejected"
        and len(h.calls("config/read")) == calls
        and not h.calls("config/value/write"),
        "unknown version write",
    )
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "second resume")
    check(not success(await c.get(mode, params=dict(epoch=t.epoch)))["supported"], "stale capabilities")
    check(
        not any(
            h.calls(m)
            for m in (
                "turn/start",
                "thread/settings/update",
                "config/value/write",
                "thread/start",
                "account/rateLimits/read",
            )
        ),
        "unexpected write or quota read",
    )


async def run(root, binary, dist, fixture, verify):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with fixture(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        from test_rust_crash import own_child

        with own_child(server, root, binary) as (child, initial, cert, _):
            host.service_child = child
            host.is_rust = bool(binary)
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                _, secret = await create(admin, url, cert.parent, "worker")
                async with (
                    login(url, cert.parent, secret, "worker") as actor,
                    login(url, cert.parent, secret, "worker") as peer,
                ):
                    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                    await verify(Target(actor, host, None, link), peer, admin)
    print("PASS", "Rust" if binary else "Python", fixture.__name__)


def main(fixture, verify):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), fixture, verify))
    finish()


if __name__ == "__main__":
    main(Catalog, exercise)
