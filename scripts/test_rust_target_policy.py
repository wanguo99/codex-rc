"""P1-04/05. Offline operator and owner boundaries on disposable state only.

Offline tests reserve two unlistened loopback ports. Only the grant-limit test
starts private synthetic loopback SSH endpoints.
First-use and same-account tests use the Python reference with synthetic paths
and a simulated clock. Use --claim to include the Rust claim route.
"""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import socket
import sqlite3
import tempfile
from uuid import uuid4

import asyncssh

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from rust_target_authority import aliases, confirmations
from test_rust_accounts import USERS, rotate
from test_rust_control import ControlFixture
from test_rust_target_requests import command, items, offline_rollback, request, service, valid_id
from test_rust_visible import seed

APPROVALS = "approved-bindings"
ADDRESS = "127.0.0.1"


def connect(path):
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
    db.execute("PRAGMA foreign_keys=ON")
    return closing(db)


def public_key(root):
    key = asyncssh.generate_private_key("ssh-ed25519")
    file = root / "public"
    file.write_bytes(key.export_public_key())
    file.chmod(0o600)
    return file, key.get_fingerprint()


def approval(path, binary, port, control, *, user="admin", label="Shared", login="worker", ok=True):
    return command(
        binary,
        path,
        "approve-target",
        "--user",
        user,
        "--label",
        label,
        "--address",
        ADDRESS,
        "--port",
        str(port),
        "--linux-user",
        login,
        "--socket-path",
        control,
        "--host-key-file",
        path.parent.parent / "public",
        ok=ok,
    )


def activate(root, binary, path, view, port, alias):
    pins = root / "pins"
    public = (root / "public").read_text()
    pins.write_text(f"[{ADDRESS}]:{port} {public}[{ADDRESS}]:{alias} {public}")
    manifest = root / "inventory.toml"
    text = f"""[[hosts]]
id="host"
endpoints=["[{ADDRESS}]:{port}", "[{ADDRESS}]:{alias}"]
"""
    for name, paths in (
        ("main", ["/main", "/alias"]),
        ("second", ["/second"]),
        ("conflict", ["/dup1", "/dup2"]),
    ):
        text += f'''
[[sockets]]
id="{name}"
host="host"
user_id="{view["user"]["id"]}"
workspace_id="{view["workspace"]["id"]}"
linux_user="worker"
paths={paths}
'''
    manifest.write_text(text)
    for file in pins, manifest:
        file.chmod(0o600)
    args = ("--inventory", manifest, "--known-hosts", pins)
    command(binary, path, "activate-socket-owners", *args)


async def unavailable(client, ident):
    base = "targets/" + ident
    check((await client.get(base + "/status")).status_code == 404, "unverified status")
    for suffix, data in (
        ("connect", dict(method="password", password=secrets.token_hex(12))),
        ("reconnect", {}),
    ):
        response = await client.post(base + "/" + suffix, json={"operationId": str(uuid4()), **data})
        check(response.status_code == 404 and "x-rc-stub" not in response.headers, "unverified action")


