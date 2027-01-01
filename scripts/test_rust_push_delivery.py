"""P5-04/08. Device delivery and account preferences on a loopback-only Linux network."""

import argparse
import asyncio
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import http_ece

import rust_matrix_container

from codex_rc.server.appearance import DEFAULT_MENU_ORDER
from codex_rc.server.notifications import MESSAGES, encode, public
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment
from rust_fixture import ACTIVE, SAVED, approval, eventually, login, question, success
from test_rust_intent import IntentHost
from test_rust_roles import create
from test_rust_scopes import appearance
from test_rust_workspace_events import attach, pending
from test_rust_workspace_frames import count, first, profile, stream
from test_rust_workspace_presence import barrier, notice, report

HOSTS = ("web.push.apple.com", "api.day.app")
ALERT = "有工具或操作等待审批"
TEST = "测试通知已送达"
KINDS = ("approval", "question", "complete", "failure")
DISPLAY = {"X-RC-Notification-Check": "display"}


def tls(root):
    now = datetime.now(timezone.utc)
    ca, site = [ec.generate_private_key(ec.SECP256R1()) for _ in range(2)]
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Fixture only")])
    for key, name in [(ca, "ca"), (site, "site")]:
        cert = (
            x509.CertificateBuilder()
            .subject_name(issuer if key is ca else x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.BasicConstraints(ca=key is ca, path_length=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), False)
            .add_extension(
                x509.KeyUsage(True, False, False, False, False, key is ca, key is ca, False, False), True
            )
        )
        if key is site:
            cert = cert.add_extension(x509.SubjectAlternativeName(list(map(x509.DNSName, HOSTS))), False)
        (root / name).write_bytes(cert.sign(ca, hashes.SHA256()).public_bytes(serialization.Encoding.PEM))
    (root / "key").write_bytes(
        site.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )


def isolate():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    check(sys.platform == "linux" and os.geteuid(), "unprivileged Linux fixture required")
    source = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory() as private:
        root = Path(private)
        tls(root)
        scratch = root / "scratch"
        scratch.mkdir(mode=0o700)
        user = f"{os.geteuid()}:{os.getegid()}"
        (root / "passwd").write_text(f"fixture:x:{user}::/r:/bin/false\nnobody:x:65534:65534::/:/bin/false\n")
        cmd = [
            "docker",
            "run",
            "--rm",
            "--read-only",
            "--mount",
            f"type=bind,src={scratch},dst=/r",
            "-e",
            "TMPDIR=/r",
            "-e",
            "HOME=/r",
            "--network",
            "none",
            "--user",
            user,
            "--pull",
            "never",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--sysctl",
            "net.ipv4.ip_unprivileged_port_start=0",
            "-e",
            "PYTHONPATH=/work/backend:/work/tests:/work/scripts",
            "-w",
            "/work",
        ]
        for host in HOSTS:
            cmd.extend(["--add-host", f"{host}:127.0.0.1"])
        for path, dest in [
            (root, "/provider"),
            (root / "passwd", "/etc/passwd"),
            (root / "ca", "/etc/ssl/certs/ca-certificates.crt"),
            (root / "ca", "/usr/lib/ssl/cert.pem"),
            (args.binary, "/work/candidate"),
            (args.dist, "/work/dist"),
            (source / ".venv/lib/python3.13/site-packages", "/opt/python/lib/python3.13/site-packages"),
            *((source / d, "/work/" + d) for d in ("backend", "tests", "scripts")),
        ]:
            cmd.extend(["--mount", f"type=bind,src={path.resolve(strict=True)},dst={dest},readonly"])
        with rust_matrix_container.mount(root, cmd):
            subprocess.run(
                cmd
                + [
                    "codex-rc-rust-builder:1.101.0",
                    "python",
                    "-B",
                    "-P",
                    "-c",
                    "from test_rust_push_delivery import run; run()",
                ],
                check=True,
            )


