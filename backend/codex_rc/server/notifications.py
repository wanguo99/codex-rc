"""Device-bound opt-in alerts. Never retain chat, tool or command content."""

import asyncio
import base64
import hashlib
import hmac
import http.client
import json
import secrets
import sqlite3
from collections import OrderedDict
from time import monotonic, time
from typing import Literal
from urllib.parse import urlsplit

import http_ece
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException, Request
from py_vapid import sign
from pydantic import Field, field_validator, model_validator

from .appearance import account_appearance
from .schemas import StrictBody

HOSTS = {
    "web.push.apple.com",
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "wns2-pn1p.notify.windows.com",
}
MESSAGES = {
    "approval": "有工具或操作等待审批",
    "question": "有问题等待回答",
    "complete": "任务已完成",
    "failure": "任务执行异常",
    "test": "测试通知已送达",
}


def encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def decode(value):
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


class PushKeys(StrictBody):
    auth: str = Field(max_length=32)
    p256dh: str = Field(max_length=100)

    @model_validator(mode="after")
    def validate_keys(self):
        if len(decode(self.auth)) != 16 or len(decode(self.p256dh)) != 65:
            raise ValueError("Invalid subscription")
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), decode(self.p256dh))
        return self


class PushSubscription(StrictBody):
    endpoint: str = Field(max_length=2048)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def validate_url(cls, value):
        u = urlsplit(value)
        if not (
            value.isascii()
            and value.isprintable()
            and u.scheme == "https"
            and u.netloc in HOSTS
            and len(u.path) > 1
            and not u.fragment
            and " " not in value
        ):
            raise ValueError("Invalid push service")
        return value


class NotificationChange(StrictBody):
    subscription: PushSubscription | None = None
    barkKey: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{8,128}$")

    @model_validator(mode="after")
    def one_change(self):
        if len(self.model_fields_set) != 1:
            raise ValueError("Select one channel")
        return self


class NotificationStatus(StrictBody):
    publicKey: str
    enabled: bool
    bark: bool


class DeliveryResult(StrictBody):
    channel: Literal["web", "bark", "failed"]


class NotificationLink(StrictBody):
    target: str
    thread: str


def public(key):
    return encode(
        key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )


def web_request(key, subscription, payload):
    u = urlsplit(subscription.endpoint)
    jwt = sign(
        dict(aud="https://" + u.netloc, sub="https://github.com/wanguo99/codex-rc", exp=int(time()) + 3600),
        key,
    )
    body = http_ece.encrypt(
        json.dumps(payload).encode(),
        private_key=ec.generate_private_key(ec.SECP256R1()),
        dh=decode(subscription.keys.p256dh),
        auth_secret=decode(subscription.keys.auth),
    )
    return {
        "Authorization": f"vapid t={jwt},k={public(key)}",
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": "60",
        "Urgency": "high",
    }, body


def post(url, headers, body):
    # Direct TLS, fixed providers only. No proxy, redirects, URL or body logging.
    u = urlsplit(url)
    if u.netloc not in HOSTS and url != "https://api.day.app/push":
        return 0
    client = http.client.HTTPSConnection(u.netloc, timeout=6)
    try:
        client.request("POST", u.path + ("?" + u.query if u.query else ""), body, headers)
        response = client.getresponse()
        if u.netloc == "api.day.app" and response.status == 200:
            result = json.loads(response.read(4096))
            return 200 if isinstance(result, dict) and result.get("code") == 200 else 0
        return response.status
    except (http.client.HTTPException, OSError, ValueError):
        return 0
    finally:
        client.close()


def interaction_current(entry, thread, kind, ident):
    if kind not in ("approval", "question"):
        return True
    state = entry.manager.require(thread)
    request = state.pending.get(ident) or state.async_pending.get(ident)
    return request is not None and not request.submitted


