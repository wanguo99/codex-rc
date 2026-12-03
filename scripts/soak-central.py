#!/usr/bin/env python3
"""Multi-owner ASGI load test using only in-memory synthetic Codex transports."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import tempfile
import time
from collections import deque
from pathlib import Path
from statistics import quantiles
from uuid import UUID, uuid4

import asyncssh
import httpx
from codex_rc import __version__
from codex_rc.central.config import CentralConfig
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.central.web import COOKIE, create_central_app

ORIGIN = "https://localhost:6202"


class SyntheticWire:
    """Read-only protocol simulator; any unexpected mutation fails the harness."""

    def __init__(self, name, count):
        self.name = name
        self.rows = [
            {
                "id": str(UUID(int=i + 1)),
                "name": f"{name} / fixture {i:04}",
                "cwd": f"/fixture/project-{i % 5}",
                "source": "cli",
                "status": {"type": "idle"},
                "updatedAt": i + 1,
                "canAcceptDirectInput": True,
            }
            for i in range(count)
        ]
        self.index = {row["id"]: row for row in self.rows}
        self.queue = asyncio.Queue()
        self.closed = False

    async def connect(self):
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        msg = await self.queue.get()
        if msg is None:
            raise StopAsyncIteration
        return msg

    async def close(self):
        if not self.closed:
            self.closed = True
            await self.queue.put(None)

    async def send(self, raw):
        msg = json.loads(raw)
        if "id" not in msg:
            return
        method = msg.get("method")
        params = msg.get("params") or {}
        result = {}
        if method == "thread/list":
            assert params["currentAccountOnly"] is True
            rows = self.rows
            if params.get("includedThreadIds"):
                rows = [self.index[i] for i in params["includedThreadIds"] if i in self.index]
            if params.get("archived"):
                rows = []
            start = int(params.get("cursor") or 0)
            end = start + params.get("limit", 100)
            result = {"data": rows[start:end], "nextCursor": str(end) if end < len(rows) else None}
        elif method == "thread/loaded/list":
            result = {"data": list(self.index)}
        elif method == "thread/read":
            result = {"thread": self.index[params["threadId"]]}
        elif method == "thread/items/list":
            ident = params["threadId"]
            assert ident in self.index
            result = {
                "data": [
                    {
                        "turnId": "synthetic-turn",
                        "startedAtMs": 1000,
                        "item": {"id": "synthetic-message", "type": "agentMessage", "text": self.name},
                    }
                ],
                "nextCursor": None,
            }
        elif method == "account/read":
            result = {"account": {"type": "chatgpt"}, "userId": self.name}
        elif method == "account/rateLimits/read":
            result = {"rateLimits": {"limitId": "synthetic", "primary": {"usedPercent": 12}}}
        elif method != "initialize":
            raise AssertionError(f"Unsupported synthetic method: {method}")
        await asyncio.sleep(0.001)
        await self.queue.put(json.dumps({"id": msg["id"], "result": result}))


def rss_mib():
    return round(
        int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1048576, 2
    )


def p95(samples):
    return round(
        quantiles(samples, n=100, method="inclusive")[94]
        if len(samples) > 1
        else (samples[0] if samples else 0),
        2,
    )


async def run(args):
    started = time.monotonic()
    cpu = time.process_time()
    metrics = {name: deque(maxlen=10000) for name in ("catalog", "transcript", "events")}
    errors = deque(maxlen=20)
    peak_rss = rss_mib()
    counts = {
        name: 0
        for name in (
            "catalog",
            "transcript",
            "events",
            "isolation",
            "faults",
            "revocations",
            "staleWrites",
            "runtimeRestarts",
        )
    }
    stop = asyncio.Event()

    def fail(message):
        errors.append(message)
        stop.set()

    def report(final=False):
        nonlocal peak_rss
        peak_rss = max(peak_rss, rss_mib())
        payload = {
            "version": __version__,
            "elapsedSeconds": round(time.monotonic() - started, 2),
            "durationSeconds": args.seconds,
            "complete": final and not errors and time.monotonic() - started >= args.seconds,
            "users": args.users,
            "targets": args.users * 2,
            "metadata": args.users * 2 * args.threads,
            "browserClients": args.users * 2,
            "rssMiB": rss_mib(),
            "peakRssMiB": peak_rss,
            "cpuSeconds": round(time.process_time() - cpu, 2),
            "counts": counts,
            "p95Ms": {k: p95(v) for k, v in metrics.items()},
            "errors": list(errors),
        }
        tmp = args.result.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n")
        tmp.chmod(0o600)
        tmp.replace(args.result)

    with tempfile.TemporaryDirectory(prefix="codex-rc-central-soak-") as directory:
        root = Path(directory)
        app = create_central_app(
            CentralConfig(root / "central.sqlite3", os.urandom(32), frozenset({ORIGIN}), root, root, root)
        )
        repo = app.state.repository
        auth = app.state.auth
        runtime = app.state.connections
        wires = {}
        runtime.transport_factory = lambda binding, credential: wires.setdefault(
            binding.username, SyntheticWire(binding.username, args.threads)
        )
        clients = []
        owners = []
        target_names = {}
        hostkey = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        for i in range(args.users):
            name = f"synthetic-user-{i}"
            user = (
                repo.bootstrap_admin(name, "synthetic-hash")
                if i == 0
                else repo.create_user(name, "synthetic-hash")
            )
            devices = []
            for _ in range(2):
                token = str(uuid4())
                repo.issue(
                    user["id"], "synthetic-hash", auth.digest(token), time.time() + args.seconds + 3600
                )
                identity = auth.identity(token)
                web = httpx.AsyncClient(
                    base_url=ORIGIN,
                    headers={"origin": ORIGIN, "x-rc-device": identity.device_id},
                    cookies={COOKIE: token},
                    transport=httpx.ASGITransport(app=app),
                )
                devices.append((web, token, identity))
                clients.append(web)
            owner = devices[0][2]
            ids = []
            for j in range(2):
                target_name = f"synthetic-target-{i}-{j}"
                binding = ApprovedSSHBinding(
                    "192.0.2.10", 22, target_name, f"/fixture/{target_name}.sock", hostkey
                )
                approved = runtime.registry.approve(owner.user_id, target_name, binding)
                target = runtime.registry.claim(owner, approved)
                ids.append(target)
                target_names[target] = target_name
                reply = await devices[0][0].post(
                    f"/api/v2/targets/{target}/connect",
                    json={"method": "password", "password": "synthetic", "operationId": str(uuid4())},
                )
                assert reply.status_code == 202, reply.status_code
            owners.append((devices, ids))
        async with asyncio.timeout(15):
            while len(runtime.active) != len(target_names) or not all(
                e.online for e in runtime.active.values()
            ):
                await asyncio.sleep(0.03)

        started = time.monotonic()
        cpu = time.process_time()
        revision_times = {}

        async def browser_http(client, ids, offset):
            iteration = 0
            try:
                while not stop.is_set():
                    begin = time.monotonic()
                    response = await client.get("/api/v2/threads")
                    if response.status_code != 200:
                        raise ValueError("catalog status " + str(response.status_code))
                    groups = response.json()["items"]
                    assert all(
                        g["targetId"] in ids and g["label"] == target_names[g["targetId"]] for g in groups
                    )
                    for group in groups:
                        if group["page"]:
                            assert group["page"]["targetId"] == group["targetId"]
                            assert all(
                                row["title"].startswith(group["label"]) for row in group["page"]["threads"]
                            )
                    metrics["catalog"].append((time.monotonic() - begin) * 1000)
                    counts["catalog"] += 1
                    if groups:
                        group = groups[(iteration + offset) % len(groups)]
                        if group["page"] and group["page"]["threads"]:
                            target = group["targetId"]
                            row = group["page"]["threads"][
                                (iteration + offset) % len(group["page"]["threads"])
                            ]
                            begin = time.monotonic()
                            response = await client.get(
                                f"/api/v2/targets/{target}/threads/{row['id']}/transcript"
                            )
                            if response.status_code == 200:
                                data = response.json()
                                assert data["targetId"] == target and data["threadId"] == row["id"]
                                texts = [item["text"] for turn in data["turns"] for item in turn["items"]]
                                assert texts == [target_names[target]], texts
                                metrics["transcript"].append((time.monotonic() - begin) * 1000)
                                counts["transcript"] += 1
                            elif response.status_code not in (409, 503):
                                raise ValueError("transcript status " + str(response.status_code))
                    if iteration % 15 == 0 and args.users > 1:
                        foreign = next(t for t in target_names if t not in ids)
                        denied = await client.get(f"/api/v2/targets/{foreign}/threads")
                        assert denied.status_code in (403, 404), denied.status_code
                        counts["isolation"] += 1
                    iteration += 1
                    await asyncio.sleep(args.interval)
            except Exception as exc:
                fail(f"HTTP fixture: {type(exc).__name__}: {str(exc)[:160]}")

        async def browser_events(token, identity, ids):
            incoming = asyncio.Queue()
            await incoming.put({"type": "websocket.connect"})

            async def send(message):
                if message["type"] == "websocket.send":
                    data = json.loads(message["text"])
                    assert set(data["targets"]) <= set(ids)
                    counts["events"] += 1
                    now = time.monotonic()
                    for target, value in data["targets"].items():
                        begin = revision_times.get((target, value["epoch"], value["revision"]))
                        if begin is not None:
                            metrics["events"].append((now - begin) * 1000)
                elif message["type"] == "websocket.close" and not stop.is_set():
                    raise RuntimeError("unexpected websocket close")

            scope = {
                "type": "websocket",
                "asgi": {"version": "3.0"},
                "scheme": "wss",
                "path": "/api/v2/events",
                "raw_path": b"/api/v2/events",
                "query_string": b"",
                "root_path": "",
                "headers": [
                    (b"host", b"localhost:6202"),
                    (b"origin", ORIGIN.encode()),
                    (b"cookie", f"{COOKIE}={token}".encode()),
                ],
                "client": ("127.0.0.1", 12345),
                "server": ("localhost", 6202),
                "subprotocols": ["codex-rc-v2", "device." + identity.device_id],
            }
            task = asyncio.create_task(app(scope, incoming.get, send))
            done = asyncio.create_task(stop.wait())
            try:
                completed, _ = await asyncio.wait({done, task}, return_when=asyncio.FIRST_COMPLETED)
                if task in completed and not stop.is_set():
                    task.result()
                    raise RuntimeError("fixture event stream ended early")
                await incoming.put({"type": "websocket.disconnect", "code": 1000})
                await asyncio.wait_for(task, 10)
            except Exception as exc:
                fail(f"WebSocket fixture: {type(exc).__name__}: {str(exc)[:160]}")
            finally:
                done.cancel()
                await asyncio.gather(done, return_exceptions=True)
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        async def reconnect(devices, target, previous_epoch):
            wires.pop(target_names[target], None)
            # The temporary connector device has fresh authentication; avoid
            # modifying the credentials of concurrent browser requests.
            owner = devices[0][2]
            token = str(uuid4())
            device = repo.issue(owner.user_id, "synthetic-hash", auth.digest(token), time.time() + 120)
            try:
                async with httpx.AsyncClient(
                    base_url=ORIGIN,
                    headers={"origin": ORIGIN, "x-rc-device": device},
                    cookies={COOKIE: token},
                    transport=httpx.ASGITransport(app=app),
                ) as connector:
                    reply = await connector.post(
                        f"/api/v2/targets/{target}/connect",
                        json={"method": "password", "password": "synthetic", "operationId": str(uuid4())},
                    )
                    assert reply.status_code == 202, reply.status_code
                    async with asyncio.timeout(10):
                        while target not in runtime.active or not runtime.active[target].online:
                            await asyncio.sleep(0.03)
                    assert runtime.active[target].manager.epoch != previous_epoch
                    stale = await connector.post(
                        f"/api/v2/targets/{target}/threads/{UUID(int=1)}/messages",
                        json={
                            "operationId": str(uuid4()),
                            "connectionEpoch": previous_epoch,
                            "text": "synthetic stale operation",
                            "expectedTurnId": None,
                        },
                    )
                    assert stale.status_code == 409 or (
                        stale.status_code == 200 and stale.json()["state"] == "rejected"
                    ), stale.status_code
                    counts["staleWrites"] += 1
            finally:
                repo.revoke(owner.user_id, device)

        async def faults():
            n = 0
            while not stop.is_set():
                await asyncio.sleep(args.fault_interval)
                if stop.is_set():
                    break
                for entry in tuple(runtime.active.values()):
                    # Coalesced revision changes drive one owner-specific WS snapshot.
                    entry.manager.last_seq += 1
                    revision_times[(entry.target, entry.manager.epoch, entry.manager.last_seq)] = (
                        time.monotonic()
                    )
                for key, timestamp in list(revision_times.items()):
                    if timestamp < time.monotonic() - 300:
                        del revision_times[key]
                devices, ids = owners[n % len(owners)]
                target = ids[n % len(ids)]
                if n and n % args.restart_every == 0:
                    epochs = {t: e.manager.epoch for t, e in runtime.active.items()}
                    await runtime.close()
                    assert not runtime.active
                    for group, targets in owners:
                        for t in targets:
                            await reconnect(group, t, epochs[t])
                    counts["runtimeRestarts"] += 1
                elif old := runtime.active.get(target):
                    epoch = old.manager.epoch
                    await wires[target_names[target]].close()
                    async with asyncio.timeout(10):
                        while target in runtime.active:
                            await asyncio.sleep(0.03)
                    await reconnect(devices, target, epoch)
                    counts["faults"] += 1
                # Revocation probe uses a disposable independent fixture device.
                token = str(uuid4())
                owner = devices[0][2]
                device = repo.issue(owner.user_id, "synthetic-hash", auth.digest(token), time.time() + 120)
                async with httpx.AsyncClient(
                    base_url=ORIGIN,
                    headers={"origin": ORIGIN, "x-rc-device": device},
                    cookies={COOKIE: token},
                    transport=httpx.ASGITransport(app=app),
                ) as probe:
                    assert (await probe.get("/api/v2/diagnostics")).status_code == 200
                    repo.revoke(owner.user_id, device)
                    assert (await probe.get("/api/v2/diagnostics")).status_code == 401
                    counts["revocations"] += 1
                n += 1

        tasks = []
        for devices, ids in owners:
            for offset, (client, token, identity) in enumerate(devices):
                tasks.extend(
                    [
                        asyncio.create_task(browser_http(client, ids, offset)),
                        asyncio.create_task(browser_events(token, identity, ids)),
                    ]
                )
        fault_task = asyncio.create_task(faults())
        try:
            while not stop.is_set() and time.monotonic() - started < args.seconds:
                if fault_task.done():
                    fault_task.result()
                    break
                report()
                await asyncio.sleep(min(5, args.seconds))
        except Exception as exc:
            fail(f"load fixture: {type(exc).__name__}: {str(exc)[:160]}")
        finally:
            stop.set()
            fault_task.cancel()
            await asyncio.gather(fault_task, return_exceptions=True)
            await asyncio.gather(*tasks)
            await runtime.close()
            for client in clients:
                await client.aclose()
            report(final=True)
    return 1 if errors else 0


def baseline_ready(result):
    """Only a full successful baseline admits the 72-hour candidate."""
    if result.get("errors"):
        raise ValueError("Baseline reported errors; candidate will not start.")
    if not result.get("complete"):
        return False
    if (
        result.get("durationSeconds", 0) < 86400
        or result.get("elapsedSeconds", 0) < 86400
        or result.get("users") != 5
        or result.get("targets") != 10
        or result.get("metadata", 0) < 1000
        or result.get("browserClients") != 10
        or any(
            result.get("counts", {}).get(k, 0) <= 0
            for k in (
                "catalog",
                "transcript",
                "events",
                "isolation",
                "faults",
                "revocations",
                "staleWrites",
                "runtimeRestarts",
            )
        )
    ):
        raise ValueError("Baseline does not meet the planned capacity and duration gates.")
    return True


async def wait_for_baseline(path):
    deadline = time.monotonic() + 180
    while True:
        if path.is_file():
            data = json.loads(path.read_text())
            if baseline_ready(data):
                return
            if time.time() - path.stat().st_mtime > 180:
                raise RuntimeError("Baseline stopped updating before completion; candidate will not start.")
        elif time.monotonic() >= deadline:
            raise RuntimeError("Baseline result unavailable; candidate will not start.")
        await asyncio.sleep(30)


async def execute(args):
    if args.after_baseline:
        await wait_for_baseline(args.after_baseline)
    return await run(args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--users", type=int, default=5)
    parser.add_argument("--threads", type=int, default=100)
    parser.add_argument("--interval", type=float, default=1.5)
    parser.add_argument("--fault-interval", type=float, default=180)
    parser.add_argument("--restart-every", type=int, default=12)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument(
        "--after-baseline", type=Path, help="Wait for a successful full 24h baseline before running."
    )
    args = parser.parse_args()
    if (
        not 1 <= args.users <= 5
        or not 1 <= args.threads <= 500
        or args.seconds < 10
        or args.interval < 0.5
        or args.fault_interval < 30
        or args.restart_every < 1
    ):
        parser.error("Invalid isolated test dimensions.")
    if args.after_baseline and (
        args.seconds < 259200
        or args.users != 5
        or args.threads < 100
        or args.after_baseline.resolve() == args.result.resolve()
    ):
        parser.error("Candidate after baseline requires 72h, full capacity, and a distinct result file.")
    raise SystemExit(asyncio.run(execute(args)))


if __name__ == "__main__":
    main()
