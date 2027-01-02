"""P6-01. Compare update visibility, read authorization and anonymous readiness over HTTPS."""

from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import ssl
import tempfile

import httpx

from codex_rc.passwords import hash_password
from codex_rc.server import web
from codex_rc.server.config import ServerConfig, initialize_private_directory
from codex_rc.server.release_notices import ReleaseNotices
from codex_rc.server.schemas import HealthView
from rust_contract import async_response
from rust_diff import check
from rust_fixture import login, success
from test_rust_accounts import USERS
from test_rust_roles import create
from test_rust_target_requests import ORIGIN, reference_login
from test_rust_workspace_frames import main, profile

SESSION = "auth/session"
UPDATES = "admin/updates"


def public(url, state):
    return httpx.AsyncClient(
        base_url=f"{url}/api/v2/",
        verify=ssl.create_default_context(cafile=str(state / "tls.crt")),
        trust_env=False,
        event_hooks={"response": [async_response]},
    )


def write_private_json(path, data):
    path.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps(data).encode())
    Path(tmp.name).replace(path)


def policy(state, binary, admins, **options):
    # Each implementation reads its own fixture. Never request a check or wake an updater.
    path = state / "update-policy.json" if binary else state / "updates" / "policy.json"
    write_private_json(path, {"admins": admins, "channel": "stable", **options})
    return path


async def access(client, role, allowed, *, portable=False):
    session = success(await client.get(SESSION))
    check(session["authenticated"] and session["user"]["platformRole"] == role, "current role")
    reply = await client.get(UPDATES)
    check("x-rc-stub" not in reply.headers, "H006 placeholder")
    capability = session.get("manageUpdates", False)
    check(
        capability is allowed and reply.status_code == (200 if allowed else 403),
        ("H027 manageUpdates / H006 status", role, allowed, capability, reply.status_code),
    )
    check(session["user"]["id"] not in reply.text and "admins" not in reply.text, "private policy")
    if allowed:
        status = success(reply)
        check(status["managed"] is (not portable) and status["state"] == "idle", "idle update mode")
        check(status["operationId"] is None and status["checkedAt"] is None, "no implicit update")
        if portable:
            check(status["configurable"] is True and status["installable"] is False, "check only")
        return status


async def authorization(root, binary, dist, port):
    async with (
        profile(root, binary, dist, port) as (admin, _, url, state, _),
        public(url, state) as guest,
    ):
        owner = success(await admin.get(SESSION))["user"]["id"]
        member, password = await create(admin, url, state, "operator")
        await access(admin, "admin", False)
        if binary:
            # A list alone is sufficient only in the Python managed policy format.
            policy(state, binary, [owner])
            await access(admin, "admin", False)
            policy(state, binary, [owner], managed=False)
            await access(admin, "admin", False)
            policy(state, binary, owner, managed=True)
            await access(admin, "admin", False)
            policy(state, binary, [owner, None], managed=True)
            await access(admin, "admin", False)
            policy(state, binary, [owner], managed=True, portable=True)
            await access(admin, "admin", False)

        path = policy(state, binary, [owner, member], managed=True)
        check((await guest.get(UPDATES)).status_code == 401, "anonymous update read")
        check("manageUpdates" not in success(await guest.get(SESSION)), "anonymous capability")
        probe = success(await admin.get(SESSION, params={"capabilities": "browser-login"}))
        check(probe == {"authenticated": False, "sharedLogin": True}, "public negotiation")
        async with login(url, state, password, "operator") as user:
            wrong = {"X-RC-Device": user.headers["X-RC-Device"]}
            for route in (SESSION, UPDATES):
                check((await admin.get(route, headers=wrong)).status_code == 401, "different device")
            await access(user, "user", False)
            await access(admin, "admin", True)
            policy(state, binary, [member], managed=True)
            await access(admin, "admin", False)
            await access(user, "user", False)

        role = f"{USERS}/{member}/role"
        success(await admin.patch(role, json={"platformRole": "admin"}))
        async with login(url, state, password, "operator") as promoted:
            await access(promoted, "admin", True)
            success(await admin.patch(role, json={"platformRole": "user"}))
            check((await promoted.get(UPDATES)).status_code == 401, "retired admin device")
            retired = success(await promoted.get(SESSION))
            check(not retired["authenticated"] and "manageUpdates" not in retired, "lost role")
        async with login(url, state, password, "operator") as demoted:
            await access(demoted, "user", False)

        policy(state, binary, [owner], managed=True)
        await access(admin, "admin", True)
        path.unlink()
        await access(admin, "admin", False)
        job = state / "update-job.json" if binary else state / "updates" / "job.json"
        check(not job.exists(), "GET created a job")


