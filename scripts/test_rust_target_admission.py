"""P1-01. Record the stock admission contract, then optionally compare a Rust candidate.

Uses only private services and two synthetic loopback SSH endpoints. The local
mocked scheduler checks run against Python. A Rust candidate adds CLI checks.
"""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import hashlib
import json
import secrets
import subprocess
import sqlite3
import tempfile
from uuid import uuid4

import asyncssh

from codex_rc.server.ownership import SocketInventory, assess_existing
from codex_rc.server.trusted_hosts import load_trusted_hosts
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SOCKET, login, success
from rust_target_policy import MAX_BYTES, reference
from test_rust_accounts import USERS, rotate
from test_rust_control import ControlFixture


async def refresh(client):
    async def read(path):
        response = await client.get(path)
        check("x-rc-stub" not in response.headers, ("stub", path))
        return success(response)

    return await asyncio.gather(
        *(
            read(path)
            for path in ("targets", "approved-bindings", "environment-requests", "enrollment-policy")
        )
    )


def pending(db, view, host):
    """Existing pending records survive a deployment moving to direct-only mode."""
    workspace, owner = view["workspace"]["id"], view["user"]["id"]
    key = host.key.export_public_key().decode().strip()
    with db:
        for index, label in enumerate(("Zulu", "Alpha")):
            endpoint = ("127.0.0.1", host.port, host.login, "/fixture/" + label)
            fields = (workspace, owner, label, *endpoint)
            db.execute(
                "INSERT INTO environment_requests VALUES(?,?,?,?,?,?,?,?,?)",
                (str(uuid4()), *fields[:-1], "/fixture/request-" + label, index),
            )
            db.execute(
                "INSERT INTO approved_bindings VALUES(?,?,?,?,?,?,?,?,?,1,NULL,?)",
                (str(uuid4()), *fields, key, index),
            )


async def panel(db, owner, view, admin, hosts):
    host, other = hosts
    pending(db, view, host)
    targets, bindings, proposals, policy = await refresh(owner)
    check(not targets["items"], "pending records are not claimed targets")
    check([row["label"] for row in bindings["items"]] == ["Alpha", "Zulu"], "approval order")
    check([row["label"] for row in proposals["items"]] == ["Zulu", "Alpha"], "proposal order")
    check(
        all(
            not item["targetId"] and item["hostFingerprint"] == host.key.get_fingerprint()
            for item in bindings["items"]
        ),
        "pending fingerprint",
    )
    check(all("hostFingerprint" not in row for row in proposals["items"]), "request privacy")
    check(all(not group["items"] for group in (await refresh(admin))[:3]), "foreign workspace")
    check(
        policy
        == dict(
            selfService=True,
            directOnly=True,
            canRememberPassword=True,
            windowsAvailable=False,
            firstUseAvailable=False,
        ),
        "direct policy",
    )
    # Existing pins do not consume discovery slots or perform a handshake.
    for _ in range(5):
        known = success(
            await owner.post(
                "ssh-host-check", json=dict(address="127.0.0.1", port=host.port, linuxUser=host.login)
            )
        )
        check(known == dict(sshPlatform="linux", confirmationId=None, fingerprint=None), "known platform")
    for change in ({"linuxUser": "root"}, {"socketPath": "/fixture/custom"}, {"port": 0}):
        result = await owner.post(ENROLL, json=host.enrollment(False) | change)
        check(result.status_code == 422, "invalid direct endpoint")
    body = other.enrollment(False)
    body["windowsUser"] = body.pop("linuxUser")
    check((await owner.post("enroll-windows-ssh", json=body)).status_code == 403, "wrong platform")
    check(
        (await owner.post("enroll-windows-ssh", json=body | {"socketPath": "/fixture/extra"})).status_code
        == 422,
        "fixed Windows endpoint",
    )
    check(not any(h.auth or h.channels or h.frames for h in hosts), "unexpected SSH admission")