async def ownership(root, binary, dist, port, alias, claim):
    public, fingerprint = public_key(root)
    secret, outsider, initial_other = [secrets.token_urlsafe(24) for _ in range(3)]
    endpoint = dict(address=ADDRESS, port=port, socketPath="/main")
    async with service(root, binary, dist) as (initial, path, login), login(initial) as admin:
        view = await rotate(admin, initial, secret)
        success(await admin.post(USERS, json=dict(username="other", password=initial_other)))
        async with login(initial_other, "other") as other:
            await rotate(other, initial_other, outsider)
            foreign = (await request(other, **endpoint))["requestId"]
            pending = (await request(admin, **endpoint))["requestId"]
            keep = (await request(admin, **(endpoint | {"port": alias})))["requestId"]
    main = approval(path, binary, port, "/main")
    check(
        valid_id(main) and approval(path, binary, port, "/main", label="Renamed") == main, "stable duplicate"
    )
    approval(path, binary, port, "/main", login="changed", ok=False)
    approval(path, binary, alias, "/main", ok=False)
    original = public.read_bytes()
    public.write_bytes(asyncssh.generate_private_key("ssh-ed25519").export_public_key())
    approval(path, binary, port, "/main", ok=False)
    public.write_bytes(original)
    second = approval(path, binary, port, "/second")
    unverified = approval(path, binary, port, "/outside")
    duplicates = [approval(path, binary, port, "/dup1"), approval(path, binary, alias, "/dup2")]
    with connect(path) as db, db:
        check(
            {row[0] for row in db.execute("SELECT id FROM environment_requests")} == {foreign, keep}
            and pending not in (foreign, keep),
            "exact owner and endpoint cleanup",
        )
        unavailable_target = seed(db, view, "Previous")["id"]
        db.execute("UPDATE approved_bindings SET target_id=? WHERE id=?", (unavailable_target, unverified))

    activate(root, binary, path, view, port, alias)
    alias_id = approval(path, binary, alias, "/alias")
    check(alias_id == main, "canonical claim reused across host and path aliases")
    approval(path, binary, alias, "/alias", user="other", ok=False)
    approval(path, binary, port, "/outside", ok=False)
    with connect(path) as db:
        check(
            db.execute("SELECT socket_id,binding_id FROM socket_claims ORDER BY socket_id").fetchall()
            == [("main", main), ("second", second)],
            "exactly one claim per canonical socket",
        )
        check(
            {row[0] for row in db.execute("SELECT id FROM approved_bindings WHERE enabled=0")}
            == set(duplicates),
            "ambiguous aliases disabled together",
        )
        check(
            db.execute("SELECT enabled FROM approved_bindings WHERE id=?", (unverified,)).fetchone() == (1,),
            "unverified binding is retained",
        )
    async with (
        service(root, binary, dist) as (_, _, login),
        login(secret) as admin,
        login(outsider, "other") as other,
    ):
        approved = await items(admin, APPROVALS)
        check(
            [x["id"] for x in approved] == sorted((main, second))
            and all(
                item["targetId"] is None
                and item["label"] == "Shared"
                and item["hostFingerprint"] == fingerprint
                and "hostKey" not in item
                for item in approved
            ),
            "verified ordered owner approvals",
        )
        check(
            not await items(other, APPROVALS) and (await items(other))[0]["id"] == foreign, "owner isolation"
        )
        check(
            (
                await other.post(
                    "environment-requests", json=dict(label="Other", linuxUser="worker", **endpoint)
                )
            ).status_code
            == 409,
            "policy conflict",
        )
        summary = success(await admin.get("targets/" + unavailable_target))
        check(not summary["manageable"], "unverified remains a summary only")
        await unavailable(admin, unavailable_target)
        check(not success(await admin.get("enrollment-policy"))["firstUseAvailable"], "first-use gated")
        if claim:
            entries = await asyncio.gather(
                *(admin.post("targets", json={"approvalId": key}) for key in (main, alias_id))
            )
            original, aliased = map(success, entries)
            target = original["id"]
            check(original == aliased and original["connectionState"] == "offline", "one offline grant")
            check(
                (await other.post("targets", json={"approvalId": alias_id})).status_code == 404,
                "alias scope",
            )
            with connect(path) as db:
                check(
                    db.execute("SELECT target_id FROM approved_bindings WHERE id=?", (main,)).fetchall()
                    == [(target,)]
                    and db.execute("SELECT 1 FROM target_grants WHERE target_id=?", (target,)).fetchall()
                    == [(1,)]
                    and not db.execute(
                        "SELECT 1 FROM connection_attempts WHERE target_id=?", (target,)
                    ).fetchall(),
                    "aliases share one grant without dialing",
                )

    if not claim:
        with connect(path) as db, db:
            target = seed(db, view, "Main")["id"]
            db.execute("UPDATE approved_bindings SET target_id=? WHERE id=?", (target, main))
    command(binary, path, "revoke-target", str(uuid4()), ok=False)
    if binary:
        offline_rollback(binary, path, "binding.revoke", "revoke-target", main)
    for _ in range(2):
        command(binary, path, "revoke-target", main)
    with connect(path) as db:
        check(
            db.execute("SELECT status FROM targets WHERE id=?", (target,)).fetchone() == ("disabled",),
            "revoked target",
        )
        check(
            db.execute("SELECT socket_id,binding_id FROM socket_claims").fetchall() == [("second", second)],
            "released only revoked claim",
        )
        audit = db.execute(
            "SELECT outcome FROM audit WHERE action='binding.revoke' AND object_id=?", (main,)
        ).fetchall()
        check(audit and all(row == ("success",) for row in audit), "revocation audit")
        if binary:
            check(len(audit) == 1, "no repeated state transition audit")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "ownership foreign keys")
    async with service(root, binary, dist, direct=True) as (_, _, login), login(secret) as admin:
        policy = success(await admin.get("enrollment-policy"))
        check(
            policy["directOnly"] and not policy["windowsAvailable"] and not policy["firstUseAvailable"],
            "policy disables both first-use platforms",
        )
        for route, account in (("enroll-ssh", "linuxUser"), ("enroll-windows-ssh", "windowsUser")):
            data = dict(
                label="Blocked",
                address=ADDRESS,
                port=port,
                confirmationId=str(uuid4()),
                credential=dict(method="password", password=secrets.token_hex(12), operationId=str(uuid4())),
            )
            response = await admin.post(route, json=data | {account: "worker"})
            check(
                response.status_code == 403
                and response.json()["detail"] == "当前部署使用预先核验的 SSH 主机。",
                "active inventory blocks pending first-use confirmation",
            )
    replacement = approval(path, binary, alias, "/alias", label="Alias")
    check(replacement != main, "revoked approval never reused")
    async with service(root, binary, dist) as (_, _, login), login(secret) as admin:
        check(
            [row["id"] for row in await items(admin, APPROVALS)] == [replacement, second],
            "other approval survives",
        )
        await unavailable(admin, target)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "owner isolation, canonical aliases, unverified authority and revoke",
        flush=True,
    )


