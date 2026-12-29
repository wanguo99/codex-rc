"""Negative gates for F24-109/110. In-memory arithmetic fixtures never produce release reports."""

from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from rust_soak import parse
from rust_soak_evidence import (
    CANDIDATE,
    DAY,
    OBSERVER,
    SCHEMA,
    DeliveryLedger,
    baseline_ready,
    dimensions,
    report_digest,
    require_source,
    verify,
)
from rust_soak_fixture import ControlWire
from rust_soak_metrics import Measurements, reservation, save


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_primary_sequence_counts_replies_but_excludes_history(self):
        class Socket:
            async def send(self, data):
                pass

        main = ControlWire(Socket())
        history = ControlWire(Socket())
        await main.send('{"id":1,"result":{}}')
        await history.send('{"id":2,"result":{}}')
        await history.send('{"id":3,"result":{}}')
        await main.send('{"method":"account/rateLimits/updated","params":{}}')
        self.assertEqual(main.sequence, 2)

    def test_exact_device_and_epoch_only(self):
        samples = []
        ledger = DeliveryLedger(["a", "b", "c", "d"], samples)
        for target in ledger.targets:
            ledger.activate(target, "live-" + target)

        def frame(revision, epoch="live-a"):
            return {"a": {"epoch": epoch, "revision": revision}}

        for client in (0, 1):
            ledger.observe(client, frame(4), 1)
        ledger.expect("a", "live-a", 7, 2)
        ledger.observe(0, frame(7), 2.125)
        ledger.observe(0, frame(7), 2.25)
        ledger.observe(1, frame(7, "old"), 2.5)
        ledger.observe(1, frame(8), 3)
        with self.assertRaises(ValueError):
            ledger.observe(2, frame(7), 3)
        with self.assertRaises(ValueError):
            ledger.observe(1, frame(7), 3)
        with self.assertRaises(ValueError):
            ledger.activate("a", "new")
        self.assertEqual(samples, [125])
        self.assertEqual(ledger.summary()["pending"], 1)
        self.assertEqual(ledger.summary()["duplicates"], 1)
        self.assertEqual(ledger.summary()["unexpected"], 1)
        ledger.timeout()
        self.assertEqual(ledger.summary()["timeouts"], 1)
        ledger.disconnect(1)
        with self.assertRaises(ValueError):
            ledger.expect("a", "live-a", 9, 4)
        ledger.activate("a", "next")
        with self.assertRaises(ValueError):
            ledger.expect("a", "live-a", 10, 5)
        with self.assertRaises(ValueError):
            ledger.activate("a", "live-a")

    def test_matched_sequences_are_scoped_and_bounded(self):
        ledger = DeliveryLedger(["a", "b"], [])
        ledger.activate("a", "first")
        for i in (0, 1):
            ledger.observe(i, {"a": dict(epoch="first", revision=1)}, 1)
        for revision in (3, 5, 9):
            ledger.expect("a", "first", revision, 2)
            for i in (1, 0):
                ledger.observe(i, {"a": dict(epoch="first", revision=revision)}, 2.5)
        (row,) = ledger.summary()["generations"]
        self.assertEqual((row["firstRevision"], row["lastRevision"], row["expected"]), (3, 9, 3))
        self.assertEqual([d["revisionSha256"] for d in row["devices"]], [row["revisionSha256"]] * 2)
        self.assertNotIn("first", row["epoch"])