def audit(db, view, action, ident):
    rows = db.execute(
        "SELECT user_id, device_id, outcome FROM audit WHERE action=? AND object_id=?", (action, ident)
    ).fetchall()
    check(rows == [(view["user"]["id"], view["deviceId"], "success")], action + " owner/device")


async def lifecycle(db, owner, view, admin, hosts, *, check_rollback):
    first, second = hosts
    targets = []
    for h, label in zip(hosts, ("Second", "First"), strict=True):
        entry = success(await owner.post(ENROLL, json=h.enrollment(True) | {"label": label}))
        check(entry["state"] == "online" and entry["binding"]["socketPath"] == SOCKET, "fixed socket")
        targets.append(entry)
    original, survivor = targets
    target = original["targetId"]
    path = "targets/" + target
    items, bindings, requests, _ = await refresh(owner)
    check([item["id"] for item in items["items"]] == [survivor["targetId"], target], "target label order")
    check(
        [item["label"] for item in bindings["items"]] == ["Alpha", "First", "Second", "Zulu"], "all approvals"
    )
    check(len(requests["items"]) == 2, "pending requests retained")
    check((await admin.delete(path)).status_code == 404, "remove by non-owner")
    check(
        (await admin.patch(path, json={"label": "Cross", "expectedRevision": 1})).status_code == 404,
        "rename by non-owner",
    )

    def rename(label):
        return owner.patch(path, json={"label": label, "expectedRevision": 1})

    for bad in ("", "  ", "a\x01b", "字" * 121):
        check((await rename(bad)).status_code == 422, "invalid label")
    if check_rollback:
        # Rust keeps the P0 transactional audit boundary even when the
        # reference writes its success event after the mutation.
        db.execute("""CREATE TRIGGER fail_rename BEFORE INSERT ON audit
            WHEN NEW.action='target.rename' BEGIN SELECT abs(-9223372036854775808); END""")
        try:
            failed = await rename("Not committed")
            check(failed.status_code >= 500, "rename audit failure")
        finally:
            db.execute("DROP TRIGGER fail_rename")
        before = success(await owner.get(path))
        check(
            before["configRevision"] == 1
            and before["label"] == "Second"
            and before["connectionState"] == "online",
            "atomic rollback",
        )
    names = ("乙" * 120, "甲" * 120)
    replies = await asyncio.gather(*(rename(name) for name in names))
    check(sorted(r.status_code for r in replies) == [200, 409], "one committed rename")
    conflict = next(r for r in replies if r.status_code == 409)
    check(conflict.json()["detail"] == "环境名称已变化，请刷新后重试。", "stale revision")
    updated = success(next(r for r in replies if r.status_code == 200))
    check(updated["label"] in names and updated["configRevision"] == 2, "120 characters")
    items, bindings, _, _ = await refresh(owner)
    check(updated in items["items"], "refresh after rename")
    check(
        [b["label"] for b in bindings["items"] if b["targetId"] == target] == ["Second"],
        "approval label unchanged",
    )
    audit(db, view, "target.rename", target)
    status = success(await owner.get(path + "/status"))
    check(
        status["connectionEpoch"] == original["connectionEpoch"] and status["state"] == "online",
        "unchanged SSH epoch",
    )
    page = success(await owner.get(path + "/threads"))
    check(page["epoch"] == original["connectionEpoch"] and page["threads"], "online read after rename")

    # A separate read grant also has to disappear. Keep the observer's own
    # workspace intact and never authenticate it into the synthetic membership.
    extra = success(await admin.get("auth/session"))["user"]["id"]
    workspace = view["workspace"]["id"]
    with db:
        db.execute("INSERT INTO memberships VALUES(?,?,'owner')", (workspace, extra))
        db.execute("INSERT INTO target_grants VALUES(?,?,?,'read')", (workspace, target, extra))
        # A synthetic public-only entry exercises the non-cascading credentials FK.
        added = db.execute(
            """INSERT INTO target_credentials
               (target_id,binding_id,workspace_id,user_id,revision,kind,public_key,updated_at)
               SELECT target_id,id,workspace_id,user_id,1,'public_only',?,unixepoch()
               FROM approved_bindings WHERE target_id=?""",
            (first.client.export_public_key().decode().strip(), target),
        )
        check(added.rowcount == 1, "public-only fixture")
        db.execute(
            "INSERT OR IGNORE INTO target_recovery(workspace_id,user_id,target_id,policy,revision) VALUES(?,?,?,'disabled',1)",
            (workspace, view["user"]["id"], target),
        )

    def recovery():
        return db.execute(
            "SELECT policy,revision FROM target_recovery WHERE target_id=?", (target,)
        ).fetchall()

    before = recovery()
    check(
        before and db.execute("SELECT 1 FROM target_passwords WHERE target_id=?", (target,)).fetchone(),
        "saved password",
    )
    check(success(await owner.delete(path)) == {"accepted": True}, "remove")
    async with asyncio.timeout(4):
        while first.channels:
            await asyncio.sleep(0.02)
    check((await owner.get(path + "/status")).status_code == 404, "unavailable after remove")
    for table in ("target_grants", "target_credentials", "target_passwords"):
        check(
            not db.execute(f"SELECT 1 FROM {table} WHERE target_id=?", (target,)).fetchone(),
            "cleared " + table,
        )
    check(
        db.execute("SELECT status,config_revision FROM targets WHERE id=?", (target,)).fetchone()
        == ("disabled", 2),
        "disabled without revision bump",
    )
    check(
        db.execute("SELECT enabled FROM approved_bindings WHERE target_id=?", (target,)).fetchone() == (0,),
        "approval disabled",
    )
    check(recovery() == before, "disabled target recovery metadata retained")
    audit(db, view, "target.remove", target)
    items, bindings, _, _ = await refresh(owner)
    check([item["id"] for item in items["items"]] == [survivor["targetId"]], "other target retained")
    check(all(item["targetId"] != target for item in bindings["items"]), "removed approval hidden")
    live = success(await owner.get("targets/" + survivor["targetId"] + "/status"))
    check(
        second.channels and live["connectionEpoch"] == survivor["connectionEpoch"], "unrelated SSH preserved"
    )
    for h in hosts:
        check(len(h.auth) == 1 and not h.unexpected, "unexpected SSH or method")
        for method in ("thread/resume", "thread/archive", "thread/delete", "turn/start", "turn/interrupt"):
            check(not h.calls(method), "native action during target administration")


