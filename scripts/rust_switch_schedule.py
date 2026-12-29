"""Private automatic update cases, imported only by test_rust_switch inside the container."""

from contextlib import closing
import json
import sqlite3
from time import time
from uuid import uuid4

import rust_switch_fixture as fx
from rust_switch_fixture import check

CACHE = fx.STATE / "update-cache.json"
JOB = fx.STATE / "update-job.json"
ATTEMPT = fx.STATE / "update-automatic-attempt.json"
UPDATES = "admin/updates"


def due(read, *, retry_at=None):
    cache = read(CACHE)
    # Advance only the saved deadline, never inject a job or an offer.
    cache["schedule"]["nextCheck"] = 0
    if retry_at is not None:
        cache["schedule"]["retryAt"] = retry_at
    CACHE.write_bytes(json.dumps(cache, separators=(",", ":")).encode())
    fx.private(CACHE, 0o600)


def tick(controller):
    result = fx.command([fx.EXE, "update-worker", "--root", fx.ROOT], timeout=240)
    controller.healthy()
    check(result.returncode == 0 and result.stdout, "scheduled worker did not finish")
    return json.loads(result.stdout)


def exercise(case, controller, admin, old, signed, report, read, queue, worker):
    service = (fx.USER_UNITS / "codex-rc-rust-update.service").read_text().splitlines()
    timer = (fx.USER_UNITS / "codex-rc-rust-update.timer").read_text().splitlines()
    check(
        "OnStartupSec=10s" in timer
        and "OnUnitInactiveSec=15s" in timer
        and "AccuracySec=2s" in timer
        and f"ExecStart={fx.EXE} update-worker --root {fx.ROOT}" in service
        and "Type=oneshot" in service
        and "TimeoutStartSec=15min" in service
        and "TimeoutStopSec=5min" in service
        and "UMask=0077" in service
        and "NoNewPrivileges=yes" in service,
        "timer or worker definition changed",
    )
    check(not read(JOB) and not ATTEMPT.exists(), "unexpected prior install")
    revision = str(uuid4())
    body = dict(
        action="configure",
        operationId=revision,
        settings=dict(
            period="daily", channel="stable", strategy="auto", revision=None, confirmAutomatic=True
        ),
    )
    prefs = admin.post(UPDATES, body, expected=202)
    check(prefs["revision"] == revision and prefs["strategy"] == "auto", "missing delegation")
    operation = queue(admin, controller)
    worker(controller, operation, "completed", report, "manual")
    view = admin.get(UPDATES)
    check(
        view["installable"] and view["localCommit"] == signed["commit"], "manual check lost the signed offer"
    )
    check(not ATTEMPT.exists() and not controller.stops, "manual action initiated a switch")
    cache = read(CACHE)
    check(tick(controller) == {"state": "completed", "operationId": operation}, "ignored next-check deadline")
    check(not ATTEMPT.exists() and read(CACHE) == cache, "manual check followed by unscheduled install")
    # A timer tick may wake the queue while the origin is still throttling.
    # Make the periodic deadline due but keep the independent Retry-After.
    due(read, retry_at=int(time()) + 3600)
    throttled = read(CACHE)
    state = read(JOB)
    for _ in range(2):
        check(tick(controller) == {"state": "completed", "operationId": operation}, "ignored retry")
        check(read(CACHE) == throttled and read(JOB) == state, "restarted check during backoff")
        check(not ATTEMPT.exists() and not controller.stops, "timer installed early")
    due(read, retry_at=0)
    report["throttledTicks"] = 2
    admin.logout()
    report["manualOnly"] = True
    report["automaticAfterLogout"] = True
    attempt = {"revision": revision, "manifest": cache["manifestHash"]}

    if case == "automatic-revoked":

        def revoke():
            job = read(JOB)
            check(job["automatic"] and job["state"] == "verifying", "wrong authorization check boundary")
            check(read(ATTEMPT) == attempt, "automatic attempt not durable before verification")
            controller.on_service_show = None
            with closing(sqlite3.connect(fx.STATE / "central.sqlite3")) as db, db:
                count = db.execute(
                    "UPDATE users SET must_change_password=1 WHERE id=? AND enabled=1", (job["owner"],)
                ).rowcount
                check(count == 1, "unexpected administrator identity")
            report["revokedDuringVerification"] = True

        controller.on_service_show = revoke

    due(read)
    result = tick(controller)
    job = read(JOB)
    check(
        job["id"] != operation
        and job["automatic"] is True
        and job["target"] == signed["commit"]
        and result["operationId"] == job["id"]
        and read(ATTEMPT) == attempt
        and job["action"] == "install"
        and not job.get("identity"),
        "wrong delegated action",
    )
    report["automaticState"] = result["state"]
    check(job["state"] == result["state"], "automatic result changed")
    if case == "automatic-revoked":
        check(
            report.get("revokedDuringVerification") and job["state"] == "failed" and "授权" in job["error"],
            "revocation ignored",
        )
        check(not controller.stops and controller.starts == [old], "revoked delegation switched service")
        due(read)
        check(
            tick(controller) == result and read(JOB) == job and read(ATTEMPT) == attempt,
            "repeated delegated action",
        )
        report["duplicateSkipped"] = True
        controller.live(old)
    else:
        check(
            job["state"] == "completed"
            and controller.starts == [old, signed["binary"]]
            and controller.stops == 1,
            "delegated update did not switch",
        )
        controller.live(signed["binary"])
    controller.wake_count(1)
