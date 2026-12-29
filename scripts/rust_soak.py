"""F24-109/110. Rust service load using disposable devices, private SSH and real clocks.

Run scripts/test_rust_soak.py BINARY --dist frontend/dist for an offline short check.
Use --seconds 86400 --result BASE, then --seconds 259200 --after-baseline BASE
--result FINAL on identical frozen inputs. Reports contain no cookies or message text.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack, ExitStack
import json
import os
from pathlib import Path
import socket
import tempfile
from time import monotonic
from unittest.mock import patch

from rust_soak_evidence import (
    CANDIDATE,
    DAY,
    DeliveryLedger,
    baseline_ready,
    build_context,
    dimensions,
    require,
    require_source,
)
from rust_soak_metrics import Measurements, save


async def parallel(*jobs):
    async with asyncio.TaskGroup() as group:
        for job in jobs:
            group.create_task(job)


class Run:
    def __init__(self, args, root, observations):
        from rust_cli import free_port

        self.args, self.root, self.obs = args, root, observations
        self.port = free_port()
        self.url = f"https://127.0.0.1:{self.port}"
        self.ledger = None
        self.sockets = AsyncExitStack()
        self.watchers = []

    def start(self):
        from rust_diff import start_rust

        initial, cert, db = self.process.enter_context(start_rust(self.root, self.port, self.args.binary))
        self.db, self.state = db, cert.parent
        self.obs.attach(self.args.binary)
        return initial

    async def watch(self, index, ws):
        from websockets.exceptions import ConnectionClosed

        require(ws.subprotocol == "codex-rc-v2", "Wrong WSS negotiation")
        try:
            async for raw in ws:
                frame = json.loads(raw)
                require(
                    frame["schemaVersion"] == 2
                    and frame["type"] == "targets.changed"
                    and set(frame) <= {"schemaVersion", "type", "targets", "transcriptRecoveryV1"},
                    "Unexpected WSS envelope",
                )
                self.ledger.observe(index, frame["targets"], monotonic())
            require(self.stopping, "Unexpected WSS close")
        except ConnectionClosed:
            if not self.stopping:
                raise
        finally:
            self.ledger.disconnect(index)

    async def open_feeds(self):
        from rust_fixture import workbench

        self.stopping = False
        for i, client in enumerate(self.devices):
            stream = workbench(client, self.url, self.state, client.headers["X-RC-Device"])
            ws = await self.sockets.enter_async_context(stream)
            self.watchers.append(self.tasks.create_task(self.watch(i, ws)))

    async def close_feeds(self):
        self.stopping = True
        await self.sockets.aclose()
        await asyncio.gather(*self.watchers)
        self.watchers.clear()

    async def pulse(self):
        async with asyncio.timeout(10):
            while not self.ledger.ready(self.ledger.active):
                await asyncio.sleep(0.02)
            await parallel(*(h.pulse(self.ledger) for h in self.hosts))
            while self.ledger.pending:
                await asyncio.sleep(0.01)

    async def read(self, index, host, iteration):
        from rust_fixture import success

        client = self.devices[index]
        stats = self.ledger.clients[index]
        slow = self.hosts[0]
        tid = host.ids[iteration % min(30, len(host.ids))]
        for name, path in (("catalog", "/threads"), ("transcript", f"/threads/{tid}/transcript")):
            stats[name]["attempts"] += 1
            began = monotonic()
            try:
                data = success(await client.get(host.base + path))
                ms = (monotonic() - began) * 1000
                require(data["targetId"] == host.target and data["epoch"] == host.epoch, "Wrong read scope")
                if name == "catalog":
                    rows = data["threads"]
                    require(
                        [t["id"] for t in rows] == host.ids[:30]
                        and all(t["title"] == host.account for t in rows),
                        "Wrong catalog ownership",
                    )
                    if host is slow:
                        self.obs.counts["slowCalls"] += 1
                        self.obs.record("slowCatalog", ms)
                    elif slow.delaying:
                        self.obs.counts["fastWhileSlow"] += 1
                else:
                    texts = [item["text"] for turn in data["turns"] for item in turn["items"]]
                    require(data["threadId"] == tid and texts == [host.private + tid], "Wrong transcript")
                stats[name]["valid"] += 1
                self.obs.record(name, ms)
            except Exception:
                stats[name]["errors"] += 1
                raise
        key = str(host.index)
        stats["byTarget"][key] += 1
        self.ledger.generations[host.target, host.epoch]["devices"][index % 2]["reads"] += 1

    async def read_targets(self, hosts, iteration):
        await parallel(
            *(self.read(host.index // 2 * 2 + j, host, iteration) for host in hosts for j in (0, 1))
        )

    async def round(self, iteration):
        async def isolation(index):
            foreign = self.hosts[(index + 2) % len(self.hosts)]
            denied = await self.devices[index].get(foreign.base + "/threads")
            require(denied.status_code == 404, "Cross-owner read")
            self.obs.counts["isolation"] += 1

        await self.read_targets(self.hosts, iteration)
        if iteration % 15 == 0:
            await parallel(*(isolation(i) for i in range(len(self.devices))))

    async def writes(self, hosts, previous=None):
        from rust_soak_fixture import write

        async def update(h):
            elapsed = await write(h, previous[h.index] if previous else None)
            self.obs.record("writes", elapsed)
            self.obs.counts["writes"] += 1
            self.obs.counts["staleWrites"] += int(previous is not None)

        await parallel(*(update(h) for h in hosts))

    async def fault(self, step):
        from rust_soak_fixture import revoke

        restart = step > 0 and step % self.args.restart_every == 0
        victim = self.hosts[step % len(self.hosts)]
        affected = self.hosts if restart else [victim]
        previous = {h.index: h.epoch for h in affected}
        kind = "processRestart" if restart else "targetReconnect"
        start = monotonic()
        self.obs.faults.append(dict(kind=kind, offsetSeconds=start - self.obs.started))
        if restart:
            await self.close_feeds()
            self.obs.resources()
            self.process.close()
            require(self.start() is None, "Unexpected rebootstrap")
            await self.open_feeds()
        else:
            await victim.lose()
            async with asyncio.timeout(5):
                while any(victim.target in (s or {}) for s in self.ledger.snapshots):
                    await asyncio.sleep(0.02)
            # Neither device may lose access to any unaffected target.
            peers = [h for h in self.hosts if h is not victim]
            await self.read_targets(peers, step)
            self.obs.counts["unaffectedReads"] += len(peers) * 2

        async def recover(host):
            await host.auth.next(timeout=12)
            await host.online(host.owner)

        await parallel(*(recover(h) for h in affected))
        for h in affected:
            self.ledger.activate(h.target, h.epoch)
        await self.pulse()
        self.obs.record(kind, (monotonic() - start) * 1000)
        self.obs.counts["runtimeRestarts" if restart else "faults"] += 1
        await self.writes(affected, previous)
        await self.read_targets(affected, step)
        await revoke(self.url, self.state, self.identities[victim.index // 2])
        self.obs.counts["revocations"] += 1

    async def measure(self):
        import rust_contract

        obs = self.obs
        start = obs.started
        deadline = start + obs.seconds
        next_read = next_pulse = start
        next_save = start + 60
        fault = self.args.fault_interval
        next_fault = start + fault
        iteration = step = 0
        await self.writes(self.hosts)
        while (now := monotonic()) < deadline:
            if now >= next_save:
                save(self.args.result, obs.report(self.ledger))
                next_save = now + 60
            if now >= next_fault:
                async with asyncio.timeout(40):
                    await self.fault(step)
                step += 1
                next_fault = start + (step + 1) * fault
                next_pulse = monotonic() + 10
                continue
            if now >= next_pulse:
                await self.pulse()
                if iteration:
                    await self.writes(self.hosts)
                next_pulse = now + 10
            if now >= next_read:
                await self.round(iteration)
                iteration += 1
                next_read = now + self.args.interval
            await asyncio.sleep(max(0, min(next_read, next_fault, next_pulse, deadline) - monotonic()))
        require(self.hosts[0].delays > 0, "No delayed catalog RPC")
        obs.counts["slowRpcCount"] = self.hosts[0].delays
        for host in self.hosts:
            host.clean()
        require(not rust_contract.issues and not rust_contract.placeholders, "Reference contract mismatch")

    async def exercise(self):
        from rust_soak_fixture import listen, provision
        from test_rust_installed import entries

        async with AsyncExitStack() as stack:
            self.hosts = await listen(stack, self.root, self.obs.settings)
            self.process = stack.enter_context(ExitStack())
            initial = self.start()
            entries(self.state, self.port, (self.args.dist / "index.html").read_bytes())
            if self.args.seconds >= DAY:
                from test_rust_platform_package import assets

                await asyncio.to_thread(
                    assets, self.url, self.state / "tls.crt", self.args.dist, initial, False
                )
            self.devices, self.identities = await provision(
                stack, self.url, self.db, initial, self.hosts, self.obs.seconds
            )
            for client in self.devices:
                client.event_hooks["response"].append(self.obs.response)
            self.hosts[0].slow = self.args.slow_target_ms
            self.ledger = DeliveryLedger([h.target for h in self.hosts], self.obs.metrics["events"])
            for h in self.hosts:
                self.ledger.activate(h.target, h.epoch)
            async with asyncio.TaskGroup() as self.tasks:
                try:
                    await self.open_feeds()
                    self.obs.begin()
                    save(self.args.result, self.obs.report(self.ledger))
                    sampler = self.tasks.create_task(self.obs.sample(self.db))
                    try:
                        await self.measure()
                    finally:
                        sampler.cancel()
                finally:
                    await self.close_feeds()
            self.obs.resources()
            self.obs.finish()


def execute(args, settings):
    from rust_diff import private_environment
    from rust_soak_container import scratch_parent

    require({name for _, name in socket.if_nameindex()} == {"lo"}, "Use a network-none container")
    with tempfile.TemporaryDirectory(dir=scratch_parent()) as tmp, private_environment(Path(tmp)):
        root = Path(tmp)
        with patch.dict(os.environ, {"TMP": os.environ["TMPDIR"], "TEMP": os.environ["TMPDIR"]}):
            build = build_context(args.binary, args.dist)
            if args.seconds >= DAY:
                require_source(build)
            baseline = None
            if args.after_baseline:
                baseline = json.loads(args.after_baseline.read_bytes())
                baseline_ready(baseline, settings=settings, build=build)
            obs = Measurements(settings, build, args.seconds, baseline)
            run = Run(args, root, obs)
            try:
                asyncio.run(asyncio.wait_for(run.exercise(), args.seconds + 120))
                require(build == build_context(args.binary, args.dist), "Candidate inputs changed")
                report = obs.report(run.ledger, final=True)
            except BaseException as exc:
                if run.ledger:
                    run.ledger.timeout()
                save(args.result, obs.report(run.ledger, final=True, error=type(exc).__name__))
                raise
            save(args.result, report)
            fields = ("kind", "complete", "durationSeconds", "elapsedSeconds", "counts", "p95Ms", "runId")
            summary = {k: report[k] for k in fields}
            delivery = {k: v for k, v in report["delivery"].items() if k != "generations"}
            print(json.dumps(summary | {"build": build, "delivery": delivery}, sort_keys=True))


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--result", type=Path)
    parser.add_argument("--seconds", type=int, default=18)
    parser.add_argument("--users", type=int, default=5)
    parser.add_argument("--threads", type=int, default=100)
    parser.add_argument("--interval", type=float, default=1.5)
    parser.add_argument("--slow-target-ms", type=int, default=250)
    parser.add_argument("--fault-interval", type=float)
    parser.add_argument("--restart-every", type=int)
    parser.add_argument("--after-baseline", type=Path)
    args = parser.parse_args(argv)
    if args.fault_interval is None:
        args.fault_interval = min(180, args.seconds * 0.36)
    if args.restart_every is None:
        args.restart_every = 12 if args.seconds >= 2400 else 1
    try:
        settings = dimensions(
            args.seconds,
            args.users,
            args.threads,
            args.interval,
            args.slow_target_ms,
            args.fault_interval,
            args.restart_every,
        )
        require((args.seconds == CANDIDATE) == bool(args.after_baseline), "72h requires --after-baseline")
        require(args.seconds < DAY or args.result, "Formal run requires --result")
        require(
            not args.result
            or (
                not args.result.exists()
                and not args.result.is_symlink()
                and not args.result.resolve().is_relative_to("/tmp")
            ),
            "Choose a new private result path",
        )
        require(
            not args.after_baseline
            or (
                args.after_baseline.is_file()
                and not args.after_baseline.is_symlink()
                and args.after_baseline.stat().st_size <= 32 * 1024 * 1024
                and args.after_baseline.resolve() != args.result.resolve()
            ),
            "Invalid baseline file",
        )
    except ValueError as exc:
        parser.error(str(exc))
    return args, settings


if __name__ == "__main__":
    from rust_soak_container import launch

    launch(*parse())