class Notifications:
    def __init__(self, connections, config):
        self.connections = connections
        self.repo = connections.registry.repo
        self.config = config
        self.cipher = AESGCM(hmac.digest(config.session_key, b"central-notifications-v2", "sha256"))
        self.key_cipher = AESGCM(hmac.digest(config.session_key, b"central-push-vapid-v1", "sha256"))
        self.private = None
        self.queue = asyncio.Queue(maxsize=128)
        self.seen = OrderedDict()
        self.links = OrderedDict()
        self.visible_tabs = {}

    def visibility(self, tab, owner, visible):
        # A frozen browser may disappear without a final visibility event.
        if visible:
            self.visible_tabs[tab] = (owner.user_id, owner.device_id, monotonic() + 45)
        else:
            self.visible_tabs.pop(tab, None)

    def foreground(self, user, device):
        now = monotonic()
        return any(u == user and d == device and until > now for u, d, until in self.visible_tabs.values())

    def key(self):
        if self.private is None:
            aad = b"central-push-vapid-v1"
            with self.repo.db(write=True) as db:
                row = db.execute("SELECT nonce,ciphertext FROM central_push_key WHERE id=1").fetchone()
                if row:
                    pem = self.key_cipher.decrypt(*row, aad)
                    key = serialization.load_pem_private_key(pem, None)
                else:
                    key = ec.generate_private_key(ec.SECP256R1())
                    pem = key.private_bytes(
                        serialization.Encoding.PEM,
                        serialization.PrivateFormat.PKCS8,
                        serialization.NoEncryption(),
                    )
                    nonce = secrets.token_bytes(12)
                    db.execute(
                        "INSERT INTO central_push_key VALUES(1,?,?)",
                        (nonce, self.key_cipher.encrypt(nonce, pem, aad)),
                    )
            self.private = key
        return self.private

    def load(self, db, user, device):
        row = db.execute(
            "SELECT data FROM central_push_subscriptions WHERE user_id=? AND device_id=?", (user, device)
        ).fetchone()
        if not row:
            return {}
        raw = decode(row[0])
        return json.loads(self.cipher.decrypt(raw[:12], raw[12:], (user + ":" + device).encode()))

    def save(self, db, user, device, data):
        sub = data.get("subscription")
        if not sub and not data.get("barkKey"):
            db.execute(
                "DELETE FROM central_push_subscriptions WHERE user_id=? AND device_id=?", (user, device)
            )
            return
        digest = hashlib.sha256(sub["endpoint"].encode()).hexdigest() if sub else "device:" + device
        if sub:
            db.execute(
                """DELETE FROM central_push_subscriptions WHERE endpoint_digest=?
                AND NOT EXISTS (SELECT 1 FROM web_sessions s
                WHERE s.device_id=central_push_subscriptions.device_id AND s.expires_at>?)""",
                (digest, time()),
            )
        nonce = secrets.token_bytes(12)
        sealed = encode(
            nonce + self.cipher.encrypt(nonce, json.dumps(data).encode(), (user + ":" + device).encode())
        )
        db.execute(
            """INSERT INTO central_push_subscriptions VALUES(?,?,?,?) ON CONFLICT(device_id)
            DO UPDATE SET endpoint_digest=excluded.endpoint_digest,data=excluded.data""",
            (device, user, digest, sealed),
        )

    def settings(self, owner, change=None, origin=None):
        try:
            key = public(self.key())
            with self.repo.db(write=change is not None) as db:
                self.connections.registry.require_active(db, owner)
                data = self.load(db, owner.user_id, owner.device_id)
                if change:
                    if origin not in self.config.origins:
                        raise HTTPException(403, "来源无效。")
                    data.update(change.model_dump(exclude_unset=True), origin=origin)
                    self.save(db, owner.user_id, owner.device_id, data)
            return NotificationStatus(
                publicKey=key, enabled=bool(data.get("subscription")), bark=bool(data.get("barkKey"))
            )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "此浏览器已有其他订阅，请先取消旧订阅。") from None
        except (InvalidTag, ValueError):
            raise HTTPException(503, "无法读取通知配置。") from None

    def current(self, user, device, data):
        with self.repo.db() as db:
            current = self.load(db, user, device) == data
        return current and self.repo.active_device(user, device)

    async def send(self, user, device, data, ticket, kind, valid=None):
        async def ready():
            return (valid is None or await valid()) and self.current(user, device, data)

        payload = dict(ticket=ticket, body=MESSAGES[kind], device=device)
        if data.get("subscription") and await ready():
            key = self.key()
            try:
                sub = PushSubscription.model_validate(data["subscription"])
                headers, body = web_request(key, sub, payload)
            except (PermissionError, HTTPException, KeyError):
                raise
            except Exception:
                # Only local preparation failed. No provider has received a request.
                self.connections.observations["notificationErrors"] += 1
                status = 0
            else:
                status = await asyncio.to_thread(post, sub.endpoint, headers, body)
            if 200 <= status < 300:
                return "web"
            if status in (404, 410):
                with self.repo.db(write=True) as db:
                    if self.load(db, user, device) != data:
                        return "failed"
                    data.pop("subscription")
                    self.save(db, user, device, data)
        if data.get("barkKey") and await ready():
            body = dict(device_key=data["barkKey"], title="Codex RC", body=MESSAGES[kind])
            if ticket and data["origin"] in self.config.origins:
                body["url"] = data["origin"] + "/#notice=" + ticket
            status = await asyncio.to_thread(
                post,
                "https://api.day.app/push",
                {"Content-Type": "application/json"},
                json.dumps(body).encode(),
            )
            if status == 200:
                return "bark"
        return "failed"

    def enqueue(self, entry, thread, kind, ident):
        if not isinstance(ident, str) or not ident or len(ident) > 256 or self.queue.full():
            return
        key = (entry.target, entry.manager.epoch, thread, kind, ident)
        if key in self.seen:
            return
        self.seen[key] = (entry.owner.user_id, entry.owner.workspace_id)
        if len(self.seen) > 2048:
            self.seen.popitem(last=False)
        self.queue.put_nowait((monotonic(), key))

    def mutes_changed(self, owner, changed):
        # Keep deduplication keys but retire pending and in-flight deliveries
        # across either edge of a mute. The native event path stays free of I/O.
        group = (owner.user_id, owner.workspace_id)
        for key, recipient in self.seen.items():
            target, _, thread, _, _ = key
            if recipient == group and (target, thread) in changed:
                self.seen[key] = None
        for ticket, (_, recipient, _, key) in list(self.links.items()):
            target, _, thread, _, _ = key
            if recipient == group and (target, thread) in changed:
                del self.links[ticket]

    def live(self, target, epoch, thread):
        entry = self.connections.active.get(target)
        if (
            not entry
            or not entry.online
            or entry.rpc.closed.is_set()
            or not entry.manager.synchronized
            or entry.manager.epoch != epoch
            or thread not in entry.manager.verified
        ):
            raise KeyError()
        self.connections.permitted(entry)
        entry.manager.require(thread)
        return entry

    async def deliver(self, created, key):
        target, epoch, thread, kind, ident = key
        entry = self.live(target, epoch, thread)
        owner = entry.owner
        group = (owner.user_id, owner.workspace_id)
        if self.seen.get(key) != group:
            return
        with self.repo.db() as db:
            devices = [
                r[0]
                for r in db.execute(
                    """SELECT p.device_id FROM central_push_subscriptions p WHERE p.user_id=?
                    AND EXISTS (SELECT 1 FROM web_sessions s WHERE s.device_id=p.device_id AND s.expires_at>?)""",
                    (owner.user_id, time()),
                )
            ]
        devices = [d for d in devices if not self.foreground(owner.user_id, d)]
        if not devices:
            return

        async def allowed():
            settings = (await asyncio.to_thread(account_appearance, self.config.database, owner)).settings
            return settings is None or settings.allows_notification(target, thread, kind)

        if not await allowed():
            return

        def valid():
            if (
                self.seen.get(key) != group
                or monotonic() - created > 60
                or self.live(target, epoch, thread) is not entry
            ):
                return False
            return interaction_current(entry, thread, kind, ident)

        if not valid():
            return
        await entry.usage.account_identity(fresh=True, allow_accountless=True)
        for device in devices:
            if not valid():
                break
            with self.repo.db() as db:
                data = self.load(db, owner.user_id, device)
            if not data:
                continue
            ticket = secrets.token_urlsafe(24)
            self.links[ticket] = (monotonic() + 86400, group, device, key)
            if len(self.links) > 2048:
                self.links.popitem(last=False)

            async def deliverable(device=device):
                # The user may mute while account verification, another device
                # or the primary provider is in flight. Check before each send.
                return await allowed() and valid() and not self.foreground(owner.user_id, device)

            await self.send(owner.user_id, device, data, ticket, kind, deliverable)

    async def run(self):
        while True:
            item = await self.queue.get()
            try:
                await self.deliver(*item)
            except Exception:
                # Delivery is best effort. Never propagate a provider failure into the native reader.
                self.connections.observations["notificationErrors"] += 1
            finally:
                self.queue.task_done()