class Provider:
    def __init__(self):
        self.keys = {}
        self.calls = asyncio.Queue()
        self.code = 201
        self.before_reply = None

    async def subscribe(self, client, tag):
        key = ec.generate_private_key(ec.SECP256R1())
        auth = os.urandom(16)
        self.keys[tag] = key, auth, client.headers["X-RC-Device"]
        sub = dict(endpoint=f"https://{HOSTS[0]}/{tag}", keys=dict(auth=encode(auth), p256dh=public(key)))
        success(await client.put("notifications", json=dict(subscription=sub)))
        success(await client.put("notifications", json=dict(barkKey="fixture-" + tag)))

    async def handle(self, reader, writer):
        try:
            if not (first_byte := await reader.read(1)):
                return
            request = (first_byte + await reader.readuntil(b"\r\n\r\n")).decode("ascii").split("\r\n")
            method, path, _ = request[0].split(" ")
            check(method == "POST", "provider method")
            headers = dict(s.split(": ", 1) for s in request[1:] if s)
            body = await reader.readexactly(int(headers["Content-Length"]))
            if headers["Host"] == HOSTS[0]:
                tag = path[1:]
                key, auth, device = self.keys[tag]
                check(headers["Authorization"].startswith("vapid t="), "VAPID")
                data = json.loads(http_ece.decrypt(body, private_key=key, auth_secret=auth))
                check(set(data) == {"device", "ticket", "body"} and data["device"] == device, "device")
                event, status = ("web", tag, data), self.code
                if self.before_reply:
                    callback, self.before_reply = self.before_reply, None
                    await callback()
            else:
                check(path == "/push" and headers["Host"] == HOSTS[1], "Bark path")
                data = json.loads(body)
                event, status = ("bark", data["device_key"].removeprefix("fixture-"), data), 200
            writer.write(
                f"HTTP/1.1 {status} Fixture\r\nContent-Length: 12\r\nConnection: close\r\n\r\n".encode()
                + b'{"code":200}'
            )
            await writer.drain()
            await self.calls.put(event)
        except Exception as exc:
            await self.calls.put(exc)
        finally:
            writer.close()

    async def receive(self):
        event = await asyncio.wait_for(self.calls.get(), 8)
        if isinstance(event, Exception):
            raise event
        return event

    async def expect(self, channel, tag, body):
        actual, name, data = await self.receive()
        check(
            (actual, name, data.get("body")) == (channel, tag, body),
            ("provider sequence", channel, tag, body, actual, name),
        )
        return data

    async def ticket(self, kind):
        value = (await self.expect("web", "phone", MESSAGES[kind]))["ticket"]
        check(bool(value), "automatic notification has a jump")
        return "notifications/open/" + value


@asynccontextmanager
async def targets(root):
    async with (
        IntentHost(root / "left").listen() as left,
        IntentHost(root / "right").listen() as right,
        IntentHost(root / "other").listen() as other,
    ):
        (root / "known_hosts").write_bytes(
            b"".join((h.root / "known_hosts").read_bytes() for h in (left, right, other))
        )
        yield left, right, other


async def save(client, **fields):
    view = success(await client.get("appearance"))
    body = appearance(view["revision"], "dark")
    body["settings"].update(view["settings"] or {})
    body["settings"].update(fields)
    saved = success(await client.put("appearance", json=body))
    check(saved["revision"] == view["revision"] + 1, "one settings revision")
    check(all(saved["settings"][k] == v for k, v in fields.items()), "saved notification settings")
    return saved


async def check_link(client, path, target, *, display=True, click=True):
    for headers, allowed in [(DISPLAY, display), ({}, click)]:
        result = await client.get(path, headers=headers)
        check(result.status_code == (200 if allowed else 404), ("display" if headers else "click", allowed))
        if allowed:
            check(result.json() == dict(target=target, thread=ACTIVE), "original jump destination")


async def emit(host, kind, sequence):
    if kind in ("approval", "question"):
        frame = approval() if kind == "approval" else question()
        frame["id"] = sequence
        frame["params"]["itemId"] = f"item-{sequence}"
        await host.broadcast(frame)
    else:
        status = {"complete": "completed", "failure": "failed"}[kind]
        await host.emit("turn/completed", turn=dict(id=f"turn-{sequence}", status=status, items=[]))


async def resolve_requests(host, owner, base, *ids):
    for request in ids:
        await host.emit("serverRequest/resolved", requestId=request)
    await pending(owner, base, [])


