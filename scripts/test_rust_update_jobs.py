"""P6-02. Real H006/H007 authorization, status projection, locking and replay."""

import asyncio
from contextlib import asynccontextmanager
import fcntl
import json
import secrets
from time import time
from unittest.mock import patch
from uuid import uuid4

from codex_rc.server import updates
from rust_diff import check
from rust_fixture import success
from test_rust_accounts import USERS, rotate
from test_rust_target_requests import service
from test_rust_update_access import SESSION, UPDATES, policy, write_private_json
from test_rust_workspace_frames import main


def request(action="check", **extra):
    return {"operationId": str(uuid4()), "action": action, **extra}


async def post(client, body, expected):
    response = await client.post(UPDATES, json=body)
    check(
        response.status_code == expected and "x-rc-stub" not in response.headers,
        (body["action"], response.status_code, expected),
    )
    return success(response) if expected == 202 else None


@asynccontextmanager
async def fixture(root, binary, dist):
    # Only replace the Python reference's external systemd wake-up.
    # Session validation, real file locking and both route handlers run unmodified.
    with patch.object(updates, "wake_updater", return_value=None) as wake:
        async with service(root, binary, dist, direct=True) as (initial, db, login):
            password = secrets.token_urlsafe(24)
            async with login(initial) as owner:
                await rotate(owner, initial, password)
                current = success(await owner.get(SESSION))["user"]["id"]
                other = secrets.token_urlsafe(24)
                member = success(await owner.post(USERS, json={"username": "second", "password": other}))
                async with login(other, "second") as guest:
                    await rotate(guest, other, password)
                    success(await guest.post("auth/logout"))
                success(
                    await owner.patch(USERS + "/" + member["id"] + "/role", json={"platformRole": "admin"})
                )
                async with login(password, "second") as second:
                    path = policy(db.parent, binary, [current, member["id"]], managed=True, policyVersion=2)
                    cache, job = [
                        path.parent / (("update-" if binary else "") + key + ".json")
                        for key in ["cache", "job"]
                    ]
                    lock = path.parent / ("update.lock" if binary else "lock")
                    yield owner, second, cache, job, lock, wake


async def mailbox(root, binary, dist, port):
    async with fixture(root, binary, dist) as (admin, peer, cache, job, lock, wake):
        status = success(await admin.get(UPDATES))
        check(
            status["state"] == "idle"
            and status["managed"]
            and status["configurable"]
            and status["checkedAt"] is None,
            "idle before first check",
        )
        check(status["period"] == "daily" and status["strategy"] == "notify", "default schedule")
        first = request()
        with lock.open("ab") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            await post(admin, first, 409)
            check(not job.exists(), "contended task published")
        reply = await post(admin, first, 202)
        check(reply["state"] == "queued" and reply["operationId"] == first["operationId"], "first task")
        row = json.loads(job.read_bytes())
        check(row["identity"]["user_id"] == success(await admin.get(SESSION))["user"]["id"], "actor missing")
        check((job.stat().st_mode & 0o777) == 0o600, "job privacy")
        original = job.read_bytes()
        check(await post(admin, first, 202) == reply, "same actor same payload")
        await post(peer, first, 409)
        await post(admin, first | {"action": "install", "target": "2.0.0"}, 409)
        await post(admin, request(), 409)
        check(job.read_bytes() == original, "changed active job")
        if not binary:
            check(wake.call_count == 1, "duplicate Python wake")
        write_private_json(job, row | {"state": "completed"})
        writes = await asyncio.gather(*(admin.post(UPDATES, json=request()) for _ in range(5)))
        check(sorted(r.status_code for r in writes) == [202, 409, 409, 409, 409], "multiple claim winners")
        winner = next(success(r) for r in writes if r.status_code == 202)
        check(json.loads(job.read_bytes())["id"] == winner["operationId"], "winning operation not durable")


async def candidates(root, binary, dist, port):
    async with fixture(root, binary, dist) as (admin, peer, cache, job, lock, wake):
        release = {
            "checkedAt": time(),
            "channel": "stable",
            "latest": "1.2.3",
            "currentCommit": "f" * 40,
            "installable": True,
        }
        for replacement in ({"channel": "preview"}, {"source": "local", "localCommit": "a" * 40}):
            write_private_json(cache, release | replacement)
            view = success(await admin.get(UPDATES))
            check(
                view["latest"] is None and view["checkedAt"] is None and not view["installable"],
                "foreign channel or revoked publisher",
            )
            await post(admin, request("install", target=release["latest"]), 409)
        write_private_json(cache, release)
        view = success(await admin.get(UPDATES))
        check(release.items() <= view.items() and view["source"] == "github", "visible candidate")
        await post(admin, request("install", target="1.2.4"), 409)
        await post(admin, request("check", target="1.2.3"), 409)
        await post(admin, request("check", settings={}), 422)
        await post(admin, request("install", target="a" * 49), 422)
        check(not job.exists(), "unexpected installation")
        install = request("install", target=release["latest"])
        queued = await post(admin, install, 202)
        check(queued["state"] == "queued" and queued["installPhase"] == "queued", "queued status")
        row = json.loads(job.read_bytes())
        for state, phase in (
            ("downloading", "downloading"),
            ("verifying", "verifying"),
            ("switching", "installing"),
            ("switching", "restarting"),
            ("failed", None),
        ):
            write_private_json(
                job,
                row
                | {
                    "state": state,
                    "downloadedBytes": 41,
                    "totalBytes": 59,
                    "restarting": phase == "restarting",
                    "error": "test failure" if state == "failed" else None,
                },
            )
            shown = success(await admin.get(UPDATES))
            check(shown["state"] == state and shown["installPhase"] == phase, "install projection")
            check(
                [shown[k] for k in ("downloadedBytes", "totalBytes")]
                == ([41, 59] if phase == "downloading" else [None, None]),
                "byte projection",
            )
        write_private_json(cache, {})
        prior = job.read_bytes()
        result = await post(admin, install, 202)
        check(
            result["error"] == "test failure" and job.read_bytes() == prior,
            "lost response must not reinstall",
        )
        await post(peer, install, 409)
        write_private_json(cache, release)
        await post(admin, request("install", target=release["latest"]), 409)
        write_private_json(job, json.loads(prior) | {"submitted": time() - 16})
        await post(admin, request("install", target=release["latest"]), 202)


if __name__ == "__main__":
    main(__doc__, {"mailbox": mailbox, "candidates": candidates})
