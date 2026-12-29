"""P5-04, isolated Web Push and Bark on a loopback-only Linux network."""

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import http_ece

from codex_rc.server.notifications import encode, public
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment
from rust_fixture import ACTIVE, approval, login, success
from test_rust_intent import IntentHost
from test_rust_scopes import appearance
from test_rust_workspace_events import attach, pending
from test_rust_workspace_frames import count, first, profile, stream
from test_rust_workspace_presence import report

HOSTS = ("web.push.apple.com", "api.day.app")
ALERT = "有工具或操作等待审批"
TEST = "测试通知已送达"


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
        user = f"{os.geteuid()}:{os.getegid()}"
        (root / "passwd").write_text(
            f"fixture:x:{user}::/tmp:/bin/false\nnobody:x:65534:65534::/:/bin/false\n"
        )
        cmd = [
            "docker",
            "run",
            "--rm",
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
                    await self.before_reply()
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
            ("provider sequence", channel, tag, actual, name),
        )
        return data


async def exercise(root, binary):
    provider = Provider()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain("/provider/site", "/provider/key")
    async with (
        await asyncio.start_server(provider.handle, "127.0.0.1", 443, ssl=ctx) as server,
        IntentHost(root).listen() as host,
        profile(root, binary, Path("/work/dist"), free_port()) as (owner, pwd, url, state, _),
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
            provider.before_reply = None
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
            display = {"X-RC-Notification-Check": "display"}
            check((await owner.get(link)).status_code == 404, "foreign device")
            expected = dict(target=scope["target"], thread=ACTIVE)
            check(success(await peer.get(link, headers=display)) == expected, "display")
            await report(other, True)
            check((await peer.get(link, headers=display)).status_code == 404, "foreground")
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

        async def mute():
            request = appearance(0, "dark")
            request["settings"]["mutedSessions"] = [dict(target=scope["target"], threadId=ACTIVE)]
            success(await peer.put("appearance", json=request))

        success(await peer.put("notifications", json={"subscription": None}))
        success(await peer.put("notifications", json={"barkKey": None}))
        provider.code = 503
        provider.before_reply = mute
        await notify(104)
        ticket = (await provider.expect("web", "phone", ALERT))["ticket"]
        check((await owner.get("notifications/open/" + ticket)).status_code == 404, "mute retires jump")
        await resolve()
        request = appearance(1, "dark")
        request["settings"]["mutedSessions"] = []
        success(await peer.put("appearance", json=request))
        provider.code = 201
        provider.before_reply = None
        await notify(105)
        await provider.expect("web", "phone", ALERT)
        await resolve()
        check(not host.responses and provider.calls.empty(), "no replay or native work")


def run():
    check([name for _, name in socket.if_nameindex()] == ["lo"], "private loopback required")
    for host in HOSTS:
        check({s[4][0] for s in socket.getaddrinfo(host, 443)} == {"127.0.0.1"}, "local fixture DNS")
    for binary in [None, Path("/work/candidate")]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(exercise(Path(tmp), binary))
            print(
                "PASS",
                "Rust" if binary else "Python",
                "local TLS channels and foreground devices",
                flush=True,
            )
    finish()


if __name__ == "__main__":
    isolate()