async def portable_reads(admin, user):
    await access(user, "user", False)
    initial = await access(admin, "admin", True, portable=True)
    check(await access(admin, "admin", True, portable=True) == initial, "portable GET changed state")


async def portable_reference(root, dist):
    # ASGI requests exercise the original Python routes with the portable
    # provider injected. No lifespan or periodic release checks are started.
    state = root / "portable"
    key = initialize_private_directory(state)
    cfg = ServerConfig(
        state / "central.sqlite3", key, frozenset({ORIGIN}), state / "tls.crt", state / "tls.key", dist
    )
    notices = ReleaseNotices(state / "updates", "stable", "a" * 40)
    app = web.create_app(cfg, notices=notices)
    try:
        password = secrets.token_urlsafe(24)
        encoded = hash_password(password)
        app.state.repository.bootstrap_admin("admin", encoded)
        app.state.repository.create_user("operator", encoded)
        async with (
            reference_login(app, password) as admin,
            reference_login(app, password, "operator") as user,
        ):
            await portable_reads(admin, user)
            policy(state, None, [])
            await access(admin, "admin", False)
            check(notices.operation is None and notices.checked is None, "portable check requested")
            check(not (state / "updates" / "job.json").exists(), "reference job created")
    finally:
        await app.state.connections.close()


async def portable(root, binary, dist, port):
    if not binary:
        await portable_reference(root, dist)
        return
    async with profile(root, binary, dist, port) as (admin, _, url, state, database):
        _, password = await create(admin, url, state, "operator")
        path = state / "update-policy.json"
        for denied in (
            {"portable": True},
            {"managed": False},
            {"managed": False, "portable": False},
            {"managed": "false", "portable": True},
            {"managed": False, "portable": 1},
            {"managed": True, "portable": True},
        ):
            write_private_json(path, denied)
            await access(admin, "admin", False)
        enabled = {"managed": False, "portable": True}
        write_private_json(path, enabled)
        path.chmod(0o644)
        await access(admin, "admin", False)
        path.chmod(0o600)
        async with login(url, state, password, "operator") as user:
            await portable_reads(admin, user)
        cache = state / "update-cache.json"
        check(not cache.exists(), "portable cache created")
        # A previously managed candidate must not turn a portable read
        # into permission to install or make GET update the cache.
        stale = {"channel": "stable", "latest": "1.0.0", "installable": True}
        write_private_json(cache, stale)
        await access(admin, "admin", True, portable=True)
        check(json.loads(cache.read_bytes()) == stale, "GET modified cache")
        check(json.loads(path.read_bytes()) == enabled, "GET modified policy")
        check(not (state / "update-job.json").exists(), "portable job created")
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            check(not db.execute("SELECT 1 FROM central_operations LIMIT 1").fetchone(), "operation created")
        path.unlink()
        await access(admin, "admin", False)


async def readiness(root, binary, dist, port):
    async with (
        profile(root, binary, dist, port) as (admin, _, url, state, database),
        public(url, state) as guest,
    ):
        # Keep an enabled ordinary user throughout the transition.
        await create(admin, url, state, "observer")
        with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)) as db:
            # Normal account management protects the last admin. Inject this
            # unavailable state only on the disposable fixture connection.
            def set_admin(enabled):
                with db:
                    changed = db.execute("UPDATE users SET enabled=? WHERE platform_role='admin'", (enabled,))
                    check(changed.rowcount == 1, "one synthetic administrator")

            async def probe(enabled):
                check(success(await guest.get("health/live")) == {"status": "ok"}, "public liveness")
                response = await guest.get("health/ready")
                expected = "ready" if enabled else "unavailable"
                check(
                    response.status_code == (200 if enabled else 503)
                    and response.json() == {"status": expected},
                    ("H037", expected, response.status_code, sorted(response.json())),
                )
                HealthView.model_validate_json(response.content, strict=True)

            await probe(True)
            try:
                db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
                set_admin(False)
                await probe(False)
            finally:
                db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, True)
                set_admin(True)
            await probe(True)


if __name__ == "__main__":
    main(__doc__, {"access": authorization, "portable": portable, "readiness": readiness})
