"""600-second OBS-03 replay of the stock ASGI fixture with content-free scan observations.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03.py --threads 500
"""

import argparse
import asyncio
from collections import Counter, deque
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import tempfile
from time import monotonic
from unittest.mock import patch

from codex_rc.sessions import Conflict, SessionManager
import soak_fixture
from soak_metrics import Observations

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("soak", ROOT / "scripts/soak-asgi.py")
soak = module_from_spec(SPEC)
SPEC.loader.exec_module(soak)


class HistoryObservations(Observations):
    """Keep the fixture's fault classification, coverage gates and early stops intact."""

    def __init__(self):
        super().__init__()
        self.history = Counter()
        self.connect = Counter()
        self.scans = Counter()
        self.failed = {}
        self.timeline = deque(maxlen=64)
        self.followups = []
        self.omitted = 0

    def track_requests(self, clients):
        # Tag only the existing in-memory requests. No headers, credentials,
        # response bodies or extra traffic. Device numbers stay in memory.
        for number, client in enumerate(clients):

            async def tag(request, device=number):
                if request.url.path.endswith("/transcript"):
                    request.extensions["obs03"] = device, monotonic()

            client.event_hooks["request"].append(tag)

    def follow(self, response, target):
        # The alternating workload can get 200 from another device or thread,
        # or a request already running at rejection. Keep those cases distinct
        # from a later request for the same scope. HTTP has no epoch on 409.
        path = response.request.url.path
        device, started = response.request.extensions["obs03"]
        now = monotonic()
        if response.status_code != 200:
            # A burst of scan events can displace the first error from timeline.
            if len(self.followups) >= 128:
                self.omitted += 1
                return
            event = {"atSeconds": round(now - self.started, 3), "status": response.status_code}
            self.followups.append((device, target, path, now, event))
            return
        for previous, old_target, old_path, rejected, event in self.followups:
            if target != old_target or started < rejected or "sameDeviceThread200Seconds" in event:
                continue
            delay = round(now - rejected, 3)
            event.setdefault("sameTarget200Seconds", delay)
            if path == old_path:
                event.setdefault("sameThread200Seconds", delay)
                if device == previous:
                    event["sameDeviceThread200Seconds"] = delay

    def mark(self, kind, **values):
        self.timeline.append({"atSeconds": round(monotonic() - self.started, 3), "kind": kind, **values})

    async def response(self, response):
        await super().response(response)
        path = response.request.url.path
        status = response.status_code
        if path.endswith("/connect"):
            self.connect[status] += 1
            if status != 202:
                self.mark("connect", status=status)
        if path.endswith("/transcript"):
            self.history[status] += 1
            target = path.split("/")[4]
            self.follow(response, target)
            if status != 200:
                self.failed.setdefault(target, monotonic())
                self.mark("history", status=status)
            elif target in self.failed:
                delay = monotonic() - self.failed.pop(target)
                self.mark("nextSameTarget200", elapsedSeconds=round(delay, 3))

    def report(self, other=None):
        return super().report(other) | {
            "obs03": {
                "connectStatus": dict(self.connect),
                "historyStatus": dict(self.history),
                "laterRequests": [dict(entry[-1]) for entry in self.followups],
                "omittedFailures": self.omitted,
                "awaitingSameTarget200": len(self.failed),
                "scans": dict(self.scans),
                "timeline": list(self.timeline),
            }
        }


async def measure(args):
    obs = HistoryObservations()
    synthetic_targets = soak_fixture.synthetic_targets

    async def observed_targets(*values, **kwargs):
        result = await synthetic_targets(*values, **kwargs)
        obs.track_requests(result[1])
        return result

    refresh = SessionManager.refresh
    validate = SessionManager.validate_read
    expired = SessionManager._expire_snapshot
    scan_failed = SessionManager.scan_failed

    async def observe_refresh(manager, *values, **kwargs):
        started = monotonic()
        recoveries = manager.observations["scanRecoveries"]
        try:
            result = await refresh(manager, *values, **kwargs)
            obs.scans["returned"] += 1
            if manager.observations["scanRecoveries"] > recoveries:
                obs.scans["recovered"] += 1
                obs.mark("scanRecovered")
            return result
        finally:
            obs.record("scanRefresh", (monotonic() - started) * 1000)

    def observe_failure(manager, code):
        obs.scans[code] += 1
        obs.mark("scanFailed", code=code)
        return scan_failed(manager, code)

    def observe_expiry(manager):
        obs.scans["expired"] += 1
        obs.mark("snapshotExpiry")
        return expired(manager)

    def observe_validation(manager, scope):
        try:
            return validate(manager, scope)
        except Conflict:
            key = scope.state.id
            obs.scans["validationRejected"] += 1
            obs.mark(
                "readRejected",
                live=scope.live,
                stale=scope.state.stale_until is not None,
                verified=key in manager.verified,
                sameObject=manager.states.get(key) is scope.state,
                sameEpoch=scope.epoch == manager.epoch,
                allowed=manager.allowed(key),
                sameRemoval=scope.removed_at == manager.removed_at.get(key, 0),
                scanError=manager.scan_health.error,
            )
            raise

    with (
        patch.object(soak_fixture, "synthetic_targets", observed_targets),
        patch.object(SessionManager, "refresh", observe_refresh),
        patch.object(SessionManager, "scan_failed", observe_failure),
        patch.object(SessionManager, "_expire_snapshot", observe_expiry),
        patch.object(SessionManager, "validate_read", observe_validation),
    ):
        return await soak.run(args, obs, None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", required=True, type=int, choices=(100, 500))
    parser.add_argument("--fault-interval", type=int, choices=(30, 60), default=30)
    parser.set_defaults(users=5, seconds=600, interval=1.5, restart_every=4, slow_target_ms=250)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled")
    local = ROOT / ".local"
    local.mkdir(mode=0o700, exist_ok=True)
    prefix = f"obs03-{args.threads}-{args.fault_interval}-"
    args.result = Path(tempfile.mkdtemp(dir=local, prefix=prefix)) / "result.json"
    print(args.result.relative_to(ROOT), flush=True)
    status = asyncio.run(measure(args))
    result = json.loads(args.result.read_text())
    print(json.dumps({name: result[name] for name in ("complete", "elapsedSeconds", "counts", "errors")}))
    raise SystemExit(status)


if __name__ == "__main__":
    main()
