"""F24-005/016/062/063/070/071. Enroll a disposable Linux release and run the real owner worker offline."""

import argparse
import asyncio
import fcntl
import json
from pathlib import Path
import secrets
import shutil
import socket
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from rust_cli import free_port, start
from rust_contract import finish
from rust_fixture import login, success
from test_rust_accounts import USERS, rotate
from test_rust_installed import profile
from test_rust_key_status import check, command, isolated
from test_rust_roles import create
from test_rust_update_access import UPDATES, write_private_json
from test_rust_update_jobs import request, post


def public_key():
    return (
        Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )


def write(path, data):
    path.write_bytes(data)
    path.chmod(0o600)


def read(path):
    return json.loads(path.read_bytes())


def enroll(exe, root, units, *args, ok=True):
    return command(exe, "--install-github-update", "--root", root, "--unit-dir", units, *args, ok=ok)


def tick(exe, root, ok=True):
    return command(exe, "update-worker", "--root", root, ok=ok)


async def exercise(binary, tmp):
    root = tmp / "install"
    units = tmp / "units"
    bindings = root / "config/binary-publishers"
    state = root / "state/central"
    inbox = tmp / "inbox"
    for folder in (root, units, bindings.parent, bindings, state.parent, inbox):
        folder.mkdir(mode=0o700)
    exe = root / "codex-rc"
    shutil.copyfile(binary, exe)
    exe.chmod(0o700)
    port = free_port()
    cfg = profile(root / "config/service.toml", port, state)
    url = f"https://127.0.0.1:{port}"
    policy = state / "update-policy.json"
    job = state / "update-job.json"
    cache = state / "update-cache.json"
    key = root / "config/github-public.pem"
    with start(exe, cfg) as initial:
        async with login(url, state, initial) as admin:
            password = secrets.token_urlsafe(24)
            owner = (await rotate(admin, initial, password))["user"]["id"]
            member, other = await create(admin, url, state, "second")
            enroll(exe, root, units, "--admin", "second", ok=False)
            enroll(binary, root, units, "--admin", "admin", ok=False)
            enroll(exe, root, units, "--local-publisher", "missing", ok=False)
            release_key = tmp / "release.pem"
            write(release_key, b"malformed")
            enroll(exe, root, units, "--public-key", release_key, ok=False)
            write(release_key, public_key())
            local_key = bindings / "fixture.pem"
            local_path = bindings / "fixture.source"
            write(local_key, public_key())
            write(local_path, str(inbox).encode())
            args = [
                "--admin",
                "admin",
                "--channel",
                "preview",
                "--local-publisher",
                "fixture",
                "--public-key",
                release_key,
            ]
            inbox.chmod(0o755)
            enroll(exe, root, units, *args, ok=False)
            inbox.chmod(0o700)
            local_key.chmod(0o644)
            enroll(exe, root, units, *args, ok=False)
            local_key.chmod(0o600)
            with (root / "publish.lock").open("ab") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                enroll(exe, root, units, *args, ok=False)
            journal = root / "publish-transaction.json"
            write_private_json(journal, {"phase": "prepared"})
            enroll(exe, root, units, *args, ok=False)
            journal.unlink()
            check(not policy.exists() and not list(units.iterdir()), "failed enrollment published")
            check(
                enroll(exe, root, units, *args)
                == dict(administrators=1, channel="preview", localAvailable=True, timerEnabled=False),
                "initial enrollment",
            )
            check(
                read(policy)["admins"] == [owner] and key.read_bytes() == release_key.read_bytes(),
                "authority binding",
            )
            service = units / "codex-rc-rust-update.service"
            timer = units / "codex-rc-rust-update.timer"
            check(f"ExecStart={exe} update-worker --root {root}\n" in service.read_text(), "worker unit")
            check("OnUnitInactiveSec=15s" in timer.read_text(), "timer")
            check(
                all(f.stat().st_mode & 0o777 == 0o600 for f in (service, timer, job, policy, cache, key)),
                "private files",
            )
            success(await admin.patch(USERS + "/" + member + "/role", json={"platformRole": "admin"}))
            async with login(url, state, other, "second") as second:
                check((await second.get(UPDATES)).status_code == 403, "undelegated admin")
                await post(second, request(), 403)
                selected = read(policy)
                offer = dict(
                    source="local",
                    currentCommit=command(exe, "--package-info")["commit"],
                    channel="preview",
                    latest="0.0.5",
                    localCommit="e" * 40,
                    localPublisher="fixture",
                    publisherBinding=selected["publisherBinding"],
                    installable=True,
                )
                write_private_json(cache, offer)
                check(success(await admin.get(UPDATES))["source"] == "local", "valid local source")
                for change in (
                    dict(channel="stable"),
                    dict(localPublisher="foreign"),
                    dict(publisherBinding=""),
                    dict(localCommit="x" * 40),
                ):
                    write_private_json(cache, offer | change)
                    check(success(await admin.get(UPDATES))["latest"] is None, "stale offer exposed")
                write_private_json(cache, offer)
                old = local_key.read_bytes()
                write(local_key, public_key())
                view = success(await admin.get(UPDATES))
                check(
                    not view["localAvailable"] and not view["installable"] and view["localCommit"] is None,
                    "revoked binding",
                )
                write(local_key, old)
                consent = request(
                    "configure",
                    settings=dict(
                        period="weekly",
                        strategy="auto",
                        channel="preview",
                        revision=None,
                        confirmAutomatic=True,
                    ),
                )
                await post(admin, consent, 202)
                pending = request()
                await post(admin, pending, 202)
                enroll(exe, root, units, *args, ok=False)
                with (state / "update-worker.lock").open("ab") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    tick(exe, root, ok=False)
                check(read(job)["state"] == "queued", "contended worker replaced request")
                success(await admin.post("auth/logout"))
                check(tick(exe, root)["state"] == "failed" and "授权" in read(job)["error"], "revoked actor")
                check(read(cache) == offer, "revoked request changed offer")
                enroll(exe, root, units, ok=False)
                enroll(exe, root, units, "--admin", "second", "--admin", "admin")
                check(
                    set(read(policy)["admins"]) == {owner, member}
                    and read(policy)["enrollment"] != selected["enrollment"],
                    "re-enrollment",
                )
                check(not read(cache) and not read(job), "offers survive re-enrollment")
                view = success(await second.get(UPDATES))
                check(
                    view["strategy"] == "notify"
                    and view["revision"] is None
                    and view["channel"] == "stable"
                    and not view["localAvailable"],
                    "old delegation restored",
                )
                old_key = key.read_bytes()
                write(key, public_key())
                tick(exe, root, ok=False)
                write(key, old_key)
                pending = request()
                await post(second, pending, 202)
                before = read(job)
                write_private_json(job, before | {"state": "checking"})
                check(
                    tick(exe, root)["state"] == "interrupted" and not read(cache),
                    "interrupted request replayed",
                )
                original = exe.stat()
                for phase in ("downloading", "verifying", "switching"):
                    operation = str(uuid4())
                    incoming = before | dict(id=operation, action="install", target="0.0.5", state=phase)
                    write_private_json(job, incoming)
                    report = tick(exe, root)
                    check(report == dict(operationId=operation, state="interrupted"), ("resume", phase))
                    status = success(await second.get(UPDATES))
                    check(
                        status["state"] == "interrupted"
                        and status["operationId"] == operation
                        and status["error"]
                        and status["installPhase"] is None,
                        ("interrupted receipt", phase),
                    )
                    check(
                        not read(cache) and exe.stat().st_ino == original.st_ino and not journal.exists(),
                        "unexpected switch",
                    )
                submitted = request()
                await post(second, submitted, 202)
                swapped = read(job)
                swapped["identity"]["session_binding"] = "0" * 64
                write_private_json(job, swapped)
                check(
                    tick(exe, root)["state"] == "failed" and "授权" in read(job)["error"] and not read(cache),
                    "different session binding",
                )
                pending = request()
                await post(second, pending, 202)
                receipt = tick(exe, root)
                check(
                    receipt == dict(state="failed", operationId=pending["operationId"]),
                    ("offline worker", receipt),
                )
                response = success(await second.get(UPDATES))
                check(
                    response["state"] == "failed"
                    and response["checkedAt"] is None
                    and response["error"]
                    and not response["installable"],
                    "offline status",
                )
                check(b"schedule" not in (await second.get(UPDATES)).content, "private cache leaked")
                previous = cache.read_bytes(), job.read_bytes()
                check((await post(second, pending, 202)) == response, "same operation retry")
                tick(exe, root)
                check(previous == (cache.read_bytes(), job.read_bytes()), "backoff or replay")
                next_job = read(job) | {"state": "queued", "id": str(uuid4()), "revision": str(uuid4())}
                write_private_json(job, next_job)
                check(
                    tick(exe, root)["state"] == "failed" and "授权" in read(job)["error"], "changed revision"
                )
    print("PASS private installation, effective admins, re-enrollment, publisher and worker")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    check({name for _, name in socket.if_nameindex()} == {"lo"}, "requires an offline namespace")
    with isolated() as tmp:
        asyncio.run(exercise(args.binary.resolve(strict=True), tmp))
    finish()
