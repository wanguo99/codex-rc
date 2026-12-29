"""F24-006..012/060/061. Actual packaged portable checks on an offline loopback network."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
from unittest.mock import patch

from rust_cli import free_port, start
from rust_contract import finish
from rust_fixture import eventually, login, success
from test_rust_accounts import rotate
from test_rust_installed import profile
from test_rust_key_status import check, command, isolated
from test_rust_update_access import UPDATES, SESSION, write_private_json
from test_rust_update_jobs import post, request


def preferences(revision=None, *, period="off", strategy="notify", channel="preview", consent=False):
    return request(
        "configure",
        settings=dict(
            period=period, strategy=strategy, channel=channel, revision=revision, confirmAutomatic=consent
        ),
    )


async def exercise(binary, root):
    state = root / "state"
    port = free_port()
    cfg = profile(root / "settings.toml", port, "state")
    url = f"https://127.0.0.1:{port}"
    installed = command(binary, "--package-info")
    preferences_file = state / "update-notice-settings.json"
    policy_file = state / "update-policy.json"
    saved = preferences()
    with start(binary, cfg) as temporary:
        async with login(url, state, temporary) as admin:
            password = secrets.token_urlsafe(24)
            await rotate(admin, temporary, password)
            check(success(await admin.get(SESSION))["manageUpdates"], "portable administrator")

            async def failed():
                return success(await admin.get(UPDATES))["state"] == "failed"

            await eventually(failed, 25)
            visible = success(await admin.get(UPDATES))
            check(
                visible["currentCommit"] == installed["commit"]
                and not visible["installable"]
                and not visible["managed"]
                and visible["checkedAt"] is None
                and visible["latest"] is None,
                "offline failure presented as a completed check",
            )
            check(not preferences_file.exists() and not policy_file.exists(), "read generated preferences")
            await post(admin, request("install", target="1.2.3"), 403)
            await post(admin, preferences(period="daily", strategy="auto", consent=True), 409)
            shown = await post(admin, saved, 202)
            check(
                shown["state"] == "idle"
                and shown["period"] == "off"
                and shown["channel"] == "preview"
                and not shown["error"]
                and not shown["latest"],
                "old channel receipt persisted",
            )
            check(await post(admin, saved, 202) == shown, "configure replay")
            await post(admin, preferences(), 409)
            immediate = request()
            shown = await post(admin, immediate, 202)
            check(
                shown["operationId"] == immediate["operationId"]
                and shown["state"] == "failed"
                and shown["error"]
                and not shown["installable"],
                "manual receipt",
            )
            check(await post(admin, immediate, 202) == shown, "duplicate check")
            await post(admin, request(), 409)
            check(
                preferences_file.stat().st_mode & 0o777 == 0o600
                and json.loads(preferences_file.read_bytes())["revision"] == saved["operationId"],
                "persistent revision",
            )
            check(
                not any((state / f"update-{key}.json").exists() for key in ["cache", "job", "policy"]),
                "portable write to owner mailbox",
            )
    with start(binary, cfg):
        async with login(url, state, password) as admin:
            shown = success(await admin.get(UPDATES))
            check(
                shown["state"] == "idle"
                and shown["operationId"] is None
                and shown["revision"] == saved["operationId"]
                and shown["period"] == "off",
                "in-memory state survived restart",
            )
            await post(admin, request(), 202)
            write_private_json(policy_file, {"admins": []})
            check((await admin.get(UPDATES)).status_code == 403, "managed policy fell through")
            policy_file.write_bytes(b"invalid")
            check((await admin.get(UPDATES)).status_code == 403, "invalid policy fell through")
            policy_file.unlink()
            await post(admin, preferences(saved["operationId"], period="daily"), 202)
            await eventually(failed, 25)
    with patch.dict(os.environ, CODEX_RC_UPDATE_CHECKS="0"), start(binary, cfg):
        async with login(url, state, password) as admin:
            check((await admin.get(UPDATES)).status_code == 403, "disabled notices")
            check(not success(await admin.get(SESSION)).get("manageUpdates"), "disabled capability")
    print("PASS Linux release, automatic, off, manual, failed, cooldown, authority, channel and restarts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    check({name for _, name in socket.if_nameindex()} == {"lo"}, "requires offline network")
    with isolated() as scratch:
        asyncio.run(exercise(args.binary.resolve(strict=True), scratch))
    finish()
