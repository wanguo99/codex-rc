"""F24-033. Verify private periodic snapshots under real WSS, scan and write failures."""

import asyncio
import json
import os
from time import time

from codex_rc import monitor
from rust_diff import check
from rust_fixture import success
from test_rust_fleet_diagnostics import fleet, versions
from test_rust_workspace_frames import count, main, stream

FIELDS = {
    "eventStreams",
    "stalledStreams",
    "eventSendFailures",
    "onlineTargets",
    "connectingTargets",
    "degradedTargets",
    "stalledFeeds",
    "inFlightReads",
    "staleScans",
    "degradedScans",
    *monitor.RUNTIME_COUNTERS,
}


def observed(path):
    raw = json.loads(path.read_bytes())
    check(path.stat().st_mode & 0o777 == 0o600 and not path.is_symlink(), "unsafe observation")
    check(set(raw) == FIELDS | {"version", "pid", "observedAt"}, "only aggregate counters")
    check(raw["version"] == 1 and 0 <= time() - raw["observedAt"] < 35, "stale metrics")
    check(all(type(raw[key]) is int and raw[key] >= 0 for key in FIELDS), "invalid snapshot")
    check(type(raw["pid"]) is int and raw["pid"] > 1 and raw["pid"] != os.getpid(), "server PID")
    return raw


async def changed(path, prior):
    async with asyncio.timeout(20):
        while True:
            if path.exists() and not path.is_symlink():
                current = observed(path)
                if current["observedAt"] > prior["observedAt"]:
                    check(current["pid"] == prior["pid"], "process restarted")
                    elapsed = current["observedAt"] - prior["observedAt"]
                    check(14.9 <= elapsed < 19, "actual 15 second cadence")
                    return current
            await asyncio.sleep(0.04)


async def publish(root, binary, dist, port):
    if not binary:
        # Reference event counters and publish/consumer agreement are also covered by test_monitor.
        path = root / "operational-central.json"
        tracker = monitor.EventHealth()
        opened = tracker.opened()
        monitor.publish_snapshot(
            path, {**tracker.summary(), "onlineTargets": 0, "connectingTargets": 0, "degradedTargets": 0}
        )
        report = monitor.runtime_status(root / "central.sqlite3", os.getpid())
        check(report["eventStreams"] == 1 and not report["stalledStreams"], "reference metrics")
        tracker.closed(opened)
        check(tracker.summary()["eventStreams"] == 0, "reference cleanup")
        return

    async with fleet(root, binary, dist, port, broken=True) as (owner, _, targets, state, _):
        path = state / "operational-central.json"
        initial = observed(path)
        check(initial["eventStreams"] == 0, "bootstrap snapshot")
        sentinel = root / "private-fixture"
        sentinel.write_bytes(b"retained")
        link = state / "alias"
        link.symlink_to(sentinel)
        link.replace(path)
        async with stream(owner, state) as ws:
            await versions(ws, *targets)
            sample = await changed(path, initial)
            check(sentinel.read_bytes() == b"retained", "followed observation symlink")
            check(sample["onlineTargets"] == 2 and sample["staleScans"] == 1, "connection and scan totals")
            check(
                sample["eventStreams"] == 1 and not sample["stalledStreams"] and not sample["stalledFeeds"],
                "idle but responsive",
            )
            reference = monitor.runtime_status(state / "central.sqlite3", sample["pid"])
            check(all(reference[key] == sample[key] for key in FIELDS), "incompatible snapshot")
        await count(owner, 0)
        broken = targets[-1]
        broken.host.broken_scan = False
        success(await owner.post(broken.base + "/scan"))
        sample = await changed(path, sample)
        check(sample["scanRecoveries"] == 1 and sample["staleScans"] == 0, "recovered scan")
        check(sample["eventStreams"] == 0, "leaked watcher")
        # Force rename failure without granting any access outside this disposable directory.
        path.unlink()
        path.mkdir(mode=0o700)
        await asyncio.sleep(16)
        check(path.is_dir() and not list(state.glob(".private-write-*")), "staged file leaked")
        check(
            success(await owner.get("health/ready"))["status"] == "ready", "health after failed publication"
        )
        path.rmdir()
        async with asyncio.timeout(19):
            while not path.exists():
                await asyncio.sleep(0.05)
        recovered = observed(path)
        check(
            recovered["pid"] == sample["pid"] and recovered["observedAt"] >= sample["observedAt"] + 29.9,
            "failed publication stopped the loop",
        )
    stamp = path.stat().st_mtime_ns
    await asyncio.sleep(0.1)
    check(path.stat().st_mtime_ns == stamp, "wrote after shutdown")


if __name__ == "__main__":
    main(__doc__, {"publish": publish})
