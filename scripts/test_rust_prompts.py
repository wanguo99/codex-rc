"""H042/H043. Compare personal prompt libraries over disposable loopback HTTPS."""

import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets
import socket
import ssl
import tempfile

import httpx

from rust_contract import async_response
from rust_diff import check
from rust_fixture import login, success
from test_rust_accounts import USERS, rotate
from test_rust_workspace_frames import main, profile


def library(revision, *items):
    return {"revision": revision, "items": list(items)}


EMPTY = library(0)


def saved(response, expected):
    check(response.status_code == 200 and "x-rc-stub" not in response.headers, "expected real prompts")
    body = response.json()
    check(body == expected and type(body["revision"]) is int, "unexpected library contents or revision")


def error(response):
    body = response.json()
    check(
        "x-rc-stub" not in response.headers
        and set(body) == {"code", "detail", "requestId"}
        and all(isinstance(value, str) and value for value in body.values()),
        "invalid prompt error or private data in response",
    )
    # Keep diagnostics independent of user text, credentials and request IDs.
    code = body["code"]
    known = {"AUTH_REQUIRED", "INVALID_REQUEST", "HTTP_409", "STALE_SCOPE"}
    return response.status_code, code if code in known else "unexpected"


async def read(client, expected):
    saved(await client.get("prompts"), expected)


async def denied(client, revision, **kwargs):
    for response in (
        await client.get("prompts", **kwargs),
        await client.put("prompts", json=library(revision, "denied write"), **kwargs),
    ):
        check(error(response) == (401, "AUTH_REQUIRED"), "prompt access without active device")


@asynccontextmanager
async def account(admin, url, state, name):
    initial, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    user = success(await admin.post(USERS, json={"username": name, "password": initial}))
    async with login(url, state, initial, name) as client:
        view = await rotate(client, initial, password)
        check(user["platformRole"] == "user" and view["user"]["id"] == user["id"], "ordinary account")
        check(success(await client.get("targets"))["items"] == [], "unexpected SSH targets")
        yield client, password, view


@asynccontextmanager
async def devices(admin, url, state):
    async with (
        account(admin, url, state, "fixture-alice") as (owner, password, alice),
        account(admin, url, state, "fixture-bob") as (other, _, bob),
        login(url, state, password, "fixture-alice") as peer,
    ):
        second = success(await peer.get("auth/session"))
        check(
            alice["user"]["id"] == second["user"]["id"] != bob["user"]["id"]
            and alice["workspace"]["id"] == second["workspace"]["id"] != bob["workspace"]["id"]
            and len({alice["deviceId"], second["deviceId"], bob["deviceId"]}) == 3,
            "independent devices and private workspaces",
        )
        yield owner, peer, other, alice["user"]["id"], password


