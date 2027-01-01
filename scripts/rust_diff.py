"""Compare disposable Python and Rust services. No remote URL or user profile input."""

import argparse
import asyncio
from collections import Counter
from contextlib import AsyncExitStack, closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import ssl
import subprocess
import tempfile
from unittest.mock import patch
from uuid import uuid4

import httpx

import rust_contract
from rust_cli import free_port, start
from rust_diff_python import start_python
from rust_fixture import ACTIVE, SAVED, ENROLL, PIN_SETTING, Fixture, workbench

ROOT = Path(__file__).resolve().parents[1]
API = "/api/v2/"
ORDER = "PATCH /api/v2/session-order"
PUBLIC = {"deployment", "health/live", "health/ready", "auth/session"}
BROWSERS = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache/ms-playwright"))


class CheckFailed(Exception):
    """A fixed test label, never a server-supplied message."""


def check(condition, label):
    if not condition:
        raise CheckFailed(label)


@contextmanager
def private_environment(root):
    # Start children without inherited RC configuration, SSH agent, proxies or browser profile.
    # The ordinary matrix exercises the unmanaged development profile. Portable
    # notice tests opt into public metadata in their own offline namespace.
    env = {"PATH": os.defpath, "PLAYWRIGHT_BROWSERS_PATH": BROWSERS, "CODEX_RC_UPDATE_CHECKS": "0"}
    for name in ("HOME", "CODEX_HOME", "TMPDIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        path = root / name
        path.mkdir(mode=0o700)
        env[name] = str(path)
    with patch.dict(os.environ, env, clear=True):
        yield


@contextmanager
def start_rust(directory, port, binary):
    profile = directory / "test.toml"
    state = directory / "state"
    if not profile.exists():
        profile.write_text(
            f"port={port}\nconfig_dir='state'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
        )
        profile.chmod(0o600)
    with start(binary, profile) as password:
        yield password, state / "tls.crt", state / "central.sqlite3"


def db_snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "integrity")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
        return {
            "schema": db.execute("PRAGMA user_version").fetchone()[0],
            "users": db.execute("SELECT count(*) FROM users").fetchone()[0],
            "operations": db.execute("SELECT count(*) FROM central_operations").fetchone()[0],
            "orderRevision": db.execute(
                "SELECT coalesce(sum(revision),0) FROM central_preferences"
            ).fetchone()[0],
            "auditedLogins": db.execute("SELECT count(*) FROM audit WHERE action='login'").fetchone()[0],
        }


def validates_first(contract, operation, route):
    # The Python handlers see parsed FastAPI bodies. A 422 for an empty body
    # alone cannot establish that a well-formed anonymous request is rejected.
    if route in {"POST /api/v2/auth/logout", "PUT /api/v2/notifications"}:
        return True
    content = operation.get("requestBody", {}).get("content", {})
    if "application/octet-stream" in content:
        return False
    schema = content.get("application/json", {}).get("schema", {})
    if "$ref" in schema:
        schema = contract["components"]["schemas"][schema["$ref"].split("/")[-1]]
    return bool(schema.get("required") or schema.get("oneOf")) or any(
        p["in"] == "query" and p.get("required") for p in operation.get("parameters", [])
    )


