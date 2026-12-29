"""Observe two ordinary devices and two synthetic owner targets, using public APIs only."""

import asyncio
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import sys
import tempfile
from time import monotonic
import traceback

import httpx

import rust_contract
from rust_cli import free_port
from rust_diff import private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success, workbench
from test_rust_credential_setup import Host
from test_rust_lifecycle import wait_disconnected
from test_rust_restore_triggers import ping
from restore_triggers_probe import ACCOUNT, PROGRAM, WEB, counters, owner

IDLE = 2.25
MANUAL = 3.4
LABELS = ("first", "second")
RENAMED = "retained"


async def register(url, state, password):
    tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
    async with httpx.AsyncClient(
        base_url=url + "/api/v2/",
        verify=tls,
        trust_env=False,
        event_hooks={"response": [rust_contract.async_response]},
    ) as guest:
        reply = await guest.post(
            "auth/register", headers={"Origin": url}, json=dict(username=ACCOUNT, password=password)
        )
        assert reply.status_code == 201 and "set-cookie" not in reply.headers


async def saved(client, base):
    view = success(await client.get(base + "/credentials"))
    assert view["active"] is None and view["candidate"] is None
    return view["savedPassword"]


class Observation:
    def __init__(self, hosts, rows):
        self.hosts = hosts
        self.rows = rows
        self.links = []
        self.meta = []
        self.label = LABELS[0]
        self.stop = None

    async def enroll(self, client):
        self.identity = await owner(client)
        assert not success(await client.get("targets"))["items"]
        for host, label in zip(self.hosts, LABELS, strict=True):
            reply = await client.post(ENROLL, json=host.enrollment(remember=True) | {"label": label})
            link = success(reply)
            assert link["connectionEpoch"] and link["state"] == "online"
            self.links.append(link)
            view = await saved(client, "targets/" + link["targetId"])
            assert view["revision"] and len(host.auth) == 1 and host.auth[0][1] == "password"
            self.meta.append(view)
        assert self.links[0]["targetId"] != self.links[1]["targetId"]
        self.baseline = [counters(host) for host in self.hosts]
        self.rename_path, self.forget_path = ("targets/" + t["targetId"] for t in self.links)

    def check_hosts(self, online):
        assert [counters(host) for host in self.hosts] == self.baseline
        for index, host in enumerate(self.hosts):
            assert bool(host.channels) == (index in online)
            assert not host.calls("thread/resume") and not host.calls("turn/start") and not host.responses

    async def read_both(self, client, online):
        assert await owner(client) == self.identity
        listing = success(await client.get("targets"))["items"]
        assert len(listing) == 2
        revisions = []
        for index, link in enumerate(self.links):
            target = link["targetId"]
            base = "targets/" + target
            view = next(v for v in listing if v["id"] == target)
            assert view["role"] == "owner" and view["manageable"]
            assert view["label"] == (self.label if index == 0 else LABELS[1])
            assert view["configRevision"] == (2 if index == 0 and self.label == RENAMED else 1)
            revisions.append(view["configRevision"])
            assert await saved(client, base) == self.meta[index]
            status = success(await client.get(base + "/status"))
            assert status["targetId"] == target and status["binding"] == link["binding"]
            assert status["recoveryPolicy"] == "legacy" and status["lastVerifiedAt"] == link["lastVerifiedAt"]
            assert status["state"] == view["connectionState"] == ("online" if index in online else "offline")
            assert status["manuallyDisconnected"] is (self.stop is not None and index == 0)
            assert status["operationId"] == (self.stop if self.stop and not index else link["operationId"])
            if index in online:
                assert status["connectionEpoch"] == link["connectionEpoch"]
                page = success(await client.get(base + "/threads"))
                assert page["epoch"] == link["connectionEpoch"] and isinstance(page["threads"], list)
            else:
                assert not status["connectionEpoch"]
        return revisions

    async def record(self, stage, clients, online, *, delay=0, pongs=0):
        start = monotonic()
        if delay:
            await asyncio.sleep(delay)
        waited = round((monotonic() - start) * 1000)
        self.check_hosts(online)
        for client in clients:
            revisions = await self.read_both(client, online)
        self.check_hosts(online)
        self.rows.append(
            dict(
                stage=stage,
                devices=len(clients),
                revisions=revisions,
                online=len(online),
                saved=[v is not None for v in self.meta],
                manual=self.stop is not None,
                directoryReads=len(online) * len(clients),
                pongs=pongs,
                idleMs=waited,
                auth=[len(h.auth) for h in self.hosts],
                extraDials=sum(
                    h.channels.opened - b[1] for h, b in zip(self.hosts, self.baseline, strict=True)
                ),
            )
        )

    async def subscribed(self, stage, url, state, clients, online):
        async with AsyncExitStack() as stack:
            for client in clients:
                socket = await stack.enter_async_context(
                    workbench(client, url, state, client.headers["X-RC-Device"])
                )
                await ping(socket)
            await self.record(stage, clients, online, delay=IDLE, pongs=len(clients))


