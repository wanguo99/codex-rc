"""F24-110. Exact Rust control revisions, scoped delivery and formal run admission."""

import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import time
from uuid import UUID

from rust_build_source import digest, matrix_package, validate
from soak_evidence import DeliveryLedger as BaseLedger, check_coverage

DAY = 86400
CANDIDATE = 3 * DAY
OBSERVER = "Rust HTTPS/WSS + synthetic SSH"
SCHEMA = 1
SCRIPTS = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def tree_digest(root, files):
    total = hashlib.sha256()
    for path in sorted(files):
        require(not path.is_symlink() and path.is_file(), "Expected regular input")
        total.update(path.relative_to(root).as_posix().encode() + b"\0" + bytes.fromhex(digest(path)))
    return total.hexdigest()


def build_context(binary, dist, *, matrix_source=None):
    expected = matrix_package(binary, dist, matrix_source) if matrix_source else None
    result = subprocess.run(
        [binary, "--package-info"], capture_output=True, timeout=8, stdin=subprocess.DEVNULL
    )
    require(platform.system() == "Linux" and platform.machine() == "x86_64", "Expected Linux x64")
    if result.returncode == 1 and result.stderr.strip() == b"Error: No embedded release manifest":
        # Development binaries may intentionally have no release identity.
        info = {"buildProfile": None, "rustCommit": None, "webCommit": None}
    else:
        result.check_returncode()
        info = json.loads(result.stdout)
        require(
            info["arch"] == "x86_64"
            and info["os"] == "linux"
            and info["apiVersion"] == 2
            and info["coreSessionsOnly"] is True,
            "Expected Linux x64 Rust v2",
        )
        if expected is None and any(
            info.get(k) is not None for k in ("rustCommit", "webCommit", "buildProfile")
        ):
            validate(info, info["rustCommit"], info["buildProfile"])
    if expected is not None:
        require(info == expected, "Matrix binary report differs from the attested report")
    return dict(
        package=info,
        **input_digests(binary, dist),
        system=platform.system(),
        machine=platform.machine(),
        kernel=platform.release(),
        python=platform.python_version(),
        cpus=len(os.sched_getaffinity(0)),
        memoryMiB=os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 1048576,
    )


def input_digests(binary, dist):
    require((dist / "index.html").is_file() and any(dist.glob("assets/*.js")), "Missing stock workbench")
    files = [p for p in dist.rglob("*") if not p.is_dir() or p.is_symlink()]
    # Include the harness and imported fixtures. No Git worktree or host home is needed.
    support = [
        "rust_build_source",
        "rust_cli",
        "rust_contract",
        "rust_diff",
        "rust_fixture",
        "rust_recovery_fixture",
        "test_rust_accounts",
        "test_rust_control",
        "test_rust_online",
        "test_rust_shared_reads",
        "test_rust_soak",
        "test_rust_installed",
        "soak_evidence",
        "soak_metrics",
        "test_rust_assets",
        "test_rust_platform_package",
    ]
    sources = [SCRIPTS / (name + ".py") for name in support] + list(SCRIPTS.glob("rust_soak*.py"))
    return dict(
        binarySha256=digest(binary),
        frontendSha256=tree_digest(dist, files),
        observerSha256=tree_digest(SCRIPTS, sources),
    )


def require_source(build):
    info = build["package"]
    validate(info, info["rustCommit"], info["buildProfile"])
    require_host(build)


def require_host(build):
    require(
        build["system"] == "Linux"
        and build["machine"] == "x86_64"
        and all(isinstance(build[k], str) and build[k] for k in ("kernel", "python"))
        and all(count(build[k]) and build[k] > 0 for k in ("cpus", "memoryMiB")),
        "Missing host evidence",
    )
    for key in ("binarySha256", "frontendSha256", "observerSha256"):
        require(re.fullmatch("[a-f0-9]{64}", build[key]), "Missing candidate digest")


