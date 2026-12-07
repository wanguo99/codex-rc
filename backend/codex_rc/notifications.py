"""Opt-in Web Push with minimal payloads; no notification leaves an unconfigured host."""

from __future__ import annotations

import json
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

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
