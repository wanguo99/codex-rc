"""Bounded observer windows, sampled Rust child usage and private run reports."""

import asyncio
from collections import deque
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from time import monotonic, time
from uuid import uuid4

from rust_soak_evidence import OBSERVER, SCHEMA, kind, report_digest, require, verify
from soak_metrics import Samples, distribution

PATHS = ("catalog", "transcript", "events")


def save(path, payload):
    if path is None:
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        tmp = Path(output.name)
        try:
            json.dump(payload, output, separators=(",", ":"), allow_nan=False)
            output.write("\n")
            output.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def reservation(db):
    with closing(sqlite3.connect(db.as_uri() + "?mode=rw", uri=True, timeout=3)) as conn:
        before = monotonic()
        conn.execute("BEGIN IMMEDIATE")
        wait = (monotonic() - before) * 1000
        unknown = conn.execute(
            "SELECT count(*) FROM central_operations WHERE state='unknown' AND reviewed_at IS NULL"
        ).fetchone()[0]
        conn.rollback()
        return wait, unknown


class Measurements:
    def __init__(self, settings, build, seconds, baseline):
        self.settings, self.build, self.seconds = settings, build, seconds
        self.run_id = str(uuid4())
        self.baseline = baseline
        self.baseline_digest = report_digest(baseline) if baseline else None
        self.started, self.wall = monotonic(), time()
        self.metrics = {name: Samples(maxlen=10000) for name in PATHS}
        self.counts = dict.fromkeys(
            (
                "isolation",
                "faults",
                "revocations",
                "staleWrites",
                "runtimeRestarts",
                "writes",
                "slowCalls",
                "slowRpcCount",
                "fastWhileSlow",
                "unaffectedReads",
            ),
            0,
        )
        self.faults = deque(maxlen=64)
        self.responses = self.limited = self.peak_rss = self.cpu_ticks = 0
        self.unknown = None
        self.process = None
        self.ended = None

    def begin(self):
        self.resources()
        self.started, self.wall = monotonic(), time()
        self.cpu_ticks = 0

    def finish(self):
        self.ended = monotonic(), time()

    def record(self, name, ms):
        if name not in self.metrics:
            self.metrics[name] = Samples(maxlen=4096)
        self.metrics[name].append(ms)

    def attach(self, binary):
        # Only the process spawned by this harness, never a host process search.
        children = Path(f"/proc/self/task/{os.getpid()}/children").read_text().split()
        (self.process,) = [
            Path("/proc") / pid for pid in children if (Path("/proc") / pid / "exe").samefile(binary)
        ]
        self.last_cpu = 0
        self.resources()

    def resources(self):
        fields = (self.process / "stat").read_text().rsplit(")", 1)[1].split()
        ticks = int(fields[11]) + int(fields[12])
        self.cpu_ticks += ticks - self.last_cpu
        self.last_cpu = ticks
        rss = int(fields[21]) * os.sysconf("SC_PAGE_SIZE") / 1048576
        self.peak_rss = max(self.peak_rss, rss)

    async def response(self, response):
        self.responses += 1
        self.limited += int(response.status_code == 429)

    async def sample(self, db):
        while True:
            self.resources()
            delay, unknown = await asyncio.to_thread(reservation, db)
            self.record("sqliteWriterReservation", delay)
            self.unknown = max(self.unknown or 0, unknown)
            require(not self.unknown, "Unknown operation")
            before = monotonic()
            await asyncio.sleep(0.25)
            self.record("eventLoopLag", max(0, (monotonic() - before - 0.25) * 1000))

    def report(self, ledger, *, final=False, error=None):
        stopped, finished = self.ended or (monotonic(), time())
        elapsed = stopped - self.started
        latency = {
            name: distribution(samples)
            | dict(totalObserved=getattr(samples, "total", 0), windowSize=samples.maxlen)
            for name, samples in self.metrics.items()
        }
        data = dict(
            schemaVersion=SCHEMA,
            observer=OBSERVER,
            kind=kind(self.seconds),
            runId=self.run_id,
            baselineRunId=self.baseline["runId"] if self.baseline else None,
            baselineSha256=self.baseline_digest,
            startedAt=self.wall,
            finishedAt=finished if final else None,
            durationSeconds=self.seconds,
            elapsedSeconds=elapsed,
            complete=final and not error,
            errors=[error] if error else [],
            **self.settings,
            counts=self.counts | {name: latency[name]["totalObserved"] for name in PATHS},
            p95Ms={name: latency[name]["p95"] for name in PATHS},
            delivery=ledger.summary() if ledger else {},
            clients=ledger.clients if ledger else [],
            observations=dict(
                build=self.build,
                latency=latency,
                httpResponses=self.responses,
                http429=self.limited,
                unknownOperations=self.unknown,
                faults=list(self.faults),
                sampledRustPeakRssMiB=round(self.peak_rss, 3),
                sampledRustCpuSeconds=self.cpu_ticks / os.sysconf("SC_CLK_TCK"),
            ),
        )
        if data["complete"]:
            verify(
                data,
                settings=self.settings,
                build=self.build,
                seconds=self.seconds,
                baseline=self.baseline,
            )
        return data