def dimensions(seconds, users, threads, interval, slow, fault, restart):
    require(
        type(seconds) is int
        and (12 <= seconds < DAY or seconds in (DAY, CANDIDATE))
        and type(users) is int
        and 2 <= users <= 5
        and type(threads) is int
        and 1 <= threads <= 500
        and type(slow) is int
        and 1 <= slow <= 3000
        and type(restart) is int
        and 1 <= restart <= 12
        and type(interval) in (float, int)
        and 0.5 <= interval <= 5
        and type(fault) in (float, int)
        and 4 <= fault <= 180
        and fault * (restart + 1) < seconds
        and (seconds <= (restart * 3 + 1) * fault or (fault >= 30 and fault * restart >= 120)),
        "Invalid dimensions or insufficient fault window",
    )
    if seconds >= DAY:
        require(users == 5 and threads >= 100 and interval <= 1.5, "Formal run requires full load")
    return dict(
        users=users,
        targets=users * 2,
        browserClients=users * 2,
        metadata=users * 2 * threads,
        intervalSeconds=interval,
        slowTargetMs=slow,
        faultIntervalSeconds=fault,
        restartEvery=restart,
    )


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def count(value):
    return type(value) is int and value >= 0


def advance(row, revision):
    # Compare the whole ordered sequence without keeping unbounded event logs.
    prefix = row.get("revisionSha256", "")
    row["revisionSha256"] = hashlib.sha256(f"{prefix}/{revision}".encode()).hexdigest()
    row["lastRevision"] = revision