def offline(binary, root, path, pins):
    manifest = root / "manifest.toml"
    pair = ["--inventory", manifest, "--known-hosts", pins]

    def run(*args):
        return subprocess.run(
            [binary, "--data-dir", path.parent, "check-socket-owners", *args],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
        )

    def snapshot():
        return path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).digest()

    before = snapshot()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row

        def compare(*args):
            expected = assess_existing(
                db, SocketInventory.read(manifest, load_trusted_hosts(pins)) if args else None
            )
            result = run(*args)
            check(result.returncode == 0, "inventory CLI")
            check(json.loads(result.stdout) == {"items": expected}, "sanitized ownership report")
            return {x["reason"] for x in expected}

        check(compare() == {"no_inventory"}, "empty inventory")
        row = db.execute(
            "SELECT * FROM approved_bindings WHERE target_id IS NULL AND label='Alpha'"
        ).fetchone()
        with pins.open("a") as f:
            f.write(f"[2001:db8::11]:2222 {row['host_key']}\n")
        pins.chmod(0o644)
        text = f"""[[hosts]]
id="fixture"
endpoints=["[127.0.0.1]:{row["port"]}","[2001:db8::11]:2222"]
[[sockets]]
id="fixture"
host="fixture"
user_id="{row["user_id"]}"
workspace_id="{row["workspace_id"]}"
linux_user="{row["linux_user"]}"
paths=["/fixture/Alpha","/fixture/request-Alpha"]
#"""
        manifest.write_bytes(text.encode().ljust(MAX_BYTES, b" "))
        manifest.chmod(0o600)
        check(
            {"pending_approval", "matches_inventory", "unknown_socket"} <= compare(*pair), "canonical aliases"
        )
        manifest.write_text(text.replace(row["user_id"], str(uuid4())))
        check("owner_mismatch" in compare(*pair), "owner mismatch")
        manifest.write_text(text.replace("/fixture/request-Alpha", "/fixture/Zulu"))
        check("multiple_bindings" in compare(*pair), "ambiguous bindings")
        for content in (
            text.replace("/fixture/request-Alpha", "/fixture/Alpha"),
            text.replace("::11", "::22"),
            text.ljust(MAX_BYTES + 1),
        ):
            manifest.write_text(content)
            check(run(*pair).returncode != 0, "invalid inventory")
        manifest.write_text(text)
        manifest.chmod(0o644)
        check(run(*pair).returncode != 0, "private inventory required")
        check(run(*pair[:2]).returncode != 0, "matching pins required")
    check(before == snapshot(), "read-only ownership checks")
    print("PASS Rust read-only inventory CLI vs Python reference", flush=True)