async def accounts(root, binary, dist, port):
    check(port not in (7002, 8001), "reserved port")
    async with (
        profile(root, binary, dist, port) as (admin, _, url, state, _),
        devices(admin, url, state) as (owner, peer, other, user_id, password),
    ):
        async with httpx.AsyncClient(
            base_url=f"{url}/api/v2/",
            verify=ssl.create_default_context(cafile=str(state / "tls.crt")),
            headers={"Origin": url},
            trust_env=False,
            event_hooks={"response": [async_response]},
        ) as guest:
            await denied(guest, 0)
        await denied(owner, 0, headers={"X-RC-Device": peer.headers["X-RC-Device"]})
        for client in (owner, peer, other):
            await read(client, EMPTY)
        saved(await owner.put("prompts", json=EMPTY), EMPTY)
        first = library(1, "Synthetic prompt")
        saved(await owner.put("prompts", json=library(0, *first["items"])), first)
        await read(peer, first)
        await read(other, EMPTY)
        duplicate = await owner.put("prompts", json=library(1, "same", "same"))
        check(error(duplicate) == (422, "INVALID_REQUEST"), "duplicate prompts")
        await read(owner, first)
        private = library(1, "Bob only")
        saved(await other.put("prompts", json=library(0, "Bob only")), private)
        await read(owner, first)
        saved(await peer.put("prompts", json=first), first)
        saved(await owner.put("prompts", json=library(1, "\t Synthetic prompt\u3000")), first)

        # Length is measured in Unicode code points after trimming. Preserve
        # internal whitespace, order and the distinction between NFC and NFD.
        items = ["🟦" * 2000, "一 行\n二行", "é", "e\u0301", *(f"item {i}" for i in range(16))]
        maximum = library(2, *items)
        padded = library(1, *(f"\u3000\t{s}\n\u00a0" for s in items))
        saved(await peer.put("prompts", json=padded), maximum)
        await read(owner, maximum)
        for body in (
            library(2, "重复", "\u3000重复\t"),
            library(2, ""),
            library(2, "\t\u3000\n"),
            library(2, *items, "overflow"),
            library(2, "🟦" * 2001),
            library(2, None),
            library(2, "valid") | {"scope": "other"},
            {"items": ["missing revision"]},
            {"revision": 2},
        ):
            reply = await owner.put("prompts", json=body)
            check(error(reply) == (422, "INVALID_REQUEST"), "invalid library accepted")
            await read(peer, maximum)
        await read(other, private)
        # A reordering and a single removal are distinct changes. A stale
        # writer may neither re-add the removed entry nor change the order.
        reordered = library(3, items[-1], *items[:-1])
        saved(await owner.put("prompts", json=reordered | {"revision": 2}), reordered)
        await read(peer, reordered)
        shorter = library(4, items[-1], *items[1:-1])
        saved(await peer.put("prompts", json=shorter | {"revision": 3}), shorter)
        await read(owner, shorter)
        stale = await owner.put("prompts", json=reordered)
        check(error(stale) == (409, "HTTP_409"), "stale single removal")
        await read(peer, shorter)
        check(success(await peer.post("auth/logout")) == {"authenticated": False}, "logout")
        await denied(peer, 4)
        await read(owner, shorter)
        cleared = library(5)
        saved(await owner.put("prompts", json=library(4)), cleared)
        saved(await owner.put("prompts", json=cleared), cleared)
        await read(owner, cleared)
        subject = f"{USERS}/{user_id}"
        check(
            success(await admin.patch(subject, json={"enabled": False}))["enabled"] is False, "disable owner"
        )
        await denied(owner, 5)
        await read(other, private)
        saved(await other.put("prompts", json=library(1, "still active")), library(2, "still active"))
        await read(other, library(2, "still active"))
        check(success(await admin.patch(subject, json={"enabled": True}))["enabled"] is True, "enable owner")
        await denied(owner, 5)
        async with login(url, state, password, "fixture-alice") as fresh:
            await read(fresh, cleared)


async def revisions(root, binary, dist, port):
    check(port not in (7002, 8001), "reserved port")
    async with (
        profile(root, binary, dist, port) as (admin, _, url, state, _),
        devices(admin, url, state) as (owner, peer, other, _, _),
    ):
        first = library(1, "Synthetic prompt")
        saved(await owner.put("prompts", json=library(0, "Synthetic prompt")), first)
        await read(peer, first)
        # Collect each rejection so a wrong stale code cannot mask a separate
        # revision validation failure. Every expected status and code is required.
        rejected = {}
        for label, body in (
            ("stale", EMPTY),
            ("stale identical", library(0, "Synthetic prompt")),
            ("negative", library(-1, "invalid")),
        ):
            rejected[label] = error(await peer.put("prompts", json=body))
            await read(owner, first)

        barrier = asyncio.Barrier(2)

        async def contender(client, item):
            await read(client, first)
            await barrier.wait()
            return await client.put("prompts", json=library(1, item))

        async with asyncio.timeout(20):
            replies = await asyncio.gather(contender(owner, "left"), contender(peer, "right"))
        statuses = [reply.status_code for reply in replies]
        check(sorted(statuses) == [200, 409], ("single prompt winner", statuses))
        winner = statuses.index(200)
        committed = library(2, ("left", "right")[winner])
        saved(replies[winner], committed)
        rejected["race"] = error(replies[1 - winner])
        for client in (owner, peer):
            await read(client, committed)
        saved(await peer.put("prompts", json=committed), committed)
        await read(owner, committed)
        await read(other, EMPTY)
        expected = {
            "stale": (409, "HTTP_409"),
            "stale identical": (409, "HTTP_409"),
            "negative": (422, "INVALID_REQUEST"),
            "race": (409, "HTTP_409"),
        }
        check(rejected == expected, ("prompt rejection mismatch", rejected))


if __name__ == "__main__":
    scratch = Path(os.environ["TMPDIR"]).resolve(strict=True)
    check(
        __debug__
        and os.geteuid() != 0
        and not scratch.is_relative_to("/tmp")
        and {name for _, name in socket.if_nameindex()} == {"lo"},
        "use a private offline loopback namespace with assertions and non-root scratch",
    )
    tempfile.tempdir = str(scratch)
    main(__doc__, {"accounts": accounts, "revisions": revisions})
