"""Isolated delivery. No remote notification service is contacted."""

import json
import unittest
from unittest.mock import patch

import http_ece
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
import test_central as fixture
from codex_rc.central.notifications import encode, PushSubscription, web_request


class Notifications(unittest.TestCase):
    setUp = fixture.CentralWebTests.setUp
    client = fixture.CentralWebTests.client
    login = fixture.CentralWebTests.login

    def test_popup_scope(self):
        from codex_rc.central.appearance import PersonalSettings

        settings = PersonalSettings(
            theme="dark",
            chatWidth=90,
            statusFields=[],
            renderAllMessages=False,
            autoInteractionPopup=True,
            terminalPasteEnter=True,
            confirmSystemPaste=True,
            notifications=["approval", "complete"],
            popupExceptions=[{"target": "west", "threadId": "shared"}],
        )
        allowed = settings.allows_notification
        self.assertTrue(allowed("west", "shared", "approval"))
        settings.pushFollowsPopup = True
        for mode in [True, False]:
            settings.autoInteractionPopup = mode
            self.assertEqual(allowed("west", "shared", "approval"), not mode)
            self.assertEqual(allowed("west", "shared", "complete"), not mode)
            self.assertEqual(allowed("east", "shared", "approval"), mode)
            self.assertEqual(allowed("west", "other", "approval"), mode)
            self.assertFalse(allowed("west", "shared", "failure"))

    def test_delivery(self):
        a, b = self.client(), self.client()
        path = "/api/v2/notifications"
        self.assertEqual(a.get(path).status_code, 401)
        self.login(a, "fixture-alice")
        self.login(b, "fixture-bob")
        service = self.app.state.notifications
        private = ec.generate_private_key(ec.SECP256R1())
        auth = b"a" * 16
        key = private.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        sub = dict(
            endpoint="https://web.push.apple.com/fixture", keys=dict(auth=encode(auth), p256dh=encode(key))
        )
        for bad in [
            "https://localhost/x",
            "https://web.push.apple.com@invalid.test/x",
            "http://fcm.googleapis.com/a",
        ]:
            self.assertEqual(
                a.put(
                    path, json=dict(subscription=dict(sub, endpoint=bad)), headers=fixture.HEADERS
                ).status_code,
                422,
            )
        self.assertEqual(a.put(path, json=dict(subscription=sub), headers=fixture.HEADERS).status_code, 200)
        self.assertEqual(b.get(path).json()["enabled"], False)
        self.assertEqual(
            a.put(path, json=dict(barkKey="fixture-secret-key"), headers=fixture.HEADERS).json()["bark"], True
        )
        self.assertNotIn("fixture-secret", a.get(path).text)
        with self.repo.db() as db:
            stored = db.execute("SELECT data FROM central_push_subscriptions").fetchone()[0]
            self.assertNotIn("fixture-secret", stored)
            self.assertNotIn("apple.com", stored)
        headers, body = web_request(
            service.key(), PushSubscription.model_validate(sub), dict(ticket="fixture")
        )
        self.assertTrue(headers["Authorization"].startswith("vapid t="))
        self.assertEqual(
            json.loads(http_ece.decrypt(body, private_key=private, auth_secret=auth)), {"ticket": "fixture"}
        )
        self.assertEqual(b.put(path, json=dict(subscription=sub), headers=fixture.HEADERS).status_code, 409)
        with patch("codex_rc.central.notifications.post", return_value=201) as sent:
            self.assertEqual(
                a.post(path + "/test", headers=fixture.HEADERS, json={}).json()["channel"], "web"
            )
            sent.assert_called_once()
        calls = []

        def send(url, headers, body):
            calls.append(url)
            return 410 if "apple.com" in url else 200

        with patch("codex_rc.central.notifications.post", send):
            self.assertEqual(
                a.post(path + "/test", headers=fixture.HEADERS, json={}).json()["channel"], "bark"
            )
        self.assertEqual(calls, [sub["endpoint"], "https://api.day.app/push"])
        self.assertFalse(a.get(path).json()["enabled"])
        self.assertTrue(a.get(path).json()["bark"])
        a.post("/api/v2/auth/logout", headers=fixture.HEADERS, json={})
        with self.repo.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM central_push_subscriptions").fetchone())
        self.assertEqual(b.put(path, json=dict(subscription=sub), headers=fixture.HEADERS).status_code, 200)
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE web_sessions SET expires_at=0 WHERE device_id IN (SELECT device_id FROM central_push_subscriptions)"
            )
        c = self.client()
        self.login(c, "fixture-alice")
        self.assertEqual(c.put(path, json=dict(subscription=sub), headers=fixture.HEADERS).status_code, 200)
