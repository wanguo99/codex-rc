"""Opt-in Web Push with minimal payloads; no notification leaves an unconfigured host."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field
from .auth import Identity
from .local_push_storage import PushStorageError, open_store, VAPID

PUSH_HOSTS = {
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "web.push.apple.com",
    "android.googleapis.com",
}


class PushKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(min_length=1, max_length=256, pattern=r"^[A-Za-z0-9_-]+={0,2}$")
    auth: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+={0,2}$")


class Subscription(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=1, max_length=2048)
    keys: PushKeys
    paused: bool = False
    mutedThreads: list[str] = Field(default_factory=list, max_length=200)


def valid_endpoint(endpoint: str) -> bool:
    try:
        u = urlsplit(endpoint)
        return (
            u.scheme == "https"
            and u.hostname in PUSH_HOSTS
            and u.netloc.lower() in {u.hostname, u.hostname + ":443"}
            and not u.fragment
            and bool(u.path and u.path != "/")
        )
    except ValueError:
        return False


def send_web_push(vapid, contact, subscription: Subscription, payload: dict):
    """One bounded HTTPS delivery, no proxy, no redirects or arbitrary hosts."""
    if not vapid or not valid_endpoint(subscription.endpoint):
        return None
    from pywebpush import webpush, WebPushException
    import requests

    class DirectSession(requests.Session):
        def request(self, *args, **kwargs):
            kwargs["allow_redirects"] = False
            return super().request(*args, **kwargs)

    with DirectSession() as session:
        session.trust_env = False
        try:
            webpush(
                subscription_info={
                    "endpoint": subscription.endpoint,
                    "keys": subscription.keys.model_dump(),
                },
                data=json.dumps(payload),
                vapid_private_key=vapid,
                vapid_claims={"sub": contact},
                ttl=60,
                timeout=8,
                requests_session=session,
            )
        except WebPushException as exc:
            if getattr(exc.response, "status_code", None) in (404, 410):
                return "expired"
        except (requests.RequestException, ValueError, TypeError):
            pass
    return None


class Push:
    def __init__(self, auth, manager, contact=None, *, linked_device_active=None):
        self.auth, self.manager, self.contact = auth, manager, contact
        self.linked_device_active = linked_device_active
        self.cipher = None
        self.vapid = None
        self.public_key = None
        with auth.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS push_subscriptions (device TEXT PRIMARY KEY,data TEXT NOT NULL)"
            )
            db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (3)")
        if contact:
            u = urlsplit(contact)
            if not (
                u.scheme == "mailto"
                and "@" in u.path
                and not u.query
                and not u.fragment
                or u.scheme == "https"
                and u.hostname
                and not u.username
                and not u.password
                and not u.query
                and not u.fragment
            ):
                raise ValueError("Push contact must be a mailto or HTTPS contact URI.")
            from py_vapid import Vapid
            from cryptography.hazmat.primitives import serialization

            with auth.db() as db:
                try:
                    cipher, private = open_store(auth, db)
                except (OSError, PushStorageError):
                    logging.getLogger(__name__).warning(
                        "Local push unavailable. Check private storage, key or offline migration."
                    )
                    return
                if private:
                    self.vapid = Vapid.from_pem(private.encode())
                else:
                    self.vapid = Vapid()
                    self.vapid.generate_keys()
                    private = self.vapid.private_key.private_bytes(
                        serialization.Encoding.PEM,
                        serialization.PrivateFormat.PKCS8,
                        serialization.NoEncryption(),
                    ).decode()
                    db.execute("INSERT INTO rc_metadata VALUES (?,?)", (VAPID, cipher.seal("vapid", private)))
                self.cipher = cipher
            public = self.vapid.public_key.public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
            self.public_key = base64.urlsafe_b64encode(public).decode().rstrip("=")

    def status(self, identity: Identity):
        with self.auth.db() as db:
            row = db.execute(
                "SELECT data FROM push_subscriptions WHERE device=?", (identity.device_id,)
            ).fetchone()
        saved = None
        if row and self.cipher:
            saved = Subscription.model_validate_json(
                self.cipher.open("subscription:" + identity.device_id, row[0])
            )
        return {
            "available": bool(self.vapid),
            "publicKey": self.public_key,
            "subscribed": bool(saved),
            "paused": saved.paused if saved else False,
            "mutedThreads": saved.mutedThreads if saved else [],
        }

    def subscribe(self, identity: Identity, subscription: Subscription):
        if not self.vapid:
            raise ValueError("后台通知未配置。")
        if not valid_endpoint(subscription.endpoint):
            raise ValueError("此浏览器推送服务暂不受支持。")
        try:
            from cryptography.hazmat.primitives.asymmetric import ec

            decode = lambda s: base64.urlsafe_b64decode(s + "=" * ((-len(s)) % 4))
            key = decode(subscription.keys.p256dh)
            auth = decode(subscription.keys.auth)
            if len(key) != 65 or len(auth) != 16:
                raise ValueError()
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key)
        except (ValueError, TypeError):
            raise ValueError("推送订阅密钥格式无效。") from None
        if any(len(x) > 128 or not self.manager.allowed(x) for x in subscription.mutedThreads):
            raise ValueError("静音会话范围无效。")
        with self.auth.db() as db:
            db.execute(
                "INSERT INTO push_subscriptions VALUES (?,?) ON CONFLICT(device) DO UPDATE SET data=excluded.data",
                (
                    identity.device_id,
                    self.cipher.seal("subscription:" + identity.device_id, subscription.model_dump_json()),
                ),
            )
        self.auth.audit(identity.device_id, "push.subscribe", "success")
        return self.status(identity)

    def revoke(self, device: str):
        with self.auth.db() as db:
            db.execute("DELETE FROM push_subscriptions WHERE device=?", (device,))

    def send(self, subscription: Subscription, kind: str, thread_id: str | None):
        return send_web_push(self.vapid, self.contact, subscription, {"kind": kind, "threadId": thread_id})

    async def notify(self, kind, ident):
        if not self.vapid or not self.cipher:
            return
        epoch = self.manager.epoch
        with self.auth.db() as db:
            rows = db.execute("SELECT device,data FROM push_subscriptions LIMIT 128").fetchall()
        for device, raw in rows:
            if epoch != self.manager.epoch:
                return
            if not self.auth.device_active(device) and not (
                self.linked_device_active and self.linked_device_active(device)
            ):
                continue
            try:
                s = Subscription.model_validate_json(self.cipher.open("subscription:" + device, raw))
            except ValueError:
                continue
            if s.paused or ident in s.mutedThreads:
                continue
            if await asyncio.to_thread(self.send, s, kind, ident) == "expired":
                with self.auth.db() as db:
                    db.execute("DELETE FROM push_subscriptions WHERE device=? AND data=?", (device, raw))

    async def run(self):
        if not self.vapid:
            return
        q = asyncio.Queue(maxsize=1)
        self.manager.watchers.add(q)
        previous = None
        try:
            while True:
                current = self.manager.state()
                if (
                    previous
                    and previous["epoch"] == current["epoch"]
                    and previous["connected"]
                    and current["connected"]
                ):
                    old = {t["id"]: t for t in previous["threads"]}
                    for t in current["threads"]:
                        before = old.get(t["id"])
                        if t["needsAttention"] and (not before or not before["needsAttention"]):
                            await self.notify("attention", t["id"])
                        elif before and before["status"] == "active" and t["status"] == "idle":
                            await self.notify("complete", t["id"])
                        elif t["status"] == "systemError" and (
                            not before or before["status"] != "systemError"
                        ):
                            await self.notify("failure", t["id"])
                if previous and previous["connected"] and not current["connected"]:
                    await self.notify("connection", None)
                previous = current
                await q.get()
        finally:
            self.manager.watchers.discard(q)
