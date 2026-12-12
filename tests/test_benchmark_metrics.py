import asyncio
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

METRICS = runpy.run_path(str(Path(__file__).parents[1] / "scripts/soak_metrics.py"))


class BenchmarkMetricTests(unittest.IsolatedAsyncioTestCase):
    async def test_writer_wait_unknown_count_and_bounded_percentiles(self):
        samples = METRICS["Samples"](maxlen=3)
        for value in (1, 2, 3, 4):
            samples.append(value)
        with patch.dict(METRICS["Observations"].__init__.__globals__, build_context=lambda: {}):
            obs = METRICS["Observations"]()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "fixture.sqlite3"

            @contextmanager
            def db():
                with closing(sqlite3.connect(path)) as conn:
                    yield conn

            with db() as conn:
                conn.execute("CREATE TABLE central_operations(state TEXT,reviewed_at INTEGER)")
                conn.execute("INSERT INTO central_operations VALUES ('unknown',NULL),('unknown',42)")
                conn.commit()

            locked = Event()
            started = Event()

            def hold():
                with db() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    locked.set()
                    started.wait(5)
                    Event().wait(0.05)

            @contextmanager
            def observed_db():
                with db() as conn:
                    started.set()
                    yield conn

            thread = Thread(target=hold)
            thread.start()
            try:
                self.assertTrue(await asyncio.to_thread(locked.wait, 3))
                task = asyncio.create_task(obs.sample(observed_db))
                try:
                    async with asyncio.timeout(3):
                        while obs.unknown is None:
                            await asyncio.sleep(0.02)
                finally:
                    await METRICS["stop_sampler"](task)
            finally:
                started.set()
                await asyncio.to_thread(thread.join)
        report = obs.report({"fixture": samples})
        self.assertEqual(report["unknownOperations"], 1)
        self.assertGreaterEqual(report["latency"]["sqliteWriterReservation"]["p50"], 40)
        self.assertEqual(
            report["latency"]["fixture"],
            {
                "sampleCount": 3,
                "windowSize": 3,
                "totalObserved": 4,
                "unit": "ms",
                "p50": 3,
                "p95": 4,
                "p99": 4,
            },
        )
