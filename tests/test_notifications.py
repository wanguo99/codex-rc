"""Isolated delivery. No remote notification service is contacted."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import http_ece
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
import test_central as fixture
from codex_rc.central.appearance import PersonalSettings
from codex_rc.central.notifications import encode, public, PushSubscription, web_request


class Notifications(unittest.TestCase):
    setUp = fixture.CentralWebTests.setUp
    client = fixture.CentralWebTests.client
    login = fixture.CentralWebTests.login

    def test_popup_scope(self):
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

    def test_session_mute_overrides_all_push_types_and_popup_modes(self):
        scope = dict(target="west", threadId="shared")
        for automatic in (True, False):
            for follow in (True, False):
                with self.subTest(automatic=automatic, follow=follow):
                    settings = PersonalSettings(
                        theme="dark",
                        chatWidth=90,
                        statusFields=[],
                        renderAllMessages=False,
                        autoInteractionPopup=automatic,
                        terminalPasteEnter=True,
                        confirmSystemPaste=True,
                        popupExceptions=[] if automatic else [scope],
                        mutedSessions=[scope],
                        pushFollowsPopup=follow,
                    )
                    allowed = settings.allows_notification
                    kinds = ["approval", "question", "complete", "failure"]
                    for kind in kinds:
                        self.assertFalse(allowed("west", "shared", kind))
                        self.assertEqual(allowed("west", "other", kind), automatic or not follow)
                        self.assertEqual(allowed("east", "shared", kind), automatic or not follow)
                    settings.mutedSessions.clear()
                    for kind in kinds:
                        self.assertTrue(allowed("west", "shared", kind))

    def entry(self, client, target):
        return SimpleNamespace(
            owner=self.app.state.auth.identity(client.cookies[fixture.COOKIE]),
            target=target,
            manager=SimpleNamespace(epoch="first", require=Mock()),
            usage=SimpleNamespace(account_identity=AsyncMock()),
        )

    def set_muted(self, client, muted, revision, **options):
        settings = dict(
            theme="dark",
            chatWidth=90,
            statusFields=[],
            renderAllMessages=False,
            autoInteractionPopup=True,
            terminalPasteEnter=True,
            confirmSystemPaste=True,
            mutedSessions=[dict(target=self.target_a, threadId="shared")] if muted else [],
            **options,
        )
        result = client.put(
            "/api/v2/appearance", json=dict(revision=revision, settings=settings), headers=fixture.HEADERS
        )
        self.assertEqual(result.status_code, 200, result.text)

    def subscribe(self, client, name):
        endpoint = f"https://web.push.apple.com/fixture-{name}"
        keys = dict(auth=encode(b"a" * 16), p256dh=public(ec.generate_private_key(ec.SECP256R1())))
        for body in [dict(subscription=dict(endpoint=endpoint, keys=keys)), dict(barkKey=f"fixture-{name}")]:
            response = client.put("/api/v2/notifications", json=body, headers=fixture.HEADERS)
            self.assertEqual(response.status_code, 200, response.text)
        return endpoint

    def test_muting_during_web_push_blocks_bark_and_existing_notice_links(self):
        client = self.client()
        self.login(client, "fixture-alice")
        service = self.app.state.notifications
        path = "/api/v2/notifications"
        endpoint = self.subscribe(client, "phone")
        entry = self.entry(client, self.target_a)

        def deliver(event):
            service.enqueue(entry, "shared", "complete", event)
            asyncio.run(service.deliver(*service.queue.get_nowait()))

        def mute_then_fail(url, headers, body):
            self.set_muted(client, True, 0)
            return 503

        with (
            patch.object(service, "live", return_value=entry),
            patch("codex_rc.central.notifications.web_request", return_value=({}, b"fixture")),
            patch("codex_rc.central.notifications.post", return_value=201) as sent,
        ):
            deliver("before")
            sent.assert_called_once_with(endpoint, {}, b"fixture")
            link = path + "/open/" + next(iter(service.links))
            self.assertEqual(client.get(link).status_code, 200)
            sent.reset_mock()
            sent.side_effect = mute_then_fail
            deliver("during")
            sent.assert_called_once_with(endpoint, {}, b"fixture")
            self.assertEqual(client.get(link).status_code, 404)
            sent.reset_mock()
            deliver("after")
            sent.assert_not_called()

    def test_delayed_display_rechecks_request_and_settings_without_disabling_clicks(self):
        client = self.client()
        self.login(client, "fixture-alice")
        self.subscribe(client, "phone")
        service = self.app.state.notifications
        entry = self.entry(client, self.target_a)
        state = SimpleNamespace(pending={}, async_pending={})
        entry.manager.require.return_value = state
        display = {"X-RC-Notification-Check": "display"}

        def ticket(kind, ident):
            service.enqueue(entry, "shared", kind, ident)
            asyncio.run(service.deliver(*service.queue.get_nowait()))
            return "/api/v2/notifications/open/" + prepare.call_args.args[2]["ticket"]

        with (
            patch.object(service, "live", return_value=entry),
            patch("codex_rc.central.notifications.web_request", return_value=({}, b"fixture")) as prepare,
            patch("codex_rc.central.notifications.post", return_value=201),
        ):
            for kind, pending in [("approval", state.pending), ("question", state.async_pending)]:
                pending["original"] = SimpleNamespace(submitted=False)
                link = ticket(kind, "original")
                self.assertEqual(client.get(link, headers=display).status_code, 200)
                pending["original"].submitted = True
                self.assertEqual(client.get(link, headers=display).status_code, 404)
                pending.clear()
                pending["replacement"] = SimpleNamespace(submitted=False)
                self.assertEqual(client.get(link, headers=display).status_code, 404)
                self.assertEqual(client.get(link).json(), {"target": self.target_a, "thread": "shared"})

            link = ticket("complete", "turn")
            service.visibility("tab", entry.owner, True)
            self.assertEqual(client.get(link, headers=display).status_code, 404)
            self.assertEqual(client.get(link).status_code, 200)
            service.visibility("tab", entry.owner, False)
            self.assertEqual(client.get(link, headers=display).status_code, 200)
            self.set_muted(client, False, 0, notifications=["failure"])
            self.assertEqual(client.get(link, headers=display).status_code, 404)
            self.assertEqual(client.get(link).status_code, 200)
            self.set_muted(client, True, 1)
            self.assertEqual(client.get(link, headers=display).status_code, 404)
            self.assertEqual(client.get(link).status_code, 404)

    def test_local_web_push_failure_falls_back_and_keeps_other_devices(self):
        phone, tablet = self.client(), self.client()
        for name, client in [("phone", phone), ("tablet", tablet)]:
            self.login(client, "fixture-alice")
            self.subscribe(client, name)
        service = self.app.state.notifications
        entry = self.entry(phone, self.target_a)

        def deliver(ident):
            service.enqueue(entry, "shared", "complete", ident)
            asyncio.run(service.deliver(*service.queue.get_nowait()))

        with (
            patch.object(service, "live", return_value=entry),
            patch("codex_rc.central.notifications.web_request") as prepare,
            patch("codex_rc.central.notifications.post", return_value=200) as sent,
        ):
            prepare.side_effect = [ValueError("local preparation failed"), ({}, b"fixture")]
            deliver("local-error")
            first, second = [call.args[1].endpoint for call in prepare.call_args_list]
            self.assertNotEqual(first, second)
            bark, web = sent.call_args_list
            self.assertEqual(bark.args[0], "https://api.day.app/push")
            self.assertEqual(json.loads(bark.args[2])["device_key"], first.rsplit("/", 1)[1])
            self.assertEqual(web.args, (second, {}, b"fixture"))
            sent.reset_mock()
            prepare.side_effect = PermissionError()
            with self.assertRaises(PermissionError):
                deliver("denied")
            sent.assert_not_called()
            prepare.side_effect = None
            prepare.return_value = ({}, b"fixture")
            sent.side_effect = ConnectionError("unknown provider result")
            with self.assertRaises(ConnectionError):
                deliver("uncertain")
            sent.assert_called_once()

    def test_unmute_does_not_replay_queued_events_or_revive_old_tickets(self):
        alice, bob = self.client(), self.client()
        service = self.app.state.notifications
        path = "/api/v2/notifications"
        for client, name in [(alice, "fixture-alice"), (bob, "fixture-bob")]:
            self.login(client, name)
            result = client.put(path, json={"barkKey": name}, headers=fixture.HEADERS)
            self.assertEqual(result.status_code, 200, result.text)
        other = self.repo.add_placeholder(self.alice["id"], "Other target", "ssh")
        targets = {
            self.target_a: self.entry(alice, self.target_a),
            other: self.entry(alice, other),
            self.target_b: self.entry(bob, self.target_b),
        }

        def flush():
            while not service.queue.empty():
                asyncio.run(service.deliver(*service.queue.get_nowait()))

        def link(call):
            return path + "/open/" + json.loads(call.args[2])["url"].split("#notice=")[1]

        with (
            patch.object(service, "live", side_effect=lambda target, *_: targets[target]),
            patch("codex_rc.central.notifications.post", return_value=200) as sent,
        ):
            entry = targets[self.target_a]
            for recipient in targets.values():
                service.enqueue(recipient, "shared", "complete", "delivered")
            flush()
            old, other_link, bob_link = map(link, sent.call_args_list)
            self.assertEqual(alice.get(old).status_code, 200)
            sent.reset_mock()
            service.enqueue(entry, "shared", "complete", "queued-before-mute")
            self.set_muted(alice, True, 0)
            for recipient in targets.values():
                service.enqueue(recipient, "shared", "complete", "queued-during-mute")
            self.set_muted(alice, False, 1)
            flush()
            self.assertEqual(sent.call_count, 2)
            for call, client, target in zip(sent.call_args_list, [alice, bob], [other, self.target_b]):
                self.assertEqual(client.get(link(call)).json(), {"target": target, "thread": "shared"})
            self.assertEqual(alice.get(old).status_code, 404)
            self.assertEqual(alice.get(other_link).status_code, 200)
            self.assertEqual(bob.get(bob_link).status_code, 200)
            sent.reset_mock()
            service.enqueue(entry, "shared", "complete", "queued-during-mute")
            flush()
            sent.assert_not_called()
            service.enqueue(entry, "shared", "complete", "new")
            flush()
            sent.assert_called_once()
            self.assertEqual(
                alice.get(link(sent.call_args)).json(), {"target": self.target_a, "thread": "shared"}
            )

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
