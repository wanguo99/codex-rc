#!/usr/bin/env python3
"""Isolated synthetic load/soak test; does not connect to Codex, FRP, or public endpoints."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from statistics import quantiles
import time
import tempfile
from uuid import uuid4

import httpx

from codex_rc import __version__
from codex_rc.config import Config
from codex_rc.events import state_event
from codex_rc.sessions import SessionManager, ThreadState
from codex_rc.web import create_app

ORIGIN = "https://localhost:6201"


class SyntheticRpc:
    """Model only the read-only history protocol; no sockets or real Codex data."""

    def __init__(self, manager):
        self.manager = manager

    async def call(self, method, params):
        if method == "thread/queue/list":
            await asyncio.sleep(0.001)
            return {
                "data": [
                    {"id": "queued-fixture", "input": [{"type": "text", "text": "Synthetic queued prompt"}]}
                ],
                "nextCursor": None,
            }
        if method != "thread/items/list":
            raise RuntimeError("Unexpected synthetic RPC method")
        await asyncio.sleep(0.001)
        state = self.manager.states[params["threadId"]]
        rows = []
        for turn in reversed(list(state.turns.values())):
            if params.get("turnId") and params["turnId"] != turn["id"]:
                continue
            for item in reversed(turn["items"]):
                raw = item.copy()
                if item["type"] == "commandExecution":
                    raw.update(command=item["text"], aggregatedOutput=item.get("output", ""))
                rows.append({"turnId": turn["id"], "item": raw})

        def anchor(row):
            return json.dumps([row["turnId"], row["item"]["id"]])

        start = (
            next((i for i, row in enumerate(rows) if anchor(row) == params["cursor"]), len(rows))
            if params.get("cursor")
            else 0
        )
        end = min(start + params["limit"], len(rows))
        return {"data": rows[start:end], "nextCursor": anchor(rows[end]) if end < len(rows) else None}


def rss_mib():
    try:
        return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1048576
    except (OSError, ValueError, IndexError):
        return None


def p95(samples):
    if not samples:
        return None
    return round(quantiles(samples, n=100, method="inclusive")[94] if len(samples) > 1 else samples[0], 2)


async def test(args):
    from soak_metrics import Observations

    obs = Observations()
    with tempfile.TemporaryDirectory(prefix="codex-rc-load-") as directory:
        return await run(args, Path(directory), obs)


async def run(args, root, obs):
    from soak_metrics import Samples, stop_sampler

    password = "synthetic-" + str(uuid4())
    config = Config(
        root / "synthetic.sock",
        password,
        frozenset({ORIGIN}),
        root,
        root,
        root,
        session_db=root / "fixture.sqlite3",
    )
    manager = SessionManager(config.socket)
    manager.connected = manager.synchronized = True
    manager.rpc = SyntheticRpc(manager)
    ids = [f"fixture-{n}" for n in range(args.threads)]
    for ident in ids:
        s = ThreadState(
            ident,
            {
                "id": ident,
                "name": "Synthetic session",
                "status": {"type": "idle"},
                "cwd": "/fixture/project",
                "canAcceptDirectInput": True,
                "updatedAt": 1,
            },
            attached=True,
        )
        for n in range(5):
            s.absorb_turn(
                {
                    "id": f"turn-{n}",
                    "status": "completed",
                    "items": [
                        {
                            "id": f"{n}-tool",
                            "type": "commandExecution",
                            "command": "fixture",
                            "aggregatedOutput": "Synthetic output " * 200,
                        },
                        {"id": f"{n}-message", "type": "agentMessage", "text": "Synthetic output " * 100},
                    ],
                }
            )
        manager.states[ident] = s
        manager.verified.add(ident)
    app = create_app(config, manager, autostart=False)
    transport = httpx.ASGITransport(app=app)
    state_latency = Samples(maxlen=50000)
    detail_latency = Samples(maxlen=50000)
    event_latency = Samples(maxlen=50000)
    history_latency = Samples(maxlen=20000)
    activity_latency = Samples(maxlen=20000)
    search_latency = Samples(maxlen=20000)
    queue_latency = Samples(maxlen=20000)
    count = 0
    errors = 0
    expected_unavailable = 0
    disconnects = 0
    peak = rss_mib()
    initial = peak
    start = time.monotonic()
    deadline = start + args.seconds

    def report(done=False):
        nonlocal peak
        rss = rss_mib()
        peak = max(peak or 0, rss or 0)
        return {
            "synthetic": True,
            "version": __version__,
            "finished": done,
            "elapsedSeconds": round(time.monotonic() - start, 2),
            "targetSeconds": args.seconds,
            "threads": args.threads,
            "devices": args.devices,
            "requests": count,
            "observer": "ASGI",
            "intervalSeconds": args.interval,
            "observations": obs.report(
                {"state": state_latency, "eventProjection": event_latency, "catalogDetail": detail_latency}
            ),
            "errors": errors,
            "expectedUnavailable": expected_unavailable,
            "syntheticDisconnects": disconnects,
            "stateP95Ms": p95(state_latency),
            "detailP95Ms": p95(detail_latency),
            "eventProjectionP95Ms": p95(event_latency),
            "historyP95Ms": p95(history_latency),
            "activityP95Ms": p95(activity_latency),
            "searchP95Ms": p95(search_latency),
            "queueP95Ms": p95(queue_latency),
            "initialRssMiB": round(initial, 2) if initial is not None else None,
            "currentRssMiB": round(rss, 2) if rss is not None else None,
            "peakRssMiB": round(peak, 2),
        }

    def checkpoint(done=False):
        data = report(done)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            tmp = args.output.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2))
            os.replace(tmp, args.output)
        if done:
            print(json.dumps(data, indent=2))
        return data

    async def browser(index):
        nonlocal count, errors, expected_unavailable
        async with httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, timeout=10, event_hooks={"response": [obs.response]}
        ) as client:
            response = await client.post(
                "/api/login", json={"password": password, "remember": True}, headers={"Origin": ORIGIN}
            )
            response.raise_for_status()
            i = index

            async def read(path, samples, body=None):
                nonlocal count, errors, expected_unavailable
                before, epoch = time.perf_counter(), manager.epoch
                connected = manager.connected
                try:
                    response = (
                        await client.get(path)
                        if body is None
                        else await client.post(path, json=body, headers={"Origin": ORIGIN})
                    )
                    if response.status_code == 409 and (
                        not connected or not manager.connected or epoch != manager.epoch
                    ):
                        expected_unavailable += 1
                        return None
                    response.raise_for_status()
                    data = response.json()
                    if path.endswith("/state") and len(data["threads"]) != args.threads:
                        errors += 1
                    if "view=messages" in path:
                        items = [item for turn in data["turns"] for item in turn["items"]]
                        if len(items) > 30 or any(
                            item["type"] not in ("userMessage", "agentMessage") for item in items
                        ):
                            errors += 1
                    if "/activity" in path and (
                        len(data["items"]) > 30
                        or any(item["type"] in ("userMessage", "agentMessage") for item in data["items"])
                    ):
                        errors += 1
                    if path.endswith("/history-search") and (
                        data["scanned"] > 20
                        or any(m["role"] not in {"agent", "user"} for m in data["matches"])
                    ):
                        errors += 1
                    if path.endswith("/queue") and (not data["available"] or len(data["snapshot"]) != 32):
                        errors += 1
                    return data
                except (httpx.HTTPError, ValueError, KeyError):
                    errors += 1
                    return None
                finally:
                    samples.append((time.perf_counter() - before) * 1000)
                    count += 1

            while time.monotonic() < deadline:
                path = f"/api/v1/threads/{ids[i % len(ids)]}"
                await read("/api/v1/state", state_latency)
                detail = await read(path + "?itemLimit=30&view=messages", detail_latency)
                if i % 5 == 0:
                    await read(path + "/transcript?limit=30&view=messages", history_latency)
                if i % 10 == 0 and detail and detail["turns"]:
                    turn_id = detail["turns"][-1]["id"]
                    await read(path + f"/turns/{turn_id}/activity?limit=30", activity_latency)
                if i % 8 == 0:
                    await read(path + "/history-search", search_latency, {"query": "Synthetic"})
                if i % 7 == 0:
                    await read(path + "/queue", queue_latency)
                i += 1
                await asyncio.sleep(args.interval)

    async def events():
        seq = 0
        previous = manager.state()
        while time.monotonic() < deadline:
            ident = ids[seq % len(ids)]
            turn = "stream-" + str(seq // len(ids))
            seq += 1
            before = time.perf_counter()
            manager.event(
                {
                    "method": "turn/completed",
                    "params": {
                        "threadId": ident,
                        "turn": {
                            "id": turn,
                            "status": "completed",
                            "items": [
                                {
                                    "id": "tool",
                                    "type": "commandExecution",
                                    "command": "fixture",
                                    "aggregatedOutput": "Synthetic output " * 200,
                                },
                                {"id": "message", "type": "agentMessage", "text": "Synthetic update " * 80},
                            ],
                        },
                    },
                },
                seq,
            )
            current = manager.state()
            state_event(previous, current)
            previous = current
            event_latency.append((time.perf_counter() - before) * 1000)
            await asyncio.sleep(max(0.1, args.interval / 2))

    async def monitor():
        while time.monotonic() < deadline:
            checkpoint()
            await asyncio.sleep(min(60, max(0.1, deadline - time.monotonic())))

    async def disconnects_task():
        nonlocal disconnects
        while time.monotonic() < deadline:
            await asyncio.sleep(min(30, max(0.1, deadline - time.monotonic())))
            if time.monotonic() >= deadline:
                break
            manager.connected = manager.synchronized = False
            manager.on_disconnect()
            manager.changed()
            disconnects += 1
            began = time.monotonic()
            obs.fault("targetDisconnect")
            await asyncio.sleep(0.3)
            manager.epoch = str(uuid4())
            manager.connected = manager.synchronized = True
            manager.changed()
            obs.record("targetReconnect", (time.monotonic() - began) * 1000)

    sampler = asyncio.create_task(obs.sample(app.state.auth.db, False))
    try:
        await asyncio.gather(
            *(browser(i) for i in range(args.devices)), events(), monitor(), disconnects_task()
        )
        data = checkpoint(True)
        return 1 if data["errors"] or (data["stateP95Ms"] or 0) > 200 else 0
    finally:
        await stop_sampler(sampler)
        app.state.auth.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--threads", type=int, default=30)
    parser.add_argument("--devices", type=int, default=5)
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if (
        not 1 <= args.threads <= 100
        or not 1 <= args.devices <= 20
        or args.seconds < 1
        or args.interval < 0.25
    ):
        parser.error("Use 1–100 synthetic threads, 1–20 devices, at least one second and interval >= 0.25.")
    raise SystemExit(asyncio.run(test(args)))


if __name__ == "__main__":
    main()