class DeliveryLedger(BaseLedger):
    """Only a measured control event can settle a per-device expectation."""

    def __init__(self, targets, samples):
        self.targets = list(targets)
        require(len(set(targets)) == len(targets) and len(targets) % 2 == 0, "Duplicate target")
        super().__init__([targets[i // 2 * 2 : i // 2 * 2 + 2] for i in range(len(targets))], samples)
        self.generations = {}
        self.active = {}
        for index, client in enumerate(self.clients):
            client.update(
                device=index, byTarget={str(i): 0 for i, t in enumerate(targets) if t in self.scopes[index]}
            )

    def activate(self, target, epoch):
        require(target in self.targets and epoch and (target, epoch) not in self.generations, "Reused epoch")
        require(not self.pending, "Outstanding deliveries at epoch change")
        index = self.targets.index(target)
        self.active[target] = epoch
        self.generations[target, epoch] = dict(
            target=index,
            epoch=hashlib.sha256(epoch.encode()).hexdigest(),
            expected=0,
            firstRevision=None,
            lastRevision=None,
            devices=[
                dict(device=i, matched=0, lastRevision=None, reads=0)
                for i, scope in enumerate(self.scopes)
                if target in scope
            ],
        )

    def expect(self, target, epoch, revision, when):
        require(self.active.get(target) == epoch and count(revision), "Inactive control generation")
        row = self.generations[target, epoch]
        require(revision > (row["lastRevision"] or 0), "Repeated native revision")
        super().expect(target, epoch, revision, when)
        row["expected"] += 1
        row["firstRevision"] = row["firstRevision"] or revision
        advance(row, revision)

    def observe(self, client, targets, when):
        previous = self.snapshots[client] or {}
        for target, version in targets.items():
            require(count(version["revision"]) and isinstance(version["epoch"], str), "Invalid WSS version")
            prior = previous.get(target)
            if prior and prior["epoch"] == version["epoch"]:
                require(version["revision"] >= prior["revision"], "Regressed WSS revision")
        before = self.pending.keys() & {
            (client, target, v["epoch"], v["revision"]) for target, v in targets.items()
        }
        super().observe(client, targets, when)
        for key in before - self.pending.keys():
            _, target, epoch, revision = key
            row = self.generations[target, epoch]
            recipient = row["devices"][client % 2]
            recipient["matched"] += 1
            advance(recipient, revision)

    def summary(self):
        return super().summary() | {"generations": list(self.generations.values())}


def check_generations(report):
    totals = report["counts"]
    targets = report["targets"]
    delivery = report["delivery"]
    rows = delivery["generations"]
    epochs = set()
    per_target = [0] * targets
    per_device = [{} for _ in range(targets)]
    # On each fault, either the selected SSH transport or the entire RC process is replaced.
    expected_targets = list(range(targets))
    for step in range(totals["faults"] + totals["runtimeRestarts"]):
        if step and step % report["restartEvery"] == 0:
            expected_targets.extend(range(targets))
        else:
            expected_targets.append(step % targets)
    require(len(rows) == len(expected_targets), "Missing generation")
    for row, target in zip(rows, expected_targets, strict=True):
        epoch = row["epoch"]
        first, last, expected = row["firstRevision"], row["lastRevision"], row["expected"]
        require(
            count(row["target"])
            and row["target"] == target
            and re.fullmatch("[0-9a-f]{64}", epoch)
            and epoch not in epochs
            and count(expected)
            and expected > 0
            and count(first)
            and count(last)
            and first > 0
            and last - first >= expected - 1
            and re.fullmatch("[0-9a-f]{64}", row["revisionSha256"])
            and (expected > 1 or first == last)
            and len(row["devices"]) == 2,
            "Inconsistent target generation",
        )
        epochs.add(epoch)
        per_target[target] += expected
        for offset, peer in enumerate(row["devices"]):
            require(
                count(peer["device"])
                and peer["device"] == target // 2 * 2 + offset
                and count(peer["matched"])
                and peer["matched"] == expected
                and count(peer["lastRevision"])
                and peer["lastRevision"] == last,
                "Missing device revision",
            )
            require(peer["revisionSha256"] == row["revisionSha256"], "Wrong device revision sequence")
            require(count(peer["reads"]) and peer["reads"] > 0, "Generation without reads")
            detail = per_device[peer["device"]]
            detail[str(target)] = detail.get(str(target), 0) + peer["reads"]
    minimum = max(1, report["durationSeconds"] // 30)
    require(
        min(per_target) >= minimum and sum(per_target) == delivery["injected"] and len(set(per_target)) == 1,
        "Sparse target pulses",
    )
    for i, client in enumerate(report["clients"]):
        pair = [i // 2 * 2, i // 2 * 2 + 1]
        reads = client["byTarget"]
        require(
            count(client["device"])
            and client["device"] == i
            and client["matched"] == client["expected"] == sum(per_target[t] for t in pair)
            and client["coalesced"] == 0
            and reads == per_device[i]
            and set(reads) == {str(t) for t in pair}
            and all(count(n) and n >= minimum for n in reads.values())
            and sum(reads.values()) == client["catalog"]["valid"] == client["transcript"]["valid"],
            "Missing per-device target coverage",
        )


def report_digest(report):
    canonical = json.dumps(report, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def verify(report, *, settings, build, seconds, baseline=None):
    """Recompute acceptance from evidence, including for imported reports."""
    try:
        require(
            report["schemaVersion"] == SCHEMA
            and type(report["schemaVersion"]) is int
            and report["observer"] == OBSERVER
            and report["complete"] is True
            and report["errors"] == []
            and str(UUID(report["runId"])) == report["runId"]
            and report["durationSeconds"] == seconds
            and count(report["durationSeconds"])
            and report["kind"] == kind(seconds)
            and (seconds == CANDIDATE) == (baseline is not None),
            "Wrong or incomplete run",
        )
        if seconds >= DAY:
            require_source(build)
        observed = dimensions(
            seconds,
            report["users"],
            report["metadata"] // report["targets"],
            report["intervalSeconds"],
            report["slowTargetMs"],
            report["faultIntervalSeconds"],
            report["restartEvery"],
        )
        require(
            observed == settings
            and all(count(report[k]) for k in ("metadata", "targets", "browserClients"))
            and all(report[k] == v for k, v in settings.items()),
            "Load mismatch",
        )
        start, end, elapsed = report["startedAt"], report["finishedAt"], report["elapsedSeconds"]
        require(
            all(number(x) for x in (start, end, elapsed))
            and start > 0
            and seconds <= elapsed < seconds + 90
            and abs(end - start - elapsed) < 5,
            "Inconsistent run timing",
        )
        if baseline is None:
            require(
                report["baselineRunId"] is None and report["baselineSha256"] is None, "Unexpected baseline"
            )
        else:
            baseline_ready(baseline, settings=settings, build=build, now=start)
            require(
                report["runId"] != baseline["runId"] == report["baselineRunId"]
                and report["baselineSha256"] == report_digest(baseline),
                "Different baseline report",
            )
        obs, totals = report["observations"], report["counts"]
        require(
            obs["build"] == build
            and count(obs["http429"])
            and count(obs["unknownOperations"])
            and count(obs["httpResponses"])
            and obs["httpResponses"] >= totals["catalog"] + totals["transcript"]
            and number(obs["sampledRustPeakRssMiB"])
            and obs["sampledRustPeakRssMiB"] > 0
            and number(obs["sampledRustCpuSeconds"]),
            "Mismatched candidate or observations",
        )
        require(
            0 < totals["faults"]
            and 0 < totals["runtimeRestarts"]
            and totals["faults"] + totals["runtimeRestarts"]
            == math.ceil(seconds / report["faultIntervalSeconds"]) - 1
            and totals["writes"] >= report["targets"] + totals["staleWrites"]
            and totals["unaffectedReads"] == totals["faults"] * 2 * (report["targets"] - 1)
            and totals["slowCalls"] >= totals["slowRpcCount"] > 0
            and 0 < totals["fastWhileSlow"] <= totals["catalog"] - totals["slowCalls"],
            "Missing fault, write or latency coverage",
        )
        faults = totals["faults"] + totals["runtimeRestarts"]
        require(len(obs["faults"]) == min(faults, 64), "Missing bounded fault history")
        for step, record in enumerate(obs["faults"], faults - len(obs["faults"])):
            restart = step and step % settings["restartEvery"] == 0
            offset = record["offsetSeconds"]
            require(
                record["kind"] == ("processRestart" if restart else "targetReconnect")
                and number(offset)
                and (step + 1) * settings["faultIntervalSeconds"] - 0.01 <= offset < seconds,
                "Inconsistent fault timeline",
            )
        # Share the reference path/percentile/fault gates, preserving the Rust-specific records.
        counters = {k: v for k, v in report["delivery"].items() if k != "generations"}
        check_coverage(report | {"delivery": counters})
        check_generations(report)
        for name in ("eventLoopLag", "sqliteWriterReservation"):
            require(obs["latency"][name]["totalObserved"] >= seconds // 3, "Sparse sampler")
        for key, n in (
            ("writes", totals["writes"]),
            ("targetReconnect", totals["faults"]),
            ("processRestart", totals["runtimeRestarts"]),
            ("slowCatalog", totals["slowCalls"]),
        ):
            metric = obs["latency"][key]
            require(
                metric["unit"] == "ms"
                and count(metric["totalObserved"])
                and metric["totalObserved"] == n
                and metric["windowSize"] == 4096
                and count(metric["sampleCount"])
                and metric["sampleCount"] == min(n, 4096)
                and all(number(metric[k]) for k in ("p50", "p95", "p99"))
                and metric["p50"] <= metric["p95"] <= metric["p99"],
                "Incomplete latency distribution",
            )
    except (KeyError, IndexError, TypeError, AttributeError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError("Incomplete Rust evidence") from exc
    return True


def kind(seconds):
    return {DAY: "baseline-24h", CANDIDATE: "candidate-72h"}.get(seconds, "short")


def baseline_ready(report, *, settings, build, now=None):
    verify(report, settings=settings, build=build, seconds=DAY)
    age = (time.time() if now is None else now) - report["finishedAt"]
    require(0 <= age <= DAY, "Stale or future baseline")
    return True