async def anonymous(client, *, reference):
    contract = json.loads((ROOT / "docs/api-v2.json").read_text())
    differences = {}
    validation = []
    statuses = {}
    stubs = []
    count = 0
    for path, ops in contract["paths"].items():
        for method in ops:
            if method not in {"get", "put", "patch", "post", "delete", "head", "options"}:
                continue
            sample = re.sub(r"{[^}]+}", str(uuid4()), path)
            route = method.upper() + " " + path
            body = None if method == "get" else {}
            expected = 401
            if method == "get" and path.removeprefix(API) in PUBLIC:
                expected = 200
            elif method == "post" and path == API + "auth/login":
                expected = 422
            elif route == ORDER:
                body = {
                    "pinned": False,
                    "targets": [
                        {
                            "targetId": str(uuid4()),
                            "connectionEpoch": str(uuid4()),
                            "scope": "0" * 64,
                            "revision": 0,
                            "positions": {ACTIVE: 1, SAVED: 0},
                        }
                    ],
                }
            elif route in {
                "POST /api/v2/auth/logout",
                "POST /api/v2/auth/account-tickets/consume",
                "POST /api/v2/auth/register",
                "POST /api/v2/auth/recover",
                "POST /api/v2/targets/{target_id}/threads",
                "POST /api/v2/targets/{target_id}/threads/{thread_id}/messages",
                "POST /api/v2/targets/{target_id}/threads/{thread_id}/resume",
                "POST /api/v2/targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses",
            } or (reference and validates_first(contract, ops[method], route)):
                expected = 422
                validation.append(route)
            client.cookies.clear()
            try:
                response = await client.request(method, sample, json=body)
                actual = response.status_code
                if response.headers.get("x-rc-stub") == "true":
                    stubs.append(route)
            except httpx.HTTPError as error:
                actual = type(error).__name__
            statuses[route] = actual
            if actual != expected:
                differences[route] = actual
            count += 1
    client.cookies.clear()
    return {
        "count": count,
        "validationFirst": validation,
        "deviations": differences,
        "statuses": statuses,
        "placeholders": stubs,
    }


async def login(client, password):
    version = (await client.get(API + "auth/session")).json()["loginVersion"]
    response = await client.post(
        API + "auth/login", headers={"X-RC-Login": version}, json={"username": "admin", "password": password}
    )
    check(response.status_code == 200, "login")
    session = (await client.get(API + "auth/session")).json()
    client.headers["X-RC-Device"] = session["deviceId"]
    return session


async def rotate(client, initial, password):
    check((await login(client, initial))["mustChangePassword"], "initial password")
    response = await client.post(
        API + "auth/password", json={"currentPassword": initial, "newPassword": password}
    )
    check(response.status_code == 200, "password rotation")
    old = client.headers.pop("X-RC-Device")
    session = (await client.get(API + "auth/session")).json()
    check(session["authenticated"] and not session["mustChangePassword"], "updated session")
    check(old != session["deviceId"], "device rotation")
    client.headers["X-RC-Device"] = session["deviceId"]
    stale = await client.get(API + "targets", headers={"X-RC-Device": old})
    check(stale.status_code == 401, "stale device")
    return {"rotated": True, "stale": stale.status_code}


async def events(client, url, cert):
    async with asyncio.timeout(8):
        async with workbench(client, url, cert.parent, client.headers["X-RC-Device"]) as ws:
            check(ws.subprotocol == "codex-rc-v2", "device handshake")
            await ws.send(json.dumps({"type": "workbench.ping", "sequence": 1}))
            received = []
            while len(received) < 2:
                event = json.loads(await ws.recv())
                kind = event["type"]
                if kind not in {"targets.changed", "workbench.pong"}:
                    continue
                check(event["schemaVersion"] == 2, "event version")
                if kind == "workbench.pong":
                    check(event["sequence"] == 1, "heartbeat")
                else:
                    check(event["targets"] == {}, "fresh targets")
                received.append(kind)
            check(set(received) == {"targets.changed", "workbench.pong"}, "missing WSS frame")
            return received


