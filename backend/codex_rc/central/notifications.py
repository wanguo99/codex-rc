"""Opt-in, owner/device/target/account-scoped notification delivery."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from time import time
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from ..domain import Conflict
from ..notifications import PushKeys, Subscription, send_web_push, valid_endpoint
from ..rpc import RpcError
from ..schemas import AcceptedResponse
from .schemas import StrictBody
from .repository import CentralIdentity


class MutedThread(StrictBody):
    targetId: str = Field(min_length=1, max_length=128)
    threadId: str = Field(min_length=1, max_length=128)


class CentralSubscription(StrictBody):
    endpoint: str = Field(min_length=1, max_length=2048)
    keys: PushKeys
    paused: bool = False
    mutedThreads: list[MutedThread] = Field(default_factory=list, max_length=200)


class CentralPushView(BaseModel):
    available: bool
    publicKey: str | None
    subscribed: bool
    paused: bool
    mutedThreads: list[MutedThread]


@dataclass(frozen=True)
class Notice:
    owner: CentralIdentity
    target: str
    epoch: str
    scope: str
    kind: str
    thread: str | None
    operation: str | None = None


class CentralPush:
    def __init__(self, connections, key, contact=None):
        self.connections = connections
        self.registry = connections.registry
        self.repo = self.registry.repo
        self.contact = contact
        self.key = key
        self.subscription_cipher = AESGCM(hmac.digest(key, b"central-push-subscription-v1", "sha256"))
        self.vapid = None
        self.public_key = None
        self.queue: asyncio.Queue[Notice] = asyncio.Queue(maxsize=128)
        if not contact:
            return
        u = urlsplit(contact)
        if not (
            (u.scheme == "mailto" and "@" in u.path and not u.query and not u.fragment)
            or (
                u.scheme == "https"
                and u.hostname
                and not u.username
                and not u.password
                and not u.query
                and not u.fragment
            )
        ):
            raise ValueError("Invalid central push contact.")
        from py_vapid import Vapid

        cipher = AESGCM(hmac.digest(key, b"central-push-vapid-v1", "sha256"))
        aad = b"central-push-vapid-v1"
        with self.repo.db(write=True) as db:
            row = db.execute("SELECT nonce,ciphertext FROM central_push_key WHERE id=1").fetchone()
            if row:
                self.vapid = Vapid.from_pem(cipher.decrypt(row["nonce"], row["ciphertext"], aad))
            else:
                self.vapid = Vapid()
                self.vapid.generate_keys()
                pem = self.vapid.private_key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
                nonce = secrets.token_bytes(12)
                db.execute(
                    "INSERT INTO central_push_key VALUES (1,?,?)", (nonce, cipher.encrypt(nonce, pem, aad))
                )
        public = self.vapid.public_key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        self.public_key = base64.urlsafe_b64encode(public).decode().rstrip("=")

    def subscription_aad(self, user_id, device_id):
        return json.dumps(
            ["central-push-subscription-v1", user_id, device_id], separators=(",", ":")
        ).encode()

    def seal_subscription(self, owner, value):
        nonce = secrets.token_bytes(12)
        ciphertext = self.subscription_cipher.encrypt(
            nonce, value.model_dump_json().encode(), self.subscription_aad(owner.user_id, owner.device_id)
        )
        return base64.urlsafe_b64encode(nonce + ciphertext).decode()

    def open_subscription(self, user_id, device_id, raw):
        sealed = base64.urlsafe_b64decode(raw)
        clear = self.subscription_cipher.decrypt(
            sealed[:12], sealed[12:], self.subscription_aad(user_id, device_id)
        )
        return Subscription.model_validate_json(clear)

    def account_digest(self, owner, target, account):
        return hmac.new(
            self.key,
            json.dumps(
                ["central-push-account-v1", owner.workspace_id, owner.user_id, target, account],
                separators=(",", ":"),
            ).encode(),
            hashlib.sha256,
        ).hexdigest()

    async def scope(self, entry):
        epoch = entry.manager.epoch
        try:
            async with asyncio.timeout(3):
                account = await entry.usage.account_scope()
            if (
                not account
                or not entry.online
                or entry.manager.epoch != epoch
                or self.connections.active.get(entry.target) is not entry
            ):
                return None
            self.connections.permitted(entry)
            return epoch, self.account_digest(entry.owner, entry.target, account)
        except (Conflict, RpcError, TimeoutError, ConnectionError, PermissionError, KeyError):
            return None

    async def scopes(self, owner):
        if not self.vapid:
            return {}
        entries = []
        for entry in tuple(self.connections.active.values()):
            if entry.owner.user_id != owner.user_id or entry.owner.workspace_id != owner.workspace_id:
                continue
            try:
                if self.connections.reader(owner, entry.target) is entry:
                    entries.append(entry)
            except (Conflict, KeyError, PermissionError):
                continue
        values = await asyncio.gather(*(self.scope(entry) for entry in entries))
        return {
            entry.target: (entry, value[0], value[1])
            for entry, value in zip(entries, values)
            if value
            and entry.manager.epoch == value[0]
            and self.connections.active.get(entry.target) is entry
        }

    async def status(self, owner):
        scoped = await self.scopes(owner)
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            row = db.execute(
                "SELECT data FROM central_push_subscriptions WHERE device_id=? AND user_id=?",
                (owner.device_id, owner.user_id),
            ).fetchone()
            muted = []
            if row:
                for mute in db.execute(
                    "SELECT * FROM central_push_mutes WHERE device_id=? AND user_id=?",
                    (owner.device_id, owner.user_id),
                ):
                    target = mute["target_id"]
                    if target in scoped and scoped[target][2] == mute["account_scope"]:
                        try:
                            self.registry.owned(db, owner, target)
                        except KeyError:
                            continue
                        muted.append({"targetId": target, "threadId": mute["thread_id"]})
        try:
            saved = self.open_subscription(owner.user_id, owner.device_id, row["data"]) if row else None
        except (InvalidTag, ValueError):
            raise Conflict("通知订阅数据无法核验，请取消后重新订阅。") from None
        return {
            "available": bool(self.vapid),
            "publicKey": self.public_key,
            "subscribed": bool(saved),
            "paused": saved.paused if saved else False,
            "mutedThreads": muted,
        }

    async def subscribe(self, owner, body):
        if not self.vapid:
            raise Conflict("中心通知未配置。")
        if not valid_endpoint(body.endpoint):
            raise HTTPException(422, "此浏览器推送服务暂不受支持。")
        try:

            def decode(s):
                return base64.urlsafe_b64decode(s + "=" * ((-len(s)) % 4))

            public, secret = decode(body.keys.p256dh), decode(body.keys.auth)
            if len(public) != 65 or len(secret) != 16:
                raise ValueError()
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
        except (ValueError, TypeError):
            raise HTTPException(422, "推送订阅密钥无效。") from None
        scoped = await self.scopes(owner)
        requested: dict[str, set[str]] = {}
        for mute in body.mutedThreads:
            if mute.targetId not in scoped:
                raise Conflict("静音会话的环境或账户未核验。")
            requested.setdefault(mute.targetId, set()).add(mute.threadId)
        for target, ids in requested.items():
            entry, epoch, scope = scoped[target]
            valid = set(entry.manager.verified)
            missing = sorted(ids - valid)
            for start in range(0, len(missing), 100):
                part = missing[start : start + 100]
                for archived in (False, True):
                    params = entry.manager.saved_params()
                    params.update(includedThreadIds=part, archived=archived, limit=100, useStateDbOnly=True)
                    page = await entry.rpc.call("thread/list", params)
                    valid.update(
                        t["id"]
                        for t in page.get("data", [])
                        if t.get("id") in part and entry.manager.eligible(t) and not t.get("ephemeral")
                    )
            if (
                ids - valid
                or self.connections.reader(owner, target) is not entry
                or entry.manager.epoch != epoch
            ):
                raise Conflict("静音会话已变化或超出授权。")
        saved = Subscription(endpoint=body.endpoint, keys=body.keys, paused=body.paused)
        with self.repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            endpoint_digest = hmac.new(
                self.key, ("central-push-endpoint-v1:" + body.endpoint).encode(), hashlib.sha256
            ).hexdigest()
            if db.execute(
                "SELECT 1 FROM central_push_subscriptions WHERE endpoint_digest=? AND device_id!=?",
                (endpoint_digest, owner.device_id),
            ).fetchone():
                raise Conflict("此浏览器订阅已绑定其他设备，请先取消原订阅。")
            db.execute(
                """INSERT INTO central_push_subscriptions VALUES (?,?,?,?)
                        ON CONFLICT(device_id) DO UPDATE SET endpoint_digest=excluded.endpoint_digest,data=excluded.data""",
                (owner.device_id, owner.user_id, endpoint_digest, self.seal_subscription(owner, saved)),
            )
            for target, (entry, epoch, scope) in scoped.items():
                self.registry.owned(db, owner, target)
                if self.connections.active.get(target) is not entry or entry.manager.epoch != epoch:
                    raise Conflict("环境连接已变化。")
                # Preserve other account/offline target scopes; update only current visible scopes.
                db.execute(
                    "DELETE FROM central_push_mutes WHERE device_id=? AND target_id=? AND account_scope=?",
                    (owner.device_id, target, scope),
                )
                db.executemany(
                    "INSERT INTO central_push_mutes VALUES (?,?,?,?,?,?)",
                    [
                        (owner.device_id, owner.workspace_id, owner.user_id, target, ident, scope)
                        for ident in requested.get(target, ())
                    ],
                )
        self.repo.audit(owner, "push.subscribe", "success")
        return await self.status(owner)

    def unsubscribe(self, owner):
        with self.repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            db.execute(
                "DELETE FROM central_push_subscriptions WHERE device_id=? AND user_id=?",
                (owner.device_id, owner.user_id),
            )
        self.repo.audit(owner, "push.unsubscribe", "success")

    def enqueue(self, notice):
        if not self.queue.full():
            self.queue.put_nowait(notice)

    def recipients(self, notice):
        owner = notice.owner
        with self.repo.db() as db:
            try:
                self.registry.owned(db, owner, notice.target)
            except KeyError:
                return []
            return db.execute(
                """SELECT p.device_id,p.data FROM central_push_subscriptions p
                JOIN devices d ON d.id=p.device_id AND d.user_id=p.user_id
                JOIN users u ON u.id=p.user_id
                WHERE p.user_id=? AND d.revoked_at IS NULL AND u.enabled=1 AND u.must_change_password=0
                AND EXISTS (SELECT 1 FROM web_sessions s WHERE s.device_id=p.device_id AND s.user_id=p.user_id AND s.expires_at>?)
                AND NOT EXISTS (SELECT 1 FROM central_push_mutes m WHERE m.device_id=p.device_id
                    AND m.target_id=? AND m.account_scope=? AND m.thread_id=?)
                LIMIT 128""",
                (owner.user_id, time(), notice.target, notice.scope, notice.thread),
            ).fetchall()

    def still_current(self, notice):
        entry = self.connections.active.get(notice.target)
        if notice.kind == "connection":
            if not notice.operation or (
                entry
                and (
                    entry.online or entry.operation != notice.operation or entry.manager.epoch != notice.epoch
                )
            ):
                return False
            with self.repo.db() as db:
                latest = db.execute(
                    """SELECT operation_id FROM connection_attempts WHERE target_id=?
                                    ORDER BY created_at DESC,rowid DESC LIMIT 1""",
                    (notice.target,),
                ).fetchone()
                return bool(latest and latest["operation_id"] == notice.operation)
        return bool(
            entry
            and entry.online
            and entry.manager.synchronized
            and not entry.rpc.closed.is_set()
            and entry.manager.epoch == notice.epoch
            and entry.owner.user_id == notice.owner.user_id
            and entry.owner.workspace_id == notice.owner.workspace_id
        )

    async def deliver(self, notice):
        if not self.vapid:
            return
        for row in self.recipients(notice):
            if not self.still_current(notice):
                return
            # Recheck just before external delivery after any previous network await.
            if not any(
                r["device_id"] == row["device_id"] and r["data"] == row["data"]
                for r in self.recipients(notice)
            ):
                continue
            subscription = self.open_subscription(notice.owner.user_id, row["device_id"], row["data"])
            if subscription.paused:
                continue
            payload = {"kind": notice.kind, "targetId": notice.target, "threadId": notice.thread}
            if (
                await asyncio.to_thread(send_web_push, self.vapid, self.contact, subscription, payload)
                == "expired"
            ):
                with self.repo.db(write=True) as db:
                    db.execute(
                        "DELETE FROM central_push_subscriptions WHERE device_id=? AND data=?",
                        (row["device_id"], row["data"]),
                    )

    async def worker(self):
        while True:
            notice = await self.queue.get()
            try:
                await self.deliver(notice)
            except (Conflict, PermissionError, KeyError, ValueError, OSError, InvalidTag):
                pass
            finally:
                self.queue.task_done()

    async def run(self):
        if not self.vapid:
            return
        workers = [asyncio.create_task(self.worker()) for _ in range(2)]
        previous = {}
        try:
            while True:
                entries = [
                    entry
                    for entry in tuple(self.connections.active.values())
                    if entry.online and entry.manager.synchronized
                ]
                scopes = await asyncio.gather(*(self.scope(entry) for entry in entries))
                current = {}
                for entry, value in zip(entries, scopes):
                    if (
                        not value
                        or entry.manager.epoch != value[0]
                        or self.connections.active.get(entry.target) is not entry
                    ):
                        continue
                    epoch, scope = value
                    snap = {
                        t["id"]: (t["status"], t["needsAttention"]) for t in entry.manager.state()["threads"]
                    }
                    current[entry.target] = (entry.owner, epoch, scope, snap, entry.operation)
                    before = previous.get(entry.target)
                    if not before or before[1:3] != (epoch, scope):
                        continue
                    for ident, (status, attention) in snap.items():
                        old = before[3].get(ident)
                        kind = (
                            "attention"
                            if attention and (not old or not old[1])
                            else "complete"
                            if old and old[0] == "active" and status == "idle"
                            else "failure"
                            if status == "systemError" and (not old or old[0] != "systemError")
                            else None
                        )
                        if kind:
                            self.enqueue(Notice(entry.owner, entry.target, epoch, scope, kind, ident))
                for target in previous.keys() - current.keys():
                    owner, epoch, scope, _, operation = previous[target]
                    if not self.connections.active.get(target) or not self.connections.active[target].online:
                        self.enqueue(Notice(owner, target, epoch, scope, "connection", None, operation))
                previous = current
                await asyncio.sleep(2)
        finally:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)


def install_push_routes(app, push, require):
    @app.get("/api/v2/push", response_model=CentralPushView)
    async def status(request: Request):
        return await push.status(require(request))

    @app.post("/api/v2/push", response_model=CentralPushView)
    async def subscribe(body: CentralSubscription, request: Request):
        try:
            async with asyncio.timeout(20):
                return await push.subscribe(require(request), body)
        except (TimeoutError, ConnectionError, RpcError):
            raise HTTPException(503, "通知设置暂不可用。") from None

    @app.delete("/api/v2/push", response_model=AcceptedResponse)
    async def unsubscribe(request: Request):
        push.unsubscribe(require(request))
        return {"accepted": True}