async def exercise(root, mode, hosts, rows):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    (root / "test.toml").write_text(
        f"port={port}\nconfig_dir='state'\nssh_known_hosts='known_hosts'\n"
        "ssh_direct_only=true\npublic_registration=true\n"
    )
    (root / "known_hosts").write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))

    def service():
        if mode == "python":
            return start_python(root, port, WEB, public_registration=True)
        return start_rust(root, port, PROGRAM)

    password = secrets.token_urlsafe(24)
    observe = Observation(hosts, rows)
    online = (0, 1)
    async with AsyncExitStack() as stack:
        with service() as (_, cert, _):
            state = cert.parent
            await register(url, state, password)
            actor = await stack.enter_async_context(login(url, state, password, ACCOUNT))
            peer = await stack.enter_async_context(login(url, state, password, ACCOUNT))
            assert actor.headers["X-RC-Device"] != peer.headers["X-RC-Device"]
            await observe.enroll(actor)
            both = (actor, peer)
            await observe.record("baseline", both, online)
            view = success(
                await actor.patch(observe.rename_path, json=dict(label=RENAMED, expectedRevision=1))
            )
            assert view["label"] == RENAMED and view["configRevision"] == 2
            observe.label = RENAMED
            await observe.record("rename", both, online, delay=IDLE)
            revision = observe.meta[1]["revision"]
            removed = success(
                await peer.delete(observe.forget_path + "/saved-password", params={"revision": revision})
            )
            assert removed == {"accepted": True}
            observe.meta[1] = None
            await observe.record("forget", both, online, delay=IDLE)
            await observe.subscribed("twoPages", url, state, both, online)
            assert not success(await actor.post("auth/logout"))["authenticated"]
            remaining = (peer,)
            await observe.record("ownerLogout", remaining, online, delay=IDLE)
            stop = success(
                await peer.post(
                    observe.rename_path + "/disconnect",
                    json={"connectionEpoch": observe.links[0]["connectionEpoch"]},
                )
            )
            assert stop["manuallyDisconnected"] and stop["operationId"] and not stop["connectionEpoch"]
            assert stop["operationId"] != observe.links[0]["operationId"]
            observe.stop = stop["operationId"]
            await wait_disconnected(hosts[0])
            await observe.record("manual", remaining, (1,), delay=MANUAL)
            await observe.subscribed("peerPage", url, state, remaining, (1,))
        for host in hosts:
            await wait_disconnected(host)
        with service() as (_, cert, _):
            assert cert.parent == state
            # Before any new login, ensure neither the saved manual target nor the
            # still-verified target without its password has been dialled.
            observe.check_hosts(())
            session = await peer.get("auth/session")
            if session.status_code in (401, 403) or not success(session)["authenticated"]:
                peer = await stack.enter_async_context(login(url, state, password, ACCOUNT))
                await observe.record("requiredLogin", (peer,), (), delay=IDLE)
            else:
                assert session.json()["deviceId"] == peer.headers["X-RC-Device"]
                await observe.record("restart", (peer,), (), delay=IDLE)
            await observe.subscribed("restartPage", url, state, (peer,), ())
            new = await stack.enter_async_context(login(url, state, password, ACCOUNT))
            assert new.headers["X-RC-Device"] != peer.headers["X-RC-Device"]
            await observe.record("newLogin", (peer, new), (), delay=IDLE)
    observe.check_hosts(())
    writes = {(method, path) for method, path in rust_contract.checked if method != "GET"}
    assert writes == {
        ("POST", "/api/v2/auth/register"),
        ("POST", "/api/v2/auth/login"),
        ("POST", "/api/v2/auth/logout"),
        ("POST", "/api/v2/" + ENROLL),
        ("PATCH", "/api/v2/targets/{target_id}"),
        ("DELETE", "/api/v2/targets/{target_id}/saved-password"),
        ("POST", "/api/v2/targets/{target_id}/disconnect"),
    }
    assert not rust_contract.placeholders
    rust_contract.finish()


async def run(mode):
    assert __debug__ and os.geteuid() and mode in ("python", "native")
    assert Path.cwd() == Path("/lab") and Path(__file__).resolve() == Path("/lab/connection_edits_probe.py")
    assert os.environ["TMPDIR"] == "/r" and {name for _, name in socket.if_nameindex()} == {"lo"}
    results = []
    line = 0
    try:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            root = Path(tmp)
            async with AsyncExitStack() as stack:
                hosts = [await stack.enter_async_context(Host(root / name).listen()) for name in LABELS]
                for host in hosts:
                    host.loaded.clear()
                await exercise(root, mode, hosts, results)
    except Exception as error:
        trace = traceback.extract_tb(error.__traceback__)
        line = [f.lineno for f in trace if f.filename == __file__][-1]
        traceback.print_exc()
    print(
        "OBSERVED", json.dumps(dict(mode=mode, passed=not line, line=line, results=results), sort_keys=True)
    )
    return int(bool(line))


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(asyncio.run(run(sys.argv[1])))