def install_notifications(app, service, require):

    @app.get("/api/v2/notifications", response_model=NotificationStatus)
    async def notification_status(request: Request):
        return service.settings(require(request))

    @app.put("/api/v2/notifications", response_model=NotificationStatus)
    async def change_notification(request: Request, change: NotificationChange):
        return service.settings(require(request), change, request.headers.get("origin"))

    @app.post("/api/v2/notifications/test", response_model=DeliveryResult)
    async def test_notification(request: Request):
        owner = require(request)
        with service.repo.db() as db:
            data = service.load(db, owner.user_id, owner.device_id)
        return {"channel": await service.send(owner.user_id, owner.device_id, data, "", "test")}

    @app.get("/api/v2/notifications/open/{ticket}", response_model=NotificationLink)
    async def open_notification(request: Request, ticket: str):
        owner = require(request)
        try:
            expires, group, device, key = service.links[ticket]
            if (
                expires < monotonic()
                or group != (owner.user_id, owner.workspace_id)
                or device != owner.device_id
            ):
                raise KeyError()
            settings = (
                await asyncio.to_thread(
                    account_appearance, service.config.database, owner, registry=service.connections.registry
                )
            ).settings
            # Settings reads can yield to a mute, logout or reconnect.
            if ticket not in service.links or expires < monotonic():
                raise KeyError()
            with service.repo.db() as db:
                service.connections.registry.require_active(db, owner)
            target, epoch, thread, kind, ident = key
            entry = service.live(target, epoch, thread)
            if (entry.owner.user_id, entry.owner.workspace_id) != group:
                raise KeyError()
            # A delayed push must still need attention. An already displayed
            # notification can still navigate to a resolved interaction.
            if request.headers.get("X-RC-Notification-Check") == "display":
                if (
                    service.foreground(owner.user_id, device)
                    or (settings and not settings.allows_notification(target, thread, kind))
                    or not interaction_current(entry, thread, kind, ident)
                ):
                    raise KeyError()
            elif settings and settings.is_muted(target, thread):
                raise KeyError()
            return {"target": target, "thread": thread}
        except (KeyError, PermissionError):
            raise HTTPException(404, "通知已过期或会话不可用。") from None