def mute_owners(central):
    personal = central.with_name(central.name + ".personal.sqlite3")
    with closing(sqlite3.connect(personal.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT user,workspace,target,thread,scope FROM thread_mute_owners").fetchall()


async def offline_mutes(provider, host, owner, peer, outsider, state, central, base, target):
    same = dict(target=target, threadId=ACTIVE)
    offline = dict(target="offline", threadId=ACTIVE)
    check(not success(await outsider.get("targets"))["items"], "unrelated account has no targets")
    await emit(host, "complete", 110)
    old = await provider.ticket("complete")
    await check_link(owner, old, target)
    await check_link(outsider, old, target, display=False, click=False)

    async with stream(peer, state) as page:
        await first(page)
        await report(page, False)

        async def change_unrelated_settings():
            # The single worker is waiting on this TLS response. The native
            # pending index proves the next request was observed before PUT.
            await emit(host, "question", 112)
            await pending(owner, base, [ACTIVE])
            await save(outsider, mutedSessions=[same, offline])
            check(not mute_owners(central), "offline settings never inherit another owner's account")
            check(success(await owner.get("appearance"))["settings"] is None, "foreign settings isolated")
            await barrier(page)
            await check_link(owner, old, target)
            view = await save(peer, sessionMenuOrder=list(reversed(DEFAULT_MENU_ORDER)))
            await notice(page, view["revision"])
            await barrier(page)
            await check_link(owner, old, target)
            provider.code = 201

        provider.code, provider.before_reply = 503, change_unrelated_settings
        await emit(host, "failure", 111)
        sending = await provider.ticket("failure")
        bark = await provider.expect("bark", "phone", MESSAGES["failure"])
        check(bark["url"].endswith("#notice=" + sending.rsplit("/", 1)[1]), "original fallback ticket")
        queued = await provider.ticket("question")
        for link in (sending, queued):
            await check_link(owner, link, target)

        previous = success(await outsider.get("appearance"))
        check(previous["settings"]["mutedSessions"] == [same, offline], "offline IDs round trip")
        current = await save(outsider, mutedSessions=[offline])
        previous["settings"]["mutedSessions"] = []
        check((await outsider.put("appearance", json=previous)).status_code == 409, "stale removal")
        check(success(await outsider.get("appearance")) == current, "unrelated offline mute retained")
        await barrier(page)
        for link in (old, sending, queued):
            await check_link(owner, link, target)
        layout = await save(
            peer,
            sessionMenuActions=["plan", "goal"],
            planStageOrder="unfinished",
            chatSwipeLeft="menu",
            chatButtons=[],
        )
        await notice(page, layout["revision"])
        await barrier(page)
        await check_link(owner, queued, target)
        # A plan-only revision uses the shared invalidation frame, but does
        # not revoke a live device ticket for an unrelated pending question.
        stage = await save(peer, planStageOrder="forward")
        check(stage["settings"] == layout["settings"] | {"planStageOrder": "forward"}, "plan only")
        await notice(page, stage["revision"])
        await barrier(page)
        await check_link(owner, queued, target)
        stale = appearance(stage["revision"] - 1, "light")
        stale["settings"]["mutedSessions"] = [same]
        check((await owner.put("appearance", json=stale)).status_code == 409, "rejected mute")
        await barrier(page)
        await check_link(owner, queued, target)
        await resolve_requests(host, owner, base, 112)
        await check_link(owner, queued, target, display=False)
        combined = await save(peer, chatButtons=["plan"], mutedSessions=[same])
        await notice(page, combined["revision"])
        await barrier(page)
        await check_link(owner, queued, target, display=False, click=False)
        cleared = await save(owner, mutedSessions=[])
        await notice(page, cleared["revision"])
        await barrier(page)
        await check_link(owner, queued, target, display=False, click=False)
    await count(owner, 0)


async def owner_mutes(provider, host, second, owner, peer, central, base, target):
    _, other = await attach(second, owner)
    same = dict(target=target, threadId=ACTIVE)
    offline = dict(target=target, threadId=SAVED)
    identity = success(await owner.get("auth/session"))
    account = success(await owner.get(base + "/preferences"))["scope"]
    expected = (identity["user"]["id"], identity["workspace"]["id"], target, ACTIVE, account)
    await emit(second, "complete", 120)
    unaffected = await provider.ticket("complete")
    await emit(host, "complete", 121)
    old = await provider.ticket("complete")
    await save(peer, mutedSessions=[offline])
    await check_link(owner, old, target)
    check(not mute_owners(central), "unloaded thread has no verified mute owner")

    async def change_owner_settings():
        await emit(host, "approval", 123)
        await pending(owner, base, [ACTIVE])
        changed = await save(peer, sessionMenuActions=["goal", "plan"], mutedSessions=[offline, same])
        check(success(await owner.get("appearance")) == changed, "one combined cross-device change")
        check(mute_owners(central) == [expected], "only the verified owner and thread are bound")
        await check_link(owner, old, target, display=False, click=False)
        await check_link(owner, unaffected, other["target"])
        await pending(owner, base, [ACTIVE])
        await save(peer, mutedSessions=[offline])
        check(not mute_owners(central), "removed only the online binding")
        await pending(owner, base, [ACTIVE])
        provider.code = 201

    provider.code, provider.before_reply = 503, change_owner_settings
    await emit(host, "failure", 122)
    sending = await provider.ticket("failure")
    # The worker must reach the other target without falling back or
    # resurrecting approval 123 after the immediate unmute.
    await emit(second, "complete", 124)
    await check_link(owner, await provider.ticket("complete"), other["target"])
    await check_link(owner, unaffected, other["target"])
    for link in (old, sending):
        await check_link(owner, link, target, display=False, click=False)
    requests = success(await owner.get(f"{base}/threads/{ACTIVE}/interactions"))["pending"]
    check(len(requests) == 1 and requests[0]["contextVersion"], "approval still actionable after unmute")
    await resolve_requests(host, owner, base, 123)
    await save(peer, mutedSessions=[same])
    await emit(second, "failure", 125)
    await check_link(owner, await provider.ticket("failure"), other["target"])
    await save(owner, mutedSessions=[])


async def policies(provider, host, guard, owner, peer, outsider, base, target):
    await attach(guard, outsider)
    await provider.subscribe(outsider, "observer")

    async def both_pending():
        items = success(await owner.get(base + "/pending"))["items"]
        return any(row["threadId"] == ACTIVE and row["pendingCount"] == 2 for row in items)

    async def batch(sequence, expected):
        # All four events enter through the same native stream. Once the two
        # requests are pending, an independent account's push marks the end of
        # this batch on the shared worker, even if every type was disabled.
        kinds = ("complete", "failure", "approval", "question")
        for offset, kind in enumerate(kinds):
            await emit(host, kind, sequence + offset)
        await eventually(both_pending)
        await emit(guard, "complete", sequence)
        for kind in kinds:
            if kind in expected:
                await check_link(owner, await provider.ticket(kind), target)
        await provider.expect("web", "observer", MESSAGES["complete"])
        await resolve_requests(host, owner, base, sequence + 2, sequence + 3)

    for index, kind in enumerate(KINDS):
        await save(peer, notifications=[kind])
        await batch(200 + 10 * index, [kind])
    await save(peer, notifications=[])
    await batch(240, [])

    for index, (follow, popup) in enumerate(((False, False), (False, True), (True, False), (True, True))):
        await save(peer, notifications=list(KINDS), pushFollowsPopup=follow, autoInteractionPopup=popup)
        await batch(300 + 10 * index, KINDS if not follow or popup else [])
        await save(peer, mutedSessions=[dict(target=target, threadId=ACTIVE)])
        await batch(305 + 10 * index, [])
        await save(peer, mutedSessions=[])

    # A preference edit between the primary and fallback must also govern
    # the queued question and delayed display. Existing clicks still work.
    for seq, fields in [(400, dict(notifications=["failure"])), (410, dict(autoInteractionPopup=False))]:
        await save(peer, notifications=list(KINDS), pushFollowsPopup=True, autoInteractionPopup=True)

        async def disable():
            await emit(host, "question", seq + 1)
            await pending(owner, base, [ACTIVE])
            await save(peer, **fields)
            provider.code = 201

        provider.code, provider.before_reply = 503, disable
        await emit(host, "complete", seq)
        link = await provider.ticket("complete")
        await emit(guard, "complete", seq)
        await provider.expect("web", "observer", MESSAGES["complete"])
        await check_link(owner, link, target, display=False)
        await resolve_requests(host, owner, base, seq + 1)
    await save(peer, pushFollowsPopup=False)


async def exercise(root, binary):
    provider = Provider()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain("/provider/site", "/provider/key")
    async with (
        await asyncio.start_server(provider.handle, "127.0.0.1", 443, ssl=ctx) as server,
        targets(root) as (host, second, guard),
        profile(root, binary, Path("/work/dist"), free_port()) as (owner, pwd, url, state, central),
        login(url, state, pwd) as peer,
    ):
        check(server.is_serving(), "local provider")
        # Check trust in the container before either backend attempts delivery.
        for host_name in HOSTS:
            _, writer = await asyncio.open_connection(host_name, 443, ssl=ssl.create_default_context())
            writer.close()
            await writer.wait_closed()
        base, scope = await attach(host, owner)
        await provider.subscribe(owner, "phone")
        await provider.subscribe(peer, "tablet")
        for code, result in [(201, "web"), (503, "bark"), (410, "bark")]:
            provider.code = code
            delivered = success(await owner.post("notifications/test"))
            data = await provider.expect("web", "phone", TEST)
            check(delivered == {"channel": result}, ("test channel", code, delivered["channel"]))
            check(not data["ticket"], "no personal link for test")
            if result == "bark":
                body = await provider.expect("bark", "phone", TEST)
                check(set(body) == {"device_key", "title", "body"}, "no test link")
            cfg = success(await owner.get("notifications"))
            check(cfg["enabled"] == (code != 410) and cfg["bark"], "retired subscription")
            check(provider.calls.empty(), "extra fallback")
        await provider.subscribe(owner, "phone")

        async def replace():
            await provider.subscribe(owner, "replacement")

        # Replace a subscription while its old endpoint's response is pending.
        # A late permanent failure must not retire the new device configuration.
        for expired in (404, 410):
            provider.code, provider.before_reply = expired, replace
            result = success(await owner.post("notifications/test"))
            await provider.expect("web", "phone", TEST)
            check(result == {"channel": "failed"} and provider.calls.empty(), "late expiry ignored")
            check(success(await owner.post("notifications/test")) == {"channel": "bark"}, "current expiry")
            await provider.expect("web", "replacement", TEST)
            await provider.expect("bark", "replacement", TEST)
            state_after = success(await owner.get("notifications"))
            check(not state_after["enabled"] and state_after["bark"], "only expired web removed")
            await provider.subscribe(owner, "phone")

        async def notify(sequence):
            host.pending = dict(approval(), id=sequence)
            host.pending["params"]["itemId"] = f"shell-{sequence}"
            await host.broadcast(host.pending)
            await pending(owner, base, [ACTIVE])

        async def resolve():
            await host.resolve()
            await pending(owner, base, [])

        async with stream(owner, state) as page, stream(peer, state) as other:
            await first(page)
            await first(other)
            await report(page, True)
            await report(other, False)
            provider.code = 503
            await notify(101)
            data = await provider.expect("web", "tablet", ALERT)
            bark = await provider.expect("bark", "tablet", ALERT)
            ticket = data["ticket"]
            check(
                ticket
                and bark
                == dict(
                    device_key="fixture-tablet", title="Codex RC", body=ALERT, url=url + "/#notice=" + ticket
                ),
                "only generic message and scoped jump",
            )
            link = "notifications/open/" + ticket
            check((await owner.get(link)).status_code == 404, "foreign device")
            expected = dict(target=scope["target"], thread=ACTIVE)
            check(success(await peer.get(link, headers=DISPLAY)) == expected, "display")
            await report(other, True)
            check((await peer.get(link, headers=DISPLAY)).status_code == 404, "foreground")
            check(success(await peer.get(link)) == expected, "click")
            await resolve()
            await report(page, False)
            provider.code = 201
            await notify(102)
            await provider.expect("web", "phone", ALERT)
            await resolve()
            await report(page, True)
        await count(owner, 0)
        await notify(103)
        devices = set()
        for _ in range(2):
            channel, name, data = await provider.receive()
            check(channel == "web" and data["body"] == ALERT, "confirmed Web Push only")
            devices.add(name)
        check(devices == {"tablet", "phone"} and provider.calls.empty(), "exit restored both devices")
        await resolve()

        success(await peer.put("notifications", json={"subscription": None}))
        success(await peer.put("notifications", json={"barkKey": None}))
        target = scope["target"]
        _, password = await create(owner, url, state, "outsider")
        async with login(url, state, password, "outsider") as outsider:
            await offline_mutes(provider, host, owner, peer, outsider, state, central, base, target)
            await policies(provider, host, guard, owner, peer, outsider, base, target)

        async def mute():
            await save(peer, mutedSessions=[dict(target=target, threadId=ACTIVE)])

        provider.code = 503
        provider.before_reply = mute
        await notify(104)
        link = await provider.ticket("approval")
        await check_link(owner, link, target, display=False, click=False)
        await resolve()
        await save(peer, mutedSessions=[])
        await check_link(owner, link, target, display=False, click=False)
        provider.code = 201
        await notify(105)
        await provider.expect("web", "phone", ALERT)
        await resolve()
        await owner_mutes(provider, host, second, owner, peer, central, base, target)
        check(not any(h.responses for h in (host, second, guard)), "no native answers")
        check(provider.calls.empty(), "no replay or additional channel")


def run():
    check([name for _, name in socket.if_nameindex()] == ["lo"], "private loopback required")
    for host in HOSTS:
        check({s[4][0] for s in socket.getaddrinfo(host, 443)} == {"127.0.0.1"}, "local fixture DNS")
    for binary in [None, Path("/work/candidate")]:
        with (
            tempfile.TemporaryDirectory() as tmp,
            private_environment(Path(tmp)),
            rust_matrix_container.service(binary is not None),
        ):
            asyncio.run(exercise(Path(tmp), binary))
            print(
                "PASS",
                "Rust" if binary else "Python",
                "local TLS, device presence, scoped mute revocation, four event types and popup policies",
                flush=True,
            )
    finish()


if __name__ == "__main__":
    isolate()
