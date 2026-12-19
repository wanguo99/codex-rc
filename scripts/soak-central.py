#!/usr/bin/env python3
"""Multi-owner ASGI load test using only in-memory synthetic Codex transports."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import tempfile
import time
from collections import deque
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from soak_evidence import DeliveryLedger, PULSE_SECONDS, SCHEMA, baseline_ready, check_coverage, require_build
from soak_metrics import Observations, Samples, build_context, stop_sampler
from codex_rc import __version__
from codex_rc.central.config import CentralConfig
from codex_rc.central.web import create_central_app
from codex_rc.central.tab_sessions import COOKIE_PREFIX, TAB_PREFIX

SLOT = "e" * 32
COOKIE = COOKIE_PREFIX + SLOT
TAB = TAB_PREFIX + SLOT

ORIGIN = "https://localhost:6202"


def load_settings(args):
    return {
        "users": args.users,
        "targets": args.users * 2,
        "metadata": args.users * 2 * args.threads,
        "browserClients": args.users * 2,
        "intervalSeconds": args.interval,
        "slowTargetMs": args.slow_target_ms,
        "faultIntervalSeconds": args.fault_interval,
        "restartEvery": args.restart_every,
    }


def atomic_report(path, payload):
    # Create with private permissions before writing, even when the caller's umask is permissive.
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as output:
        tmp = Path(output.name)
        try:
            json.dump(payload, output, indent=2, allow_nan=False)
            output.write("\n")
            output.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


async def run(args, obs, baseline_id):
    from soak_fixture import central_targets

    run_id = str(uuid4())
    metrics = {name: Samples(maxlen=10000) for name in ("catalog", "transcript", "events")}
    errors = deque(maxlen=20)
    counts = {
        name: 0
        for name in (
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
        elapsed = time.monotonic() - started
        observations = obs.report(metrics)
        latency = observations["latency"]
        payload = {
            "schemaVersion": SCHEMA,
            "runId": run_id,
            "baselineRunId": baseline_id,
            "startedAt": started_at,
            "finishedAt": time.time() if final else None,
            "version": __version__,
            "elapsedSeconds": round(elapsed, 3),
            "durationSeconds": args.seconds,
            "complete": False,
            **load_settings(args),
            "rssMiB": obs.rss(),
            "peakRssMiB": obs.peak_rss,
            "cpuSeconds": observations["cpuSeconds"],
            "counts": counts | {name: latency[name]["totalObserved"] for name in metrics},
            "p95Ms": {name: latency[name]["p95"] for name in metrics},
            "delivery": ledger.summary(),
            "clients": ledger.clients,
            "observer": "ASGI",
            "observations": observations,
        }
        if final and not errors:
            try:
                if elapsed < args.seconds:
                    raise ValueError("Stopped early")
                if args.seconds >= 86400 and observations["build"] != build_context():
                    raise ValueError("Build changed during the measurement")
                check_coverage(payload)
                payload["complete"] = True
            except ValueError as exc:
                fail(str(exc))
        payload["errors"] = list(errors)
        atomic_report(args.result, payload)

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

        if args.seconds >= 86400 and obs.build != build_context():
            raise ValueError("Candidate changed before startup")
        started = obs.started = time.monotonic()
        started_at = time.time()
        obs.cpu = time.process_time()
        obs.http = obs.limited = 0
        obs.initial_rss = obs.peak_rss = obs.rss()
        sampler = asyncio.create_task(obs.sample(repo.db))
        ledger = DeliveryLedger([ids for devices, ids in owners for _ in devices], metrics["events"])
        fault_versions = dict.fromkeys(target_names, 0)
        interrupted = set()

        async def measured_read(index, name, targets, url, parse):
            stats = ledger.clients[index][name]
            stats["attempts"] += 1
            versions = {t: fault_versions[t] for t in targets}
            affected = interrupted.intersection(targets)
            begin = time.monotonic()
            try:
                response = await clients[index].get(url)
                affected.update(t for t in targets if fault_versions[t] != versions[t])
                if response.status_code != 200:
                    if response.status_code in (409, 503) and affected:
                        stats["plannedFaults"] += 1
                        return None
                    raise ValueError(f"{name} status {response.status_code}")
                value, empty = parse(response.json())
                if empty:
                    stats["empty"] += 1
                    if not empty <= affected:
                        raise ValueError(f"Unexpected empty {name}")
                    stats["plannedFaults"] += 1
                    return None
                stats["valid"] += 1
                metrics[name].append((time.monotonic() - begin) * 1000)
                return value
            except Exception:
                stats["errors"] += 1
                raise

        async def browser_http(index, client, ids, offset):
            def catalog(data):
                groups = data["items"]
                missing = set(ids)
                empty = set()
                for group in groups:
                    target = group["targetId"]
                    if target not in missing or group["label"] != target_names[target]:
                        raise ValueError("Unexpected catalog scope")
                    missing.remove(target)
                    page = group["page"]
                    if not page or not page["threads"]:
                        empty.add(target)
                    elif page["targetId"] != target or not all(
                        row["title"].startswith(group["label"]) for row in page["threads"]
                    ):
                        raise ValueError("Wrong catalog ownership")
                return groups, empty | missing

            def transcript(data):
                if data["targetId"] != target or data["threadId"] != row["id"]:
                    raise ValueError("Unexpected transcript scope")
                texts = [item["text"] for turn in data["turns"] for item in turn["items"]]
                if texts and texts != [target_names[target]]:
                    raise ValueError("Wrong transcript ownership")
                return True, set() if texts else {target}

            iteration = 0
            try:
                while not stop.is_set():
                    await ready.wait()
                    if stop.is_set():
                        break
                    groups = await measured_read(
                        index,
                        "catalog",
                        ids,
                        TAB + "/threads",
                        catalog,
                    )
                    if groups:
                        group = groups[(iteration + offset) % len(groups)]
                        target = group["targetId"]
                        threads = group["page"]["threads"]
                        row = threads[(iteration + offset) % len(threads)]
                        await measured_read(
                            index,
                            "transcript",
                            [target],
                            f"{TAB}/targets/{target}/threads/{row['id']}/transcript",
                            transcript,
                        )
                    if iteration % 15 == 0 and args.users > 1:
                        foreign = next(t for t in target_names if t not in ids)
                        denied = await client.get(f"{TAB}/targets/{foreign}/threads")
                        assert denied.status_code in (403, 404), denied.status_code
                        counts["isolation"] += 1
                    iteration += 1
                    await pause(args.interval)
            except Exception as exc:
                fail(f"HTTP fixture: {type(exc).__name__}: {str(exc)[:160]}")

        async def browser_events(index, token, identity):
            while not stop.is_set():
                await ready.wait()
                if not stop.is_set():
                    await event_connection(index, token, identity, restarting)

        async def event_connection(index, token, identity, generation):
            incoming = asyncio.Queue()
            await incoming.put({"type": "websocket.connect"})

            async def send(message):
                if message["type"] == "websocket.send":
                    data = json.loads(message["text"])
                    if data["type"] != "targets.changed" or data["schemaVersion"] != 2:
                        raise ValueError("Wrong event envelope")
                    ledger.observe(index, data["targets"], time.monotonic())
                elif message["type"] == "websocket.close" and not (stop.is_set() or generation.is_set()):
                    raise RuntimeError("unexpected websocket close")

            scope = {
                "type": "websocket",
                "asgi": {"version": "3.0"},
                "scheme": "wss",
                "path": TAB + "/events",
                "raw_path": (TAB + "/events").encode(),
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
                ledger.disconnect(index)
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
                        f"{TAB}/targets/{target}/connect",
                        json={"method": "password", "password": "synthetic", "operationId": str(uuid4())},
                    )
                    assert reply.status_code == 202, reply.status_code
                    async with asyncio.timeout(10):
                        while target not in runtime.active or not runtime.active[target].online:
                            await asyncio.sleep(0.03)
                    assert runtime.active[target].manager.epoch != previous_epoch
                    obs.record("targetReconnect", (time.monotonic() - began) * 1000)
                    stale = await connector.post(
                        f"{TAB}/targets/{target}/threads/{UUID(int=1)}/messages",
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

        async def pause(seconds):
            try:
                async with asyncio.timeout(seconds):
                    await stop.wait()
            except TimeoutError:
                pass

        async def pulse(burst):
            async with asyncio.timeout(12):
                while True:
                    epochs = {t: e.manager.epoch for t, e in runtime.active.items() if e.online}
                    if len(epochs) == len(target_names) and ledger.ready(epochs):
                        break
                    await asyncio.sleep(0.02)
            for target, epoch in epochs.items():
                wire = wires[target_names[target]]
                for remaining in reversed(range(3 if burst else 1)):
                    # No await between observing the device set, enqueueing, and registering its position.
                    when = time.monotonic()
                    revision = wire.notify_usage()
                    ledger.expect(target, epoch, revision, when, burst=remaining > 0)
            try:
                async with asyncio.timeout(8):
                    while ledger.pending:
                        await asyncio.sleep(0.02)
            except TimeoutError as exc:
                ledger.timeout()
                raise RuntimeError("Authorized devices missed a WebSocket event") from exc

        async def faults():
            nonlocal app, repo, auth, runtime, restarting
            n = round_number = 0
            next_pulse = started
            next_fault = started + args.fault_interval
            while not stop.is_set():
                now = time.monotonic()
                # Schedule only inside the measurement interval. A fault due
                # exactly at shutdown would have no receiving devices left.
                if now >= started + args.seconds:
                    await stop.wait()
                    break
                if next_pulse <= now:
                    await pulse(round_number % 4 == 2)
                    round_number += 1
                    next_pulse = time.monotonic() + PULSE_SECONDS
                    continue
                if now < next_fault:
                    await pause(min(next_pulse, next_fault) - now)
                    continue
                devices, ids = owners[n % len(owners)]
                target = ids[(n // len(owners)) % len(ids)]
                restart = n and n % args.restart_every == 0
                interrupted.update(target_names if restart else [target])
                for item in interrupted:
                    fault_versions[item] += 1
                obs.fault("runtimeRestart" if restart else "targetDisconnect")
                if restart:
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
                        while target in runtime.active or any(
                            target in snapshot for snapshot in ledger.snapshots if snapshot
                        ):
                            await asyncio.sleep(0.03)
                    await reconnect(devices, target, epoch)
                    counts["faults"] += 1
                else:
                    raise RuntimeError("Target was offline outside planned fault")
                interrupted.clear()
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
                    assert (await probe.get(TAB + "/diagnostics")).status_code == 200
                    repo.revoke(owner.user_id, device)
                    assert (await probe.get(TAB + "/diagnostics")).status_code == 401
                    counts["revocations"] += 1
                n += 1
                next_fault = started + (n + 1) * args.fault_interval
                next_pulse = time.monotonic()

        tasks = []
        for devices, ids in owners:
            for offset, (client, token, identity) in enumerate(devices):
                index = len(tasks) // 2
                tasks.extend(
                    [
                        asyncio.create_task(browser_http(index, client, ids, offset)),
                        asyncio.create_task(browser_events(index, token, identity)),
                    ]
                )
        fault_task = asyncio.create_task(faults())
        monitored = [sampler, fault_task, *tasks]
        try:
            while not stop.is_set() and time.monotonic() - started < args.seconds:
                report()
                done, _ = await asyncio.wait(
                    monitored,
                    timeout=max(0, min(5, started + args.seconds - time.monotonic())),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if done:
                    break
        except asyncio.CancelledError:
            fail("Run interrupted")
            raise
        finally:
            stop.set()
            # Drain any started injection or restart, never discard its missing deliveries.
            try:
                async with asyncio.timeout(45):
                    await asyncio.gather(fault_task, *tasks, return_exceptions=True)
            except TimeoutError:
                fail("Shutdown timed out")
            await asyncio.gather(stop_sampler(sampler), return_exceptions=True)
            for task in monitored:
                if not task.cancelled() and (error := task.exception()) is not None:
                    fail(f"Load task failed: {type(error).__name__}: {str(error)[:120]}")
            await runtime.close()
            for client in clients:
                await client.aclose()
            if runtime.active or app.state.central_user_watchers:
                fail("Runtime or device subscriptions leaked")
            report(final=True)
    return 1 if errors else 0


async def execute(args):
    obs = Observations()
    baseline_id = None
    if args.seconds >= 86400:
        require_build(obs.build)
    if args.after_baseline:
        data = json.loads(args.after_baseline.read_text())
        baseline_ready(data, build=obs.build, settings=load_settings(args))
        baseline_id = data["runId"]
    return await run(args, obs, baseline_id)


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
        "--after-baseline", type=Path, help="Require a completed matching 24h baseline before running."
    )
    args = parser.parse_args()
    if (
        not 0 <= args.slow_target_ms <= 3000
        or not 1 <= args.users <= 5
        or not 1 <= args.threads <= 500
        or args.seconds < 10
        or not math.isfinite(args.interval)
        or not math.isfinite(args.fault_interval)
        or args.interval < 0.5
        or args.fault_interval < 30
        or args.restart_every < 1
    ):
        parser.error("Invalid isolated test dimensions.")
    if args.seconds >= 259200 and not args.after_baseline:
        parser.error("A 72h candidate requires --after-baseline.")
    if args.seconds >= 86400 and (
        args.users != 5
        or args.threads < 100
        or args.interval > 1.5
        or args.fault_interval > 180
        or args.restart_every > 12
    ):
        parser.error("Formal evidence requires full load, polling and fault coverage.")
    if args.after_baseline and (
        args.seconds < 259200
        or args.users != 5
        or args.threads < 100
        or args.after_baseline.resolve() == args.result.resolve()
    ):
        parser.error("Candidate after baseline requires 72h, full capacity, and a distinct result file.")
    try:
        raise SystemExit(asyncio.run(execute(args)))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
