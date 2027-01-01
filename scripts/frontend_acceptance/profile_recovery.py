"""W06-176: profile password change with remembered, forgotten and stopped targets.

Run with PYTHONPATH=backend:tests .venv/bin/python -B scripts/frontend_acceptance/profile_recovery.py.
Uses the self-enrollment suite's private database, in-process ASGI transport and FakeWire.
"""

import secrets
import unittest

import httpx
from browser_client import AsyncBrowserClient, COOKIE
from codex_rc.passwords import hash_password
from codex_rc.server.vault import initialize_vault_key
from test_self_enrollment import EnrollmentTests


class ProfileRecovery(EnrollmentTests):
    async def test_profile_recovery(self):
        initialize_vault_key(self.runtime.registry, self.root)
        password, replacement = (secrets.token_urlsafe(24) for _ in range(2))
        self.repo.change_password(self.ida, "hash", hash_password(password))
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
        ) as web:
            login = await web.post(
                "/api/v2/auth/login", json={"username": self.ida.username, "password": password}
            )
            self.assertEqual(login.status_code, 200)
            old = web.cookies.get(COOKIE)
            before = (await web.get("/api/v2/auth/session")).json()
            self.assertFalse(before["mustChangePassword"])
            targets = {}
            for user in ("verified", "forgotten", "manual"):
                body = self.body(user=user)
                body["credential"]["remember"] = True
                enrolled = await web.post("/api/v2/enroll-ssh", json=body)
                self.assertEqual(enrolled.status_code, 201)
                target = targets[user] = enrolled.json()["targetId"]
                root = f"/api/v2/targets/{target}"
                if user == "manual":
                    epoch = (await web.get(root + "/status")).json()["connectionEpoch"]
                    stopped = await web.post(root + "/disconnect", json={"connectionEpoch": epoch})
                    self.assertTrue(stopped.json()["manuallyDisconnected"])
                else:
                    await self.runtime.stop(target)
                if user == "forgotten":
                    saved = (await web.get(root + "/credentials")).json()["savedPassword"]
                    removed = await web.delete(
                        root + "/saved-password", params={"revision": saved["revision"]}
                    )
                    self.assertEqual(removed.status_code, 200)
            self.wires.clear()
            self.credentials.clear()
            change = {"currentPassword": secrets.token_urlsafe(24), "newPassword": replacement}
            rejected = await web.post("/api/v2/auth/password", json=change)
            self.assertEqual(rejected.status_code, 403)
            self.assertEqual((await web.get("/api/v2/auth/session")).json()["deviceId"], before["deviceId"])
            self.assertFalse(self.runtime.active)
            self.assertFalse(self.wires)
            change["currentPassword"] = password
            changed = await web.post("/api/v2/auth/password", json=change)
            self.assertEqual(changed.status_code, 200)
            after = (await web.get("/api/v2/auth/session")).json()
            self.assertTrue(after["authenticated"])
            self.assertEqual(after["user"]["id"], before["user"]["id"])
            self.assertNotEqual(after["deviceId"], before["deviceId"])
            self.assertIsNone(self.app.state.auth.identity(old))
            await self.wait_online(targets["verified"])
            self.assertEqual((await web.get("/api/v2/targets")).status_code, 200)
            self.assertEqual(set(self.runtime.active), {targets["verified"]})
            self.assertEqual([b.username for b, _ in self.wires], ["verified"])
            self.assertFalse(
                any(m.startswith("turn/") or m == "thread/resume" for _, w in self.wires for m, _ in w.calls)
            )


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(ProfileRecovery("test_profile_recovery"))
    raise SystemExit(not result.wasSuccessful())
