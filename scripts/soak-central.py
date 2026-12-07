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

import httpx
from codex_rc import __version__
from codex_rc.central.config import CentralConfig
from codex_rc.central.web import COOKIE, create_central_app

ORIGIN = "https://localhost:6202"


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
    from soak_fixture import central_targets
    from soak_metrics import Observations, Samples, stop_sampler

    obs = Observations()
    started = time.monotonic()
    cpu = time.process_time()
    metrics = {name: Samples(maxlen=10000) for name in ("catalog", "transcript", "events")}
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
            "observer": "ASGI",
            "intervalSeconds": args.interval,
            "slowTargetMs": args.slow_target_ms,
            "observations": obs.report(metrics),
        }
        tmp = args.result.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n")
        tmp.chmod(0o600)
        tmp.replace(args.result)

    with tempfile.TemporaryDirectory(prefix="codex-rc-central-soak-") as directory:
        root = Path(directory)
        config = CentralConfig(
            root / "central.sqlite3", os.urandom(32), frozenset({ORIGIN}), root, root, root
        )
        app = create_central_app(config)
        ready = asyncio.Event()
        ready.set()
        restarting = asyncio.Event()

        async def dispatch(scope, receive, send):
            await ready.wait()
            await app(scope, receive, send)

        repo, auth, runtime = app.state.repository, app.state.auth, app.state.connections
        owners, clients, target_names, wires = await central_targets(
            app, ORIGIN, args.users, args.threads, args.seconds, args.slow_target_ms, obs.response, dispatch
        )

        started = time.monotonic()
        cpu = time.process_time()
        obs.started, obs.cpu = started, cpu
        obs.http = obs.limited = 0
        obs.initial_rss = obs.peak_rss = obs.rss()
        sampler = asyncio.create_task(obs.sample(repo.db, True))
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
            while not stop.is_set():
                await ready.wait()
                if not stop.is_set():
                    await event_connection(token, identity, ids, restarting)

        async def event_connection(token, identity, ids, generation):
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
                elif message["type"] == "websocket.close" and not (stop.is_set() or generation.is_set()):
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
            reset = asyncio.create_task(generation.wait())
            try:
                completed, _ = await asyncio.wait({done, reset, task}, return_when=asyncio.FIRST_COMPLETED)
                if task in completed:
                    task.result()
                    if not (stop.is_set() or generation.is_set()):
                        raise RuntimeError("fixture event stream ended early")
                await incoming.put({"type": "websocket.disconnect", "code": 1000})
                await asyncio.wait_for(task, 10)
            except Exception as exc:
                fail(f"WebSocket fixture: {type(exc).__name__}: {str(exc)[:160]}")
            finally:
                done.cancel()
                reset.cancel()
                await asyncio.gather(done, reset, return_exceptions=True)
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        async def reconnect(devices, target, previous_epoch):
            began = time.monotonic()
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
                    event_hooks={"response": [obs.response]},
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
                    obs.record("targetReconnect", (time.monotonic() - began) * 1000)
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
            nonlocal app, repo, auth, runtime, restarting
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
                obs.fault("runtimeRestart" if n and n % args.restart_every == 0 else "targetDisconnect")
                if n and n % args.restart_every == 0:
                    epochs = {t: e.manager.epoch for t, e in runtime.active.items()}
                    # Shutdown is terminal. Recreate the ASGI application over the
                    # same isolated database and signing key, not a closed runtime.
                    ready.clear()
                    restarting.set()
                    try:
                        factory = runtime.transport_factory
                        await runtime.close()
                        assert not runtime.active
                        app = create_central_app(config)
                        repo, auth, runtime = app.state.repository, app.state.auth, app.state.connections
                        runtime.transport_factory = factory
                        for group, targets in owners:
                            for t in targets:
                                await reconnect(group, t, epochs[t])
                        counts["runtimeRestarts"] += 1
                    finally:
                        restarting = asyncio.Event()
                        ready.set()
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
                    event_hooks={"response": [obs.response]},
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
                if sampler.done():
                    sampler.result()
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
            await stop_sampler(sampler)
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
    parser.add_argument(
        "--slow-target-ms", type=int, default=0, help="Delay catalog RPCs on one synthetic target"
    )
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
        not 0 <= args.slow_target_ms <= 3000
        or not 1 <= args.users <= 5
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