async def deployment(root, binary, direct):
    # Documentation address used only to resolve a configured public key.
    # No endpoint without a matching pin is ever probed.
    port = free_port()
    profile = root / "test.toml"
    config = f"port={port}\nconfig_dir='state'\n"
    if direct:
        pins = root / "windows"
        key = asyncssh.generate_private_key("ssh-ed25519").export_public_key()
        pins.write_bytes(b"[2001:db8::11]:2222 " + key)
        pins.chmod(0o644)
        config += "ssh_direct_only=true\nwindows_ssh_known_hosts='windows'\nssh_auto_first_use_networks=['10.0.0.0/8']\n"
    profile.write_text(config)
    profile.chmod(0o600)
    with (
        start_rust(root, port, binary) as (initial, cert, path),
        closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
    ):
        async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as admin:
            await rotate(admin, initial, secrets.token_urlsafe(24))
            expected = dict(
                selfService=direct,
                canRememberPassword=True,
                directOnly=direct,
                windowsAvailable=direct,
                firstUseAvailable=direct,
            )

            async def verify():
                check(success(await admin.get("enrollment-policy")) == expected, "deployment capabilities")

            await verify()
            with db:
                db.execute("UPDATE vault_manifest SET pending=2 WHERE id=1")
            expected.update(canRememberPassword=False)
            await verify()
            with db:
                db.execute("UPDATE vault_manifest SET pending=NULL WHERE id=1")
            expected.update(canRememberPassword=True)
            await verify()
            if direct:
                endpoint = dict(address="2001:db8::11", port=2222, linuxUser="worker")
                check(
                    success(await admin.post("ssh-host-check", json=endpoint))["sshPlatform"] == "windows",
                    "Windows public pin",
                )
                with db:
                    db.execute(
                        "INSERT INTO socket_policy VALUES(1,?,?,?)",
                        (str(uuid4()), '{"hosts":[],"sockets":[]}', "[]"),
                    )
                expected.update(windowsAvailable=False, firstUseAvailable=False)
                await verify()
                check(
                    (await admin.post("ssh-host-check", json=endpoint)).status_code == 403,
                    "inventory blocks Windows",
                )
    print("PASS Rust capability matrix", "direct" if direct else "approval", flush=True)


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with ControlFixture(root / "one").listen() as a, ControlFixture(root / "two").listen() as b:
        hosts = [a, b]
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            server as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
        ):
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                temporary = secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": temporary}))
                async with login(url, cert.parent, temporary, "worker") as owner:
                    view = await rotate(owner, temporary, secrets.token_urlsafe(24))
                    await panel(db, owner, view, admin, hosts)
                    await lifecycle(db, owner, view, admin, hosts, check_rollback=bool(binary))
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    if binary:
        offline(binary, root, path, pins)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "target panel, direct admission, rename and removal",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="omit for the Python reference only")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        asyncio.run(reference(Path(tmp)))
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    if args.binary:
        for direct in [False, True]:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(deployment(Path(tmp), args.binary.resolve(strict=True), direct))
    finish()
