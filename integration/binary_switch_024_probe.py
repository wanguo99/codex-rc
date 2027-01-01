"""Run in a network namespace with two 024 Python executables and disposable private state."""

import asyncio
from contextlib import AsyncExitStack, closing
from hashlib import sha256
import json
from pathlib import Path
import secrets
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codex_rc.config_file import configuration_environment
from codex_rc.portable import _prepare_instance
from rollback_probe import BINARIES, profile, service, settings
from rust_cli import free_port
from rust_contract import finish
from rust_fixture import login, success
import runtime_pair


def fingerprint(root):
    return {
        str(p.relative_to(root)): sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()
    }


def check_state(state, expected):
    for name in ("central.sqlite3", "central.sqlite3.personal.sqlite3"):
        path = state / name
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            if name.endswith(".personal.sqlite3"):
                [(data, menus, order, stages, swipe, buttons)] = db.execute(
                    """SELECT a.data, m.shortcuts, m.action_order, p.stage_order, c.swipe_left, c.buttons
                       FROM appearance a JOIN session_menus m USING (workspace,user)
                       JOIN plan_preferences p USING (workspace,user)
                       JOIN chat_controls c USING (workspace,user)"""
                ).fetchall()
                stored = json.loads(data)
                assert stored.pop("statusFieldsVersion") == 2
                stored["settings"].update(
                    sessionMenuActions=json.loads(menus),
                    sessionMenuOrder=json.loads(order),
                    planStageOrder=stages,
                    chatSwipeLeft=swipe,
                    chatButtons=json.loads(buttons),
                )
                assert stored == expected
            else:
                assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 1
                assert db.execute("SELECT count(*) FROM targets").fetchone()[0] == 0
                assert db.execute("SELECT count(*) FROM central_operations").fetchone()[0] == 0


async def run(root):
    port = free_port()
    assert port > 1024 and port not in (6202, 7002, 8001)
    state = root / "state"
    state.mkdir(mode=0o700)
    (root / "known_hosts").touch(mode=0o600)
    config = profile(root, "state", port)
    initial = []
    with configuration_environment(config):
        _prepare_instance(state, True, initial_password=initial.append)
    assert len(initial) == 1
    origin = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    before = dict(revision=0, settings=None)
    snapshot = root / "snapshot"
    restored = root / "restored"
    saved = original = None
    async with AsyncExitStack() as stack:
        for step, group in enumerate("ABAA"):
            if step == 3:
                assert original is not None and saved is not None
                assert fingerprint(snapshot) == saved
                active = fingerprint(state)
                shutil.copytree(snapshot, restored)
                assert fingerprint(restored) == saved
                state = restored
                config = profile(root, "restored", port)
                before = original
            async with service(BINARIES[group], config):
                with patch.object(runtime_pair, "DIST", Path("/dist") / group):
                    assets = await runtime_pair.verify_dist(origin, state / "tls.crt")
                if step == 0:
                    first = initial.pop()
                    async with login(origin, state, first) as admin:
                        assert success(await admin.get("auth/session"))["mustChangePassword"]
                        result = await admin.post(
                            "auth/password", json=dict(currentPassword=first, newPassword=password)
                        )
                        assert result.status_code == 200
                    client = await stack.enter_async_context(login(origin, state, password))
                    device = client.headers["X-RC-Device"]
                assert success(await client.get("auth/session"))["deviceId"] == device
                assert success(await client.get("appearance")) == before
                after = await settings(client, step, (73, 86)[step]) if step < 2 else before
                assert success(await client.get("appearance")) == after
            check_state(state, after)
            if step == 0:
                original = after
                saved = fingerprint(state)
                shutil.copytree(state, snapshot)
                assert fingerprint(snapshot) == saved
            if step == 3:
                assert fingerprint(snapshot) == saved and fingerprint(root / "state") == active
            print(
                "STEP",
                json.dumps(
                    dict(
                        step=step,
                        group=group,
                        assets=assets,
                        before=before["revision"],
                        after=after["revision"],
                        width=after["settings"]["chatWidth"],
                    )
                ),
                flush=True,
            )
            before = after
    finish()


if __name__ == "__main__":
    if not __debug__ or Path.cwd() != Path("/lab") or not all(Path("/rc", g).is_file() for g in "AB"):
        raise SystemExit("Use binary_switch_024.py")
    with TemporaryDirectory(dir="/r") as work:
        asyncio.run(run(Path(work)))