async def browser(url, password):
    process = await asyncio.create_subprocess_exec(
        "node",
        str(ROOT / "scripts/rust_diff_browser.mjs"),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        data, _ = await asyncio.wait_for(
            process.communicate(json.dumps({"url": url, "password": password}).encode()), timeout=90
        )
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    result = json.loads(data)
    check(process.returncode == 0, "browser " + result.get("error", "failed"))
    return result


async def order(client, hosts):
    from codex_rc.server.session_order import SessionOrderWrite

    targets = []
    for host in hosts:
        response = await client.post(API + ENROLL, json=host.enrollment(remember=False))
        check(response.status_code == 201, f"enroll {response.status_code}")
        record = response.json()
        check(record["state"] == "online", "connection")
        target = record["targetId"]
        prefs = (await client.get(API + f"targets/{target}/preferences")).json()
        targets.append(
            dict(
                targetId=target,
                connectionEpoch=record["connectionEpoch"],
                scope=prefs["scope"],
                revision=prefs["revision"],
            )
        )
    results = {}
    for name, rows in (("single", [{ACTIVE: 1, SAVED: 0}]), ("cross", [{SAVED: 1}, {SAVED: 0}])):
        body = {"pinned": False, "targets": [dict(t, positions=p) for t, p in zip(targets, rows)]}
        encoded = SessionOrderWrite.model_validate(body).model_dump_json(by_alias=True)
        check(json.loads(encoded) == body, "non-empty rank wire format")
        reply = await client.patch(API + "session-order", json=body)
        revisions = []
        ranks = []
        for item in body["targets"]:
            target = item["targetId"]
            after = (await client.get(API + f"targets/{target}/preferences")).json()
            delta = after["revision"] - item["revision"]
            revisions.append(delta)
            if reply.is_success:
                check(
                    after["data"]["manualOrder"] == sorted(item["positions"], key=item["positions"].get)
                    or (name == "cross" and set(item["positions"]) <= set(after["data"]["manualOrder"])),
                    "order readback",
                )
                ranks.extend((after["manualRanks"][k], i) for k, i in item["positions"].items())
        if reply.is_success:
            check(
                all(type(rank) is int for rank, _ in ranks)
                and [i for _, i in sorted(ranks)] == [0, 1]
                and len(set(x for x, _ in ranks)) == 2,
                "rank order",
            )
        for t, delta in zip(targets, revisions):
            t["revision"] += delta
        results[name] = {"status": reply.status_code, "revisionDelta": revisions}
    for target in targets:
        response = await client.post(
            API + f"targets/{target['targetId']}/disconnect",
            json={"connectionEpoch": target["connectionEpoch"]},
        )
        check(response.status_code == 200, "disconnect")
    return results


async def capture(report, name, action):
    try:
        report[name] = await action
    except CheckFailed as exc:
        report.setdefault("errors", {})[name] = str(exc)
    except Exception as exc:
        # No exception text from HTTP/SSH clients, SQLite, browser output or the service.
        report.setdefault("errors", {})[name] = type(exc).__name__


async def probe(root, port, binary, dist, report):
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    async with AsyncExitStack() as stack:
        hosts = []
        for label in ("left", "right"):
            host = Fixture(root / label)
            host.account = label
            host.pending = None
            host.running = False
            host.loaded.clear()
            host.saved = {ACTIVE, SAVED}
            hosts.append(await stack.enter_async_context(host.listen()))
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        for restart in (False, True):
            server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
            with server as (initial, cert, db):
                check(bool(initial) != restart, "bootstrap once")
                async with httpx.AsyncClient(
                    base_url=url,
                    headers={"Origin": url, "Accept-Encoding": "identity"},
                    verify=ssl.create_default_context(cafile=str(cert)),
                    trust_env=False,
                    event_hooks={"response": [rust_contract.async_response]},
                    timeout=20,
                ) as client:
                    if restart:
                        session = await login(client, password)
                        view = (await client.get(API + "appearance")).json()
                        report["restart"] = {
                            "admin": session["user"]["username"] == "admin",
                            "appearanceRevision": view["revision"],
                        }
                        continue
                    html = await client.get("/login")
                    check(
                        html.status_code == 200 and html.content == (dist / "index.html").read_bytes(),
                        "frontend",
                    )
                    report["indexSha256"] = hashlib.sha256(html.content).hexdigest()
                    await capture(report, "anonymous", anonymous(client, reference=binary is None))
                    await capture(report, "auth", rotate(client, initial, password))
                    await capture(report, "E02", events(client, url, cert))
                    await capture(report, "H016", browser(url, password))
                    await capture(report, "H114", order(client, hosts))
            if not restart:
                report["database"] = db_snapshot(db)
        report["native"] = [
            {
                "calls": dict(Counter(f["method"] for f in h.frames if "method" in f)),
                "socket": bool(h.paths),
                "responses": len(h.responses),
            }
            for h in hosts
        ]


def verify(report, candidate):
    """Reject regressions even for a known gap, such as a failed write increasing a revision."""
    failures = list(report.get("errors", {}))
    gaps = []
    routes = report.get("anonymous", {})
    deviations = routes.get("deviations", {})
    if candidate and deviations == {ORDER: 405}:
        gaps.append("H114.anonymous")
    elif deviations:
        failures.append("anonymous.status")
    if routes.get("placeholders"):
        failures.append("anonymous.placeholders")
    if routes.get("count") != 114:
        failures.append("anonymous.count")
    if report.get("auth") != {"rotated": True, "stale": 401} or "E02" not in report:
        failures.append("identity")
    ui = report.get("H016", {})
    if candidate and (ui.get("status"), ui.get("feedback"), ui.get("after")) == (422, "rejected", 0):
        gaps.append("H016")
    elif (ui.get("status"), ui.get("feedback"), ui.get("after")) != (200, "saved", 1):
        failures.append("H016.result")
    if (
        not all(ui.get(k) for k in ("fullSettings", "wss", "workspace"))
        or ui.get("writes") != 1
        or ui.get("before") != 0
    ):
        failures.append("browser")
    if report.get("restart") != {"admin": True, "appearanceRevision": ui.get("after")}:
        failures.append("restart.readback")
    revision = 0
    for name, n in (("single", 1), ("cross", 2)):
        value = report.get("H114", {}).get(name, {})
        if candidate and value == {"status": 405, "revisionDelta": [0] * n}:
            gaps.append("H114." + name)
        elif value == {"status": 200, "revisionDelta": [1] * n}:
            revision += n
        else:
            failures.append("H114." + name)
    db = report.get("database", {})
    # Password rotation must not be counted as a third interactive login.
    if db.get("auditedLogins") != 2:
        failures.append("database.loginAudit")
    if (db.get("schema"), db.get("users"), db.get("operations"), db.get("orderRevision")) != (
        25,
        1,
        0,
        revision,
    ):
        failures.append("database.state")
    native = report.get("native", [])
    if len(native) != 2:
        failures.append("native.targets")
    for host in native:
        calls = host["calls"]
        if (
            not host["socket"]
            or host["responses"]
            or not calls.get("thread/list")
            or not calls.get("account/read")
        ):
            failures.append("native.read")
        if calls.keys() - {"initialize", "initialized", "account/read", "thread/list", "thread/loaded/list"}:
            failures.append("native.sideEffect")
    return sorted(set(failures)), gaps


async def compare(binary, dist):
    reports = {}
    ports = set()
    with tempfile.TemporaryDirectory(prefix="rcdiff-") as tmp:
        for name, program in (("python", None), ("rust", binary)):
            port = free_port()
            while port in ports or port in (6201, 6202, 7002, 8001):
                port = free_port()
            ports.add(port)
            root = Path(tmp) / name
            root.mkdir(mode=0o700)
            report = reports[name] = {}
            with private_environment(root):
                try:
                    await probe(root, port, program, dist, report)
                except Exception as exc:
                    report.setdefault("errors", {})["fixture"] = type(exc).__name__
            report["failures"], report["knownGaps"] = verify(report, program is not None)
    for key in ("indexSha256", "auth", "E02"):
        if reports["python"].get(key) != reports["rust"].get(key):
            reports["rust"]["failures"].append("pair." + key)
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, default=ROOT / "frontend/dist")
    args = parser.parse_args()
    result = asyncio.run(compare(args.binary.resolve(strict=True), args.dist.resolve(strict=True)))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    if any(x["failures"] for x in result.values()):
        return 1
    return 2 if result["rust"]["knownGaps"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