async def capacity(root, binary, dist, port, claim):
    public, _ = public_key(root)
    secret = secrets.token_urlsafe(24)
    async with service(root, binary, dist) as (initial, path, login), login(initial) as admin:
        view = await rotate(admin, initial, secret)
    with connect(path) as db, db:
        db.executemany(
            """INSERT INTO approved_bindings
            VALUES (?,?,?,?,?,?,'worker',?,?,?,NULL,0)""",
            [
                (
                    str(uuid4()),
                    view["workspace"]["id"],
                    view["user"]["id"],
                    "Seed",
                    ADDRESS,
                    port,
                    "/seed/" + str(i),
                    public.read_text().strip(),
                    int(i < 127),
                )
                for i in range(128)
            ],
        )
        for index in range(127):
            seed(db, view, f"Target {index}")
    last = approval(path, binary, port, "/last")
    check(valid_id(last) and last == approval(path, binary, port, "/last"), "128th approval and repeat")
    approval(path, binary, port, "/overflow", ok=False)
    async with service(root, binary, dist) as (_, _, login), login(secret) as admin:
        records = await items(admin, APPROVALS)
        check(len(records) == 128 and len(await items(admin, "targets")) == 127, "independent limits")
        if claim:

            async def post(ident):
                return await admin.post("targets", json={"approvalId": ident})

            entry = success(await post(last))
            check(success(await post(last))["id"] == entry["id"], "duplicate at target limit")
            denied = await post(next(row["id"] for row in records if row["id"] != last))
            check(
                denied.status_code == 409 and denied.json()["detail"] == "已达到环境数量上限。",
                "129th target denied",
            )
            check(len(await items(admin, "targets")) == 128, "target count after overflow")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "128 enabled approvals",
        "+ 128 target grants" if claim else "",
        flush=True,
    )


async def direct_capacity(root, binary, dist):
    port = free_port()
    async with (
        ControlFixture(root / "first").listen() as first,
        ControlFixture(root / "other").listen() as other,
    ):
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in (first, other)))
        pins.chmod(0o600)
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), connect(path) as db:
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as admin:
                view = await rotate(admin, initial, secrets.token_urlsafe(24))
                with db:
                    for index in range(127):
                        seed(db, view, f"Target {index}")
                entry = success(await admin.post(ENROLL, json=first.enrollment(False)))
                check(entry["state"] == "online", "128th target accepted")
                response = await admin.post(ENROLL, json=other.enrollment(False))
                check(response.status_code == 409, "target cap independent of binding count")
                check(
                    len(await items(admin, "targets")) == 128 and len(await items(admin, APPROVALS)) == 1,
                    "no partial binding",
                )
                if binary:
                    check(not other.auth, "candidate preflight failed before SSH")
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "limit foreign keys")
                success(
                    await admin.post(
                        f"targets/{entry['targetId']}/disconnect",
                        json={"connectionEpoch": entry["connectionEpoch"]},
                    )
                )
    print(
        "PASS", "Rust" if binary else "Python", "128 target grants without filling approval limit", flush=True
    )


async def main(binary, dist, claim):
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        aliases(Path(tmp))
        await confirmations(Path(tmp))
    with socket.socket() as port, socket.socket() as alias:
        for hold in (port, alias):
            hold.bind((ADDRESS, 0))
        for exe in [None, binary] if binary else [None]:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                await ownership(
                    Path(tmp), exe, dist, port.getsockname()[1], alias.getsockname()[1], not exe or claim
                )
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                await capacity(Path(tmp), exe, dist, port.getsockname()[1], not exe or claim)
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                await direct_capacity(Path(tmp), exe, dist)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument(
        "--claim", action="store_true", help="also check the candidate POST /targets once available"
    )
    args = parser.parse_args()
    asyncio.run(
        main(
            args.binary.resolve(strict=True) if args.binary else None,
            args.dist.resolve(strict=True),
            args.claim,
        )
    )
    finish()
