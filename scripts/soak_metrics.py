"""Bounded, content-free observations from an isolated benchmark process."""

import asyncio
import hashlib
import math
import os
import platform
import subprocess
import time
from collections import deque
from contextlib import suppress
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build_context():
    digest = hashlib.sha256()
    for pattern in (
        "backend/codex_rc/**/*.py",
        "scripts/soak*.py",
        "pyproject.toml",
        "requirements.lock",
        "frontend/package-lock.json",
        "frontend/dist/**/*",
    ):
        for path in sorted(ROOT.glob(pattern)):
            if path.is_file():
                digest.update(
                    str(path.relative_to(ROOT)).encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest()
                )
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True)
    bundle = ROOT / "frontend/dist"
    return {
        "commit": git.stdout.strip() or None,
        "clean": not status.returncode and not status.stdout,
        "bundlePresent": (bundle / "index.html").is_file()
        and any(bundle.glob("assets/*.js"))
        and any(bundle.glob("assets/*.css")),
        "sourceAndBundleSha256": digest.hexdigest(),
        "architecture": platform.machine(),
        "logicalCpusAvailable": len(os.sched_getaffinity(0)),
        "memoryMiB": os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 1048576,
        "python": platform.python_version(),
    }


def distribution(values):
    ordered = sorted(values)
    result = {"sampleCount": len(ordered), "unit": "ms"}
    for p in (50, 95, 99):
        result[f"p{p}"] = round(ordered[math.ceil(p * len(ordered) / 100) - 1], 3) if ordered else None
    return result


class Samples(deque):
    """Retain a bounded window while counting the full measurement interval."""

    def append(self, value):
        self.total = getattr(self, "total", 0) + 1
        super().append(value)


class Observations:
    def __init__(self):
        self.build = build_context()
        self.started = time.monotonic()
        self.cpu = time.process_time()
        self.http = 0
        self.limited = 0
        self.unknown = None
        self.faults = deque(maxlen=64)
        self.metrics = {}
        self.initial_rss = self.peak_rss = self.rss()

    @staticmethod
    def rss():
        return round(
            int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1048576, 2
        )

    def record(self, name, milliseconds):
        if name not in self.metrics:
            self.metrics[name] = Samples(maxlen=4096)
        self.metrics[name].append(milliseconds)

    async def response(self, response):
        self.http += 1
        self.limited += int(response.status_code == 429)

    def fault(self, kind):
        self.faults.append({"kind": kind, "offsetSeconds": round(time.monotonic() - self.started, 3)})

    async def sample(self, db):
        while True:
            tick = time.monotonic()
            await asyncio.sleep(0.25)
            self.record("eventLoopLag", max(0, (time.monotonic() - tick - 0.25) * 1000))
            self.peak_rss = max(self.peak_rss, self.rss())
            # A synthetic writer reservation measures SQLite acquisition itself, excluding connection setup.
            with db() as conn:
                before = time.perf_counter()
                conn.execute("BEGIN IMMEDIATE")
                self.record("sqliteWriterReservation", (time.perf_counter() - before) * 1000)
                self.unknown = conn.execute(
                    "SELECT count(*) FROM central_operations WHERE state='unknown' AND reviewed_at IS NULL"
                ).fetchone()[0]
                conn.rollback()

    def report(self, other=None):
        samples = dict(other or {}) | self.metrics
        return {
            "build": self.build,
            "initialRssMiB": self.initial_rss,
            "peakRssMiB": self.peak_rss,
            "cpuSeconds": round(time.process_time() - self.cpu, 3),
            "httpResponses": self.http,
            "http429": self.limited,
            "unknownOperations": self.unknown,
            "faults": list(self.faults),
            "latency": {
                k: distribution(v) | {"totalObserved": getattr(v, "total", len(v)), "windowSize": v.maxlen}
                for k, v in samples.items()
            },
            "lastSamplesMs": {k: [round(x, 3) for x in list(v)[-32:]] for k, v in samples.items()},
        }


async def stop_sampler(task):
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