def synthetic_report(baseline=None):
    """Small counter model for checking the validator, without running or shortening a soak."""
    seconds = CANDIDATE if baseline else DAY
    start = baseline["finishedAt"] + 1 if baseline else 100
    config = dimensions(seconds, 5, 100, 1.5, 250, 180, 12)
    build = dict(
        binarySha256="1" * 64,
        frontendSha256="2" * 64,
        observerSha256="3" * 64,
        package=dict(
            rustCommit="a" * 40,
            webCommit="a" * 40,
            buildProfile="package",
            os="linux",
            arch="x86_64",
            apiVersion=2,
            coreSessionsOnly=True,
        ),
        system="Linux",
        machine="x86_64",
        kernel="fixture",
        python="fixture",
        cpus=2,
        memoryMiB=1024,
    )
    rows, active, faults = [], {}, []
    restarts = 0
    for tick in range(seconds // 180):
        restart = tick > 1 and (tick - 1) % 12 == 0
        if tick:
            faults.append(
                dict(kind="processRestart" if restart else "targetReconnect", offsetSeconds=tick * 180)
            )
            restarts += int(restart)
        changed = range(10) if not tick or restart else [(tick - 1) % 10]
        for target in changed:
            active[target] = dict(target=target, epoch=f"{len(rows):064x}", expected=0)
            rows.append(active[target])
        for row in active.values():
            row["expected"] += 18
    for row in rows:
        n = row["expected"]
        row.update(
            firstRevision=1,
            lastRevision=n,
            revisionSha256="d" * 64,
            devices=[
                dict(
                    device=row["target"] // 2 * 2 + j,
                    matched=n,
                    lastRevision=n,
                    revisionSha256="d" * 64,
                    reads=n * 5,
                )
                for j in range(2)
            ],
        )
    losses = len(faults) - restarts
    counters = dict(
        frames=seconds // 4,
        initialFrames=restarts + 1,
        offlineTargets=losses // 5,
        expected=seconds // 5,
        matched=seconds // 5,
        coalesced=0,
        duplicates=0,
        timeouts=0,
        unexpected=0,
    )
    reads = dict(attempts=seconds, valid=seconds, empty=0, plannedFaults=0, errors=0)
    clients = [
        dict(
            device=i,
            catalog=reads.copy(),
            transcript=reads.copy(),
            byTarget={str(i // 2 * 2 + j): seconds // 2 for j in range(2)},
            **counters,
        )
        for i in range(10)
    ]
    delivery = dict(generations=rows, pending=0, injected=seconds) | {k: 10 * v for k, v in counters.items()}
    paths = dict(catalog=seconds * 10, transcript=seconds * 10, events=seconds * 2)
    extra = dict(
        eventLoopLag=300000,
        sqliteWriterReservation=300000,
        targetReconnect=losses,
        processRestart=restarts,
        slowCatalog=80000,
        writes=80000,
    )
    latency = {}
    for name, n in (paths | extra).items():
        window = 10000 if name in paths else 4096
        latency[name] = dict(
            unit="ms",
            sampleCount=min(n, window),
            totalObserved=n,
            windowSize=window,
            p50=1,
            p95=2,
            p99=3,
        )
    return (
        config,
        build,
        dict(
            observer=OBSERVER,
            schemaVersion=SCHEMA,
            kind="candidate-72h" if baseline else "baseline-24h",
            runId=str(uuid4()),
            baselineRunId=baseline["runId"] if baseline else None,
            baselineSha256=report_digest(baseline) if baseline else None,
            complete=True,
            errors=[],
            durationSeconds=seconds,
            elapsedSeconds=seconds + 1,
            startedAt=start,
            finishedAt=start + seconds + 1,
            **config,
            clients=clients,
            delivery=delivery,
            counts=paths
            | dict(
                unaffectedReads=losses * 18,
                isolation=10,
                faults=losses,
                runtimeRestarts=restarts,
                staleWrites=losses + 10 * restarts,
                revocations=len(faults),
                writes=80000,
                fastWhileSlow=200,
                slowCalls=80000,
                slowRpcCount=40000,
            ),
            observations=dict(
                build=deepcopy(build),
                faults=faults[-64:],
                latency=latency,
                http429=0,
                unknownOperations=0,
                httpResponses=seconds * 25,
                sampledRustCpuSeconds=50,
                sampledRustPeakRssMiB=10,
            ),
            p95Ms=dict.fromkeys(paths, 2),
        ),
    )


class GateTests(unittest.TestCase):
    def setUp(self):
        self.settings, self.build, self.report = synthetic_report()

    def accept(self, data, now=DAY + 105):
        return baseline_ready(data, settings=self.settings, build=self.build, now=now)

    def test_stale_future_failed_or_short_baseline(self):
        self.assertTrue(self.accept(self.report))
        for now in (DAY, 2 * DAY + 102):
            with self.assertRaises(ValueError):
                self.accept(self.report, now)
        for key, value in (
            ("complete", 1),
            ("complete", False),
            ("errors", ["failed"]),
            ("runId", "short"),
            ("durationSeconds", 20),
            ("elapsedSeconds", DAY - 0.01),
            ("elapsedSeconds", float("nan")),
            ("finishedAt", None),
            ("startedAt", 50),
            ("kind", "short"),
            ("durationSeconds", CANDIDATE),
            ("baselineRunId", str(uuid4())),
            ("users", 4),
            ("observer", "ASGI"),
            ("metadata", 1001),
            ("intervalSeconds", 1.25),
            ("slowTargetMs", 0),
            ("clients", []),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.accept(self.report | {key: value})

    def test_missing_scope_fault_source_and_latency_evidence(self):
        for path, value in (
            (("delivery", "generations", 0, "devices", 0, "device"), 1),
            (("delivery", "generations", 0, "devices", 1, "matched"), 0),
            (("delivery", "generations", 0, "devices", 1, "reads"), 1),
            (("delivery", "generations", 0, "devices", 1, "revisionSha256"), "0" * 64),
            (("delivery", "generations", 1, "epoch"), "0" * 64),
            (("delivery", "generations", 0, "target"), 1),
            (("delivery", "pending"), 1),
            (("delivery", "matched"), 0),
            (("clients", 0, "byTarget", "0"), 0),
            (("clients", 2, "transcript", "errors"), 1),
            (("observations", "latency", "events", "totalObserved"), 1),
            (("observations", "latency", "writes", "p99"), float("inf")),
            (("observations", "latency", "targetReconnect", "sampleCount"), False),
            (("observations", "build", "package", "webCommit"), "c" * 40),
            (("observations", "build", "binarySha256"), "f" * 64),
            (("observations", "build", "frontendSha256"), "f" * 64),
            (("observations", "build", "observerSha256"), "f" * 64),
            (("observations", "build", "cpus"), 4),
            (("observations", "http429"), 1),
            (("observations", "unknownOperations"), 1),
            (("observations", "faults", 0, "offsetSeconds"), 0),
            (("counts", "staleWrites"), 0),
            (("counts", "fastWhileSlow"), 0),
            (("counts", "runtimeRestarts"), 0),
            (("counts", "revocations"), 0),
            (("counts", "unaffectedReads"), 0),
        ):
            data = deepcopy(self.report)
            node = data
            for field in path[:-1]:
                node = node[field]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.accept(data)

    def test_candidate_requires_a_distinct_successful_baseline(self):
        config, build, candidate = synthetic_report(self.report)
        options = dict(settings=config, build=build, seconds=CANDIDATE)
        self.assertTrue(verify(candidate, baseline=self.report, **options))
        for prior in (
            None,
            self.report | {"complete": False},
            self.report | {"runId": str(uuid4())},
            self.report | {"startedAt": 101},
        ):
            with self.assertRaises(ValueError):
                verify(candidate, baseline=prior, **options)
        with self.assertRaises(ValueError):
            verify(candidate | {"runId": self.report["runId"]}, baseline=self.report, **options)
        with self.assertRaises(ValueError):
            verify(candidate | {"elapsedSeconds": DAY}, baseline=self.report, **options)

    def test_cli_bounds_and_unidentified_program(self):
        with self.assertRaises(ValueError):
            verify(self.report, settings=self.settings, build=self.build, seconds=CANDIDATE)
        with self.assertRaises(ValueError):
            require_source(self.build | {"package": self.build["package"] | {"buildProfile": None}})
        for flags in (
            ["--seconds", str(CANDIDATE)],
            ["--seconds", "10"],
            ["--seconds", str(DAY), "--users", "2"],
            ["--interval", "nan"],
            ["--threads", "501"],
            ["--fault-interval", "0"],
            ["--restart-every", "0"],
            ["--after-baseline", "missing"],
        ):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                parse(["program", "--dist", "dist", *flags])


class ObservationTests(unittest.TestCase):
    def test_bounded_samples_unknown_operations_and_private_report(self):
        with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
            db = Path(tmp) / "state"
            conn = sqlite3.connect(db)
            try:
                with conn:
                    conn.execute("CREATE TABLE central_operations(state TEXT, reviewed_at REAL)")
                    conn.execute("INSERT INTO central_operations VALUES ('unknown',NULL),('unknown',1)")
                self.assertEqual(reservation(db)[1], 1)
            finally:
                conn.close()
            obs = Measurements({}, {}, 20, None)
            for i in range(5000):
                obs.record("writes", i)
            path = Path(tmp) / "failed"
            save(path, obs.report(None, final=True, error="interrupted"))
            doc = json.loads(path.read_bytes())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse(doc["complete"])
            self.assertEqual(doc["errors"], ["interrupted"])
            metric = doc["observations"]["latency"]["writes"]
            self.assertEqual(
                (metric["windowSize"], metric["sampleCount"], metric["totalObserved"]), (4096, 4096, 5000)
            )
            self.assertEqual(metric["p50"], 2951)
