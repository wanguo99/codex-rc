#!/usr/bin/env python3
"""Isolated synthetic load/soak test; does not connect to Codex, FRP, or public endpoints."""

from __future__ import annotations

import argparse
import asyncio
from collections import deque
import json
import os
from pathlib import Path
from statistics import quantiles
import time
from uuid import uuid4

import httpx

from codex_rc import __version__
from codex_rc.config import Config
from codex_rc.events import state_event
from codex_rc.sessions import SessionManager, ThreadState
from codex_rc.web import create_app

ORIGIN = "https://localhost:6201"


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
    password = "synthetic-" + str(uuid4())
    config = Config(
        Path("/unused"), password, frozenset({ORIGIN}), Path("/unused"), Path("/unused"), Path("/unused")
    )
    manager = SessionManager(config.socket)
    manager.connected = manager.synchronized = True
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
                        {"id": f"{n}-message", "type": "agentMessage", "text": "Synthetic output " * 100}
                    ],
                }
            )
        manager.states[ident] = s
        manager.verified.add(ident)
    app = create_app(config, manager, autostart=False)
    transport = httpx.ASGITransport(app=app)
    state_latency = deque(maxlen=50000)
    detail_latency = deque(maxlen=50000)
    event_latency = deque(maxlen=50000)
    count = 0
    errors = 0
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
            "errors": errors,
            "stateP95Ms": p95(state_latency),
            "detailP95Ms": p95(detail_latency),
            "eventProjectionP95Ms": p95(event_latency),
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
        nonlocal count, errors
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN, timeout=10) as client:
            response = await client.post(
                "/api/login", json={"password": password}, headers={"Origin": ORIGIN}
            )
            response.raise_for_status()
            i = index
            while time.monotonic() < deadline:
                for path, samples in (
                    ("/api/v1/state", state_latency),
                    (f"/api/v1/threads/{ids[i % len(ids)]}", detail_latency),
                ):
                    before = time.perf_counter()
                    try:
                        response = await client.get(path)
                        response.raise_for_status()
                        content = response.json()
                        if path.endswith("/state") and len(content["threads"]) != args.threads:
                            errors += 1
                    except (httpx.HTTPError, ValueError, KeyError):
                        errors += 1
                    samples.append((time.perf_counter() - before) * 1000)
                    count += 1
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
                                {"id": "message", "type": "agentMessage", "text": "Synthetic update " * 80}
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

    try:
        await asyncio.gather(*(browser(i) for i in range(args.devices)), events(), monitor())
        data = checkpoint(True)
        return 1 if data["errors"] or (data["stateP95Ms"] or 0) > 200 else 0
    finally:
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
