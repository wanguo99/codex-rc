"""M1 independent Web identities and storage; all targets are inert fixtures."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from time import time
from unittest.mock import patch
from contextlib import closing

from browser_client import PREFIX
from browser_client import BrowserClient as TestClient
from codex_rc.server.auth import hash_password, verify_password
from codex_rc.server.config import ServerConfig
from codex_rc.server.repository import StateRepository, APPLICATION_ID, MIGRATIONS, BASE_SCHEMA_VERSION
from codex_rc.server.web import create_app
from browser_client import COOKIE

ORIGIN = "https://localhost:6202"
HEADERS = {"Origin": ORIGIN}
PASSWORD = "synthetic-central-fixture-pass"
OTHER = "synthetic-different-fixture-pass"


class ModeAndStorageTests(unittest.TestCase):
    def test_offline_platform_succession_and_last_admin_protection(self):
        import io
        from contextlib import redirect_stdout
        from codex_rc.server.offboarding import emergency_admin, transfer_platform_admin
        from codex_rc.instance import instance_locks
        from codex_rc.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "central.sqlite3"
            repo = StateRepository(path)
            original = repo.bootstrap_admin("fixture-before", "hash")
            next_user = repo.create_user("fixture-after", "hash")
            target = repo.add_placeholder(original["id"], "previous owner's environment")
            for user in (original, next_user):
                repo.issue(user["id"], "hash", user["username"], time() + 600)
            with self.assertRaises(sqlite3.IntegrityError), repo.db(write=True) as db:
                db.execute("UPDATE users SET platform_role='user' WHERE id=?", (original["id"],))
            with patch.dict(os.environ, {"CODEX_RC_CENTRAL_DIR": tmp}), instance_locks(path):
                self.assertEqual(
                    main(
                        [
                            "transfer-platform-admin",
                            "--from-user",
                            "fixture-before",
                            "--to-user",
                            "fixture-after",
                        ]
                    ),
                    1,
                )
            transfer_platform_admin(repo, "fixture-before", "fixture-after")
            self.assertIsNone(repo.identity("fixture-before"))
            self.assertIsNone(repo.identity("fixture-after"))
            repo.issue(next_user["id"], "hash", "fresh", time() + 600)
            new = repo.identity("fresh")
            self.assertEqual(new.platform_role, "admin")
            self.assertEqual(repo.targets(new), [])
            with self.assertRaises(KeyError):
                repo.targets(new, target)
            with patch("sys.stdin.isatty", return_value=False), self.assertRaises(ValueError):
                emergency_admin(repo, "fixture-emergency")
            with (
                redirect_stdout(io.StringIO()),
                patch("sys.stdin.isatty", return_value=True),
                patch("sys.stdout.isatty", return_value=True),
            ):
                emergency_admin(repo, "fixture-emergency")
            self.assertTrue(repo.login_record("fixture-emergency")["must_change_password"])
            with repo.db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM audit WHERE action IN ('platform.promote','platform.demote','platform.recover')"
                    ).fetchone()[0],
                    3,
                )

    def test_v8_preserves_existing_operation_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "central.db"
            with patch("codex_rc.server.repository.SCHEMA_VERSION", 7):
                repo = StateRepository(database)
                user = repo.bootstrap_admin("fixture-admin", "fixture-hash")
                target = repo.add_placeholder(user["id"], "Fixture", "ssh")
                with repo.db(write=True) as db:
                    workspace = db.execute(
                        "SELECT id FROM workspaces WHERE owner_id=?", (user["id"],)
                    ).fetchone()[0]
                    row = (
                        target,
                        workspace,
                        user["id"],
                        "fixture-op",
                        "fixture-thread",
                        "message",
                        "fixture-digest",
                        "confirmed",
                        1.0,
                        2.0,
                        None,
                    )
                    db.execute("INSERT INTO central_operations VALUES (?,?,?,?,?,?,?,?,?,?,?)", row)
            upgraded = StateRepository(database)
            with upgraded.db(write=True) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], BASE_SCHEMA_VERSION)
                self.assertEqual(
                    tuple(db.execute("SELECT * FROM central_operations").fetchone()), (*row, None, None, None)
                )
                db.execute(
                    "UPDATE central_operations SET state='awaiting_confirmation' WHERE operation_id='fixture-op'"
                )
                self.assertEqual(
                    db.execute("SELECT state FROM central_operations").fetchone()[0], "awaiting_confirmation"
                )

    def test_account_migration_is_atomic_on_legacy_copies(self):
        for version in (11, 12):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "central.db"
                with patch("codex_rc.server.repository.SCHEMA_VERSION", version):
                    repo = StateRepository(path)
                user = repo.bootstrap_admin("fixture-admin", "fixture-hash")
                target = repo.add_placeholder(user["id"], "Fixture", "ssh")
                with repo.db(write=True) as db:
                    ws = db.execute("SELECT id FROM workspaces WHERE owner_id=?", (user["id"],)).fetchone()[0]
                    record = (
                        target,
                        ws,
                        user["id"],
                        "fixture-operation",
                        "fixture-thread",
                        "message",
                        "fixture-digest",
                        "unknown",
                        1.0,
                        2.0,
                        None,
                    )
                    db.execute("INSERT INTO central_operations VALUES(?,?,?,?,?,?,?,?,?,?,?)", record)
                with patch.dict(MIGRATIONS, {13: (*MIGRATIONS[13][:2], "invalid sql statement")}):
                    with self.assertRaises(sqlite3.Error):
                        StateRepository(path)
                with repo.db() as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], version)
                    self.assertEqual(tuple(db.execute("SELECT * FROM central_operations").fetchone()), record)
                for _ in range(2):
                    with StateRepository(path).db() as db:
                        self.assertEqual(
                            tuple(db.execute("SELECT * FROM central_operations").fetchone()),
                            (*record, None, None, None),
                        )
                        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_user_and_binding_changes_roll_back_on_failed_audit(self):
        from codex_rc.server.registry import TargetRegistry
        from codex_rc.server.ssh_connector import ApprovedSSHBinding
        import asyncssh

        with tempfile.TemporaryDirectory() as tmp:
            repo = StateRepository(Path(tmp) / "db")
            admin = repo.bootstrap_admin("fixture-admin", "hash")
            repo.issue(admin["id"], "hash", "fixture-token", time() + 600)
            actor = repo.identity("fixture-token")
            member = repo.create_user("fixture-member", "hash", actor)
            repo.issue(member["id"], "hash", "fixture-member-token", time() + 600)
            registry = TargetRegistry(repo)
            key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
            binding = registry.approve(
                member["id"], "fixture", ApprovedSSHBinding("192.0.2.1", 22, "fixture", "/fixture/sock", key)
            )
            with repo.db(write=True) as db:
                db.execute("""CREATE TRIGGER fixture_fail BEFORE INSERT ON audit
                              BEGIN SELECT RAISE(ABORT,'fixture'); END""")
            for action in (
                lambda: repo.create_user("fixture-new", "hash", actor),
                lambda: repo.set_enabled(member["id"], False, actor),
                lambda: registry.revoke(binding),
            ):
                with self.assertRaises(sqlite3.IntegrityError):
                    action()
            self.assertIsNone(repo.login_record("fixture-new"))
            self.assertIsNotNone(repo.identity("fixture-member-token"))
            with repo.db(write=True) as db:
                self.assertEqual(
                    db.execute("SELECT enabled FROM approved_bindings WHERE id=?", (binding,)).fetchone()[0],
                    1,
                )
                db.execute("DROP TRIGGER fixture_fail")
            for _ in range(2):
                registry.revoke(binding)
                repo.set_enabled(member["id"], False, actor)
            with repo.db() as db:
                self.assertEqual(
                    [
                        tuple(r)
                        for r in db.execute(
                            "SELECT action,user_id,device_id FROM audit WHERE object_id=? ORDER BY id",
                            (member["id"],),
                        )
                    ],
                    [
                        ("user.create", actor.user_id, actor.device_id),
                        ("user.disabled", actor.user_id, actor.device_id),
                    ],
                )
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM audit WHERE action='binding.revoke' AND object_id=?", (binding,)
                    ).fetchone()[0],
                    1,
                )

    def test_session_digest_key_rotation_revokes_devices_and_leaves_data_key_usable(self):
        from codex_rc.server.auth import WebAuth
        from codex_rc.server.session_keys import rotate
        from codex_rc.server.config import initialize_private_directory
        from codex_rc.server.backup import backup_state, stage_restore

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            domain_key = initialize_private_directory(root)
            database = root / "central.sqlite3"
            repo = StateRepository(database)
            user = repo.bootstrap_admin("fixture", "fixture-hash")
            old = WebAuth(repo, domain_key)
            for token in ("fixture-a", "fixture-b"):
                repo.issue(user["id"], "fixture-hash", old.digest(token), time() + 600)
            identity = old.identity("fixture-a")
            with repo.db(write=True) as db:
                db.execute(
                    "INSERT INTO central_push_subscriptions VALUES(?,?,?,?)",
                    (identity.device_id, user["id"], "fixture-digest", b"fixture-cipher"),
                )
                db.execute("""CREATE TRIGGER fixture_cancel_rotation BEFORE INSERT ON audit WHEN NEW.action='web_sessions.rotate'
                              BEGIN SELECT RAISE(ABORT,'fixture'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                rotate(database, 1)
            self.assertIsNotNone(old.identity("fixture-a"))
            with repo.db(write=True) as db:
                db.execute("DROP TRIGGER fixture_cancel_rotation")
            self.assertEqual(rotate(database, 1), {"version": 2, "revokedDevices": 2})
            self.assertEqual(rotate(database, 1), {"version": 2, "revokedDevices": 0})
            self.assertEqual((root / "session-key").read_bytes(), domain_key)
            new = WebAuth(repo, domain_key)
            self.assertNotEqual(old.digest("fixture-a"), new.digest("fixture-a"))
            self.assertIsNone(new.identity("fixture-a"))
            with repo.db() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM central_push_subscriptions").fetchone()[0], 0
                )
            with self.assertRaises(ValueError):
                WebAuth(repo, b"x" * 32)
            repo.issue(user["id"], "fixture-hash", new.digest("fixture-new"), time() + 600)
            self.assertIsNotNone(new.identity("fixture-new"))
            backup = backup_state(root)
            recovery = root / "restored"
            stage_restore(backup, recovery, root / "backup-key")
            restored = WebAuth(
                StateRepository(recovery / "central.sqlite3"), (recovery / "session-key").read_bytes()
            )
            self.assertEqual(restored.digest("fixture-token"), new.digest("fixture-token"))
            self.assertIsNone(restored.identity("fixture-new"))

    def test_password_hash(self):
        first, second = hash_password(PASSWORD), hash_password(PASSWORD)
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith("$argon2id$"))
        self.assertNotIn(PASSWORD, first)
        self.assertTrue(verify_password(PASSWORD, first))
        self.assertFalse(verify_password(OTHER, first))

    def test_migration_repeat_legacy_refusal_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root / "old.db"
            with closing(sqlite3.connect(old)) as legacy, legacy:
                legacy.execute("CREATE TABLE schema_migrations (version INTEGER)")
                legacy.execute("INSERT INTO schema_migrations VALUES (1)")
            old.chmod(0o600)
            before = old.read_bytes()
            with self.assertRaises(ValueError):
                StateRepository(old)
            self.assertEqual(old.read_bytes(), before)
            db = root / "central.db"
            repo = StateRepository(db)
            repo.bootstrap_admin("fixture-admin", hash_password(PASSWORD))
            self.assertTrue(StateRepository(db).has_admin())
            with self.assertRaises(ValueError):
                repo.bootstrap_admin("other-admin", hash_password(OTHER))
            upgrade = root / "upgrade.db"
            fd = os.open(upgrade, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            with closing(sqlite3.connect(upgrade)) as conn, conn:
                conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
                for statement in MIGRATIONS[1]:
                    conn.execute(statement)
                conn.execute("PRAGMA user_version=1")
            upgraded = StateRepository(upgrade)
            with upgraded.db() as conn:
                self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], BASE_SCHEMA_VERSION)
            broken = root / "broken.db"
            with patch.dict(MIGRATIONS, {2: ("CREATE TABLE broken(id TEXT)", "invalid sql statement")}):
                with self.assertRaises(sqlite3.Error):
                    StateRepository(broken)
            with closing(sqlite3.connect(broken)) as conn:
                self.assertEqual(conn.execute("PRAGMA application_id").fetchone()[0], 0)
                self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 0)
                self.assertEqual(
                    conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), []
                )


class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = ServerConfig(
            Path(self.tmp.name) / "central.db",
            b"x" * 32,
            frozenset({ORIGIN}),
            Path("/unused"),
            Path("/unused"),
            Path("frontend/dist"),
        )
        self.app = create_app(self.config)
        self.repo = self.app.state.repository
        encoded = hash_password(PASSWORD)
        self.admin = self.repo.bootstrap_admin("fixture-admin", encoded)
        self.alice = self.repo.create_user("fixture-alice", encoded)
        self.bob = self.repo.create_user("fixture-bob", encoded)
        self.target_a = self.repo.add_placeholder(self.alice["id"], "Fixture target A", "ssh")
        self.target_b = self.repo.add_placeholder(self.bob["id"], "Fixture target B", "ssh")

    def client(self):
        client = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(client.close)
        return client

    def login(self, client, username="fixture-admin", password=PASSWORD, remember=False):
        response = client.post(
            "/api/v2/auth/login",
            json=dict(username=username, password=password, remember=remember),
            headers=HEADERS,
        )
        self.assertEqual(response.status_code, 200)
        return response

    def test_personal_appearance_shared_across_devices(self):
        a, b, second = self.client(), self.client(), self.client()
        path = "/api/v2/appearance"
        self.assertEqual(a.get(path).status_code, 401)
        self.login(a, "fixture-alice")
        self.login(b, "fixture-bob")
        self.login(second, "fixture-alice")
        initial = {"revision": 0, "settings": None}
        self.assertEqual(a.get(path).json(), initial)
        settings = dict(
            syncReading=True,
            theme="system",
            chatWidth=80,
            statusFields=["quota", "git"],
            renderAllMessages=True,
            autoInteractionPopup=False,
            popupExceptions=[],
            mutedSessions=[],
            sessionMenuActions=["plan", "goal", "children", "copyResume"],
            sessionMenuOrder="pin rename mute copyId search details plan goal children copyResume unarchive delete".split(),
            planStageOrder="reverse",
            chatSwipeLeft="plan",
            chatButtons=["plan", "terminal", "planMode"],
            pushFollowsPopup=False,
            terminalPasteEnter=False,
            confirmSystemPaste=False,
            notifications=["approval", "question", "complete", "failure"],
        )
        legacy = {**settings, "chatMargin": 80, "statusFields": ["model", "quota", "git"]}
        del legacy["chatWidth"]
        del legacy["popupExceptions"]
        del legacy["mutedSessions"]
        del legacy["sessionMenuActions"]
        del legacy["sessionMenuOrder"]
        del legacy["planStageOrder"]
        del legacy["chatSwipeLeft"]
        del legacy["chatButtons"]
        del legacy["pushFollowsPopup"]
        with patch("codex_rc.server.appearance.read", return_value=dict(revision=3, settings=legacy)):
            self.assertEqual(
                a.get(path).json(),
                dict(
                    revision=3,
                    settings={
                        **settings,
                        "chatWidth": 90,
                        "statusFields": [
                            "model",
                            "effort",
                            "quota",
                            "git",
                            "permission",
                            "resetTime",
                            "resetCountdown",
                        ],
                    },
                ),
            )
        self.assertEqual(second.get(path).json()["revision"], 3)
        body = dict(revision=3, settings=settings)
        self.assertEqual(a.put(path, json=body).status_code, 403)
        saved = a.put(path, json=body, headers=HEADERS)
        self.assertEqual(saved.json(), dict(revision=4, settings=settings))
        self.assertEqual(second.get(path).json(), saved.json())
        self.assertEqual(b.get(path).json(), initial)
        self.assertEqual(second.put(path, json=body, headers=HEADERS).status_code, 409)
        for invalid in [
            dict(width=300),
            dict(userId="other"),
            dict(chatWidth=49),
            dict(chatWidth=101),
            dict(statusFields=["git", "git"]),
            dict(confirmSystemPaste="false"),
            dict(popupExceptions=[{"target": "invalid"}]),
            dict(mutedSessions=[{"threadId": "no-target"}]),
            dict(mutedSessions=[dict(target="target-a", threadId="")]),
            dict(mutedSessions=[dict(target="target-a", threadId="one", userId="other")]),
            dict(pushFollowsPopup="false"),
            dict(planStageOrder="invalid"),
            dict(planStageOrder=None),
            dict(planStageOrder=1),
            dict(chatSwipeLeft="terminal"),
            dict(chatSwipeLeft=None),
            dict(chatSwipeLeft=True),
            dict(chatButtons=["plan", "plan"]),
            dict(chatButtons=["menu"]),
            dict(chatButtons=["plan", "terminal", "planMode", "plan"]),
            dict(chatButtons=[1]),
            dict(chatButtons="terminal"),
            dict(chatButtons=None),
        ]:
            bad = dict(revision=4, settings={**settings, **invalid})
            self.assertEqual(a.put(path, json=bad, headers=HEADERS).status_code, 422)
        settings.update(
            syncReading=False,
            confirmSystemPaste=True,
            statusFields=[],
            popupExceptions=[dict(target="target-a", threadId="one")],
            mutedSessions=[dict(target="target-b", threadId="one")],
            planStageOrder="unfinished",
            chatSwipeLeft="menu",
            chatButtons=["terminal"],
            pushFollowsPopup=True,
        )
        self.assertEqual(
            second.put(path, json=dict(revision=4, settings=settings), headers=HEADERS).status_code, 200
        )
        settings["popupExceptions"] = []
        self.assertEqual(a.get(path).json(), dict(revision=5, settings=settings))
        self.assertEqual(b.get(path).json(), initial)
        for revision, fields in enumerate(
            [
                [
                    "model",
                    "effort",
                    "quota",
                    "git",
                    "permission",
                    "resetTime",
                    "resetCountdown",
                    "connection",
                    "context",
                ],
                ["effort", "resetCountdown"],
                ["model", "resetTime"],
            ],
            5,
        ):
            settings["statusFields"] = fields
            self.assertEqual(
                a.put(path, json=dict(revision=revision, settings=settings), headers=HEADERS).status_code, 200
            )
            self.assertEqual(second.get(path).json()["settings"]["statusFields"], fields)

    def test_legacy_popup_exceptions_migrate_only_explicit_global_exclusions(self):
        path = "/api/v2/appearance"
        sessions = [dict(target="west", threadId="shared")]
        for automatic, username in [(True, "fixture-alice"), (False, "fixture-bob")]:
            with self.subTest(automatic=automatic):
                client = self.client()
                self.login(client, username)
                legacy = dict(
                    theme="dark",
                    chatWidth=90,
                    statusFields=[],
                    renderAllMessages=False,
                    autoInteractionPopup=automatic,
                    popupExceptions=sessions,
                    terminalPasteEnter=True,
                    confirmSystemPaste=True,
                )
                with patch(
                    "codex_rc.server.appearance.read",
                    return_value=dict(revision=2, settings=legacy, statusFieldsVersion=2),
                ):
                    first = client.get(path).json()
                self.assertEqual(first["revision"], 2)
                settings = first["settings"]
                self.assertEqual(settings["mutedSessions"], sessions if automatic else [])
                self.assertEqual(settings["popupExceptions"], [])
                self.assertEqual(client.get(path).json(), first)

                # An older tab can still save its theme without dropping another tab's mutes.
                old = {key: value for key, value in settings.items() if key != "mutedSessions"}
                old["theme"] = "light"
                saved = client.put(path, json=dict(revision=2, settings=old), headers=HEADERS)
                self.assertEqual(saved.json()["settings"], dict(settings, theme="light"))
                # A modern popup-only exception must not be reinterpreted after reloading.
                modern = dict(old, autoInteractionPopup=True, popupExceptions=sessions, mutedSessions=[])
                saved = client.put(path, json=dict(revision=3, settings=modern), headers=HEADERS)
                self.assertEqual(saved.status_code, 200)
                self.assertEqual(
                    client.get(path).json(), dict(revision=4, settings=dict(modern, popupExceptions=[]))
                )

    def test_prompt_library_account_scope_without_target_connection(self):
        a, b, second = self.client(), self.client(), self.client()
        path = "/api/v2/prompts"
        self.assertEqual(a.get(path).status_code, 401)
        self.login(a, "fixture-alice")
        self.login(b, "fixture-bob")
        self.login(second, "fixture-alice")
        initial = {"revision": 0, "items": []}
        self.assertEqual(a.get(path).json(), initial)
        saved = a.put(path, json={"revision": 0, "items": ["Synthetic prompt"]}, headers=HEADERS)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(second.get(path).json(), saved.json())
        self.assertEqual(b.get(path).json(), initial)
        stale = second.put(path, json=initial, headers=HEADERS)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["code"], "HTTP_409")
        self.assertEqual(
            a.put(path, json={"revision": 1, "items": ["same", "same"]}, headers=HEADERS).status_code, 422
        )
        self.assertEqual(a.get(path).json(), saved.json())

    def test_private_registration_approval_and_repeat_claim(self):
        import asyncssh
        from codex_rc.server.registry import TargetRegistry
        from codex_rc.server.ssh_connector import ApprovedSSHBinding

        a, b = self.client(), self.client()
        self.login(a, "fixture-alice")
        self.login(b, "fixture-bob")
        body = dict(
            label="New environment",
            address="192.0.2.42",
            port=22,
            linuxUser="fixture",
            socketPath="/fixture/control.sock",
        )
        path = "/api/v2/environment-requests"
        proposed = a.post(path, json=body, headers=HEADERS).json()
        self.assertIsNone(proposed["approvalId"])
        self.assertEqual(a.post(path, json=body, headers=HEADERS).json(), proposed)
        self.assertEqual(len(a.get(path).json()["items"]), 1)
        self.assertEqual(b.get(path).json()["items"], [])
        self.assertEqual(b.delete(path + "/" + proposed["requestId"], headers=HEADERS).status_code, 404)
        self.assertEqual(a.post(path, json={**body, "linuxUser": "root"}, headers=HEADERS).status_code, 422)
        registry = TargetRegistry(self.repo)
        binding = ApprovedSSHBinding(
            body["address"],
            22,
            "fixture",
            body["socketPath"],
            asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )
        approval = registry.approve(self.alice["id"], body["label"], binding)
        self.assertEqual(a.get(path).json()["items"], [])
        self.assertEqual(a.post(path, json=body, headers=HEADERS).json()["approvalId"], approval)
        self.assertEqual(b.get("/api/v2/approved-bindings").json()["items"], [])
        self.assertEqual(a.get("/api/v2/approved-bindings").json()["items"][0]["id"], approval)
        claim = dict(approvalId=approval)
        self.assertEqual(b.post("/api/v2/targets", json=claim, headers=HEADERS).status_code, 404)
        result = a.post("/api/v2/targets", json=claim, headers=HEADERS).json()
        # Knowing another owner's target and credential revision grants no actuator
        # or metadata access. All routes use the same not-found response.
        admin = self.client()
        self.login(admin)
        path = "/api/v2/targets/" + result["id"]
        for other in (b, admin):
            for suffix in ("/status", "/credentials"):
                self.assertEqual(other.get(path + suffix).status_code, 404)
            for suffix, payload in (
                ("/credentials", {}),
                ("/credentials/rotate", {"expectedRevision": 1}),
                ("/disconnect", {}),
                (
                    "/connect",
                    {
                        "method": "password",
                        "password": "fixture",
                        "operationId": "00000000-0000-4000-a000-000000000001",
                    },
                ),
            ):
                self.assertEqual(other.post(path + suffix, headers=HEADERS, json=payload).status_code, 404)
            self.assertEqual(other.delete(path, headers=HEADERS).status_code, 404)
            self.assertEqual(
                other.patch(
                    path, json={"label": "other", "expectedRevision": 1}, headers=HEADERS
                ).status_code,
                404,
            )
        self.assertEqual(result["label"], body["label"])
        self.assertEqual(a.post("/api/v2/targets", json=claim, headers=HEADERS).json(), result)
        self.assertEqual(
            a.post("/api/v2/targets", json={**claim, "address": "192.0.2.77"}, headers=HEADERS).status_code,
            422,
        )

    def test_isolation_and_v2_boundary(self):
        a, b, admin = self.client(), self.client(), self.client()
        marker = a.get("/api/v2/deployment").json()
        self.assertEqual(set(marker), {"apiVersion", "messageLimits", "sshTerminal"})
        self.assertEqual(marker["apiVersion"], 2)
        self.assertIs(marker["sshTerminal"], False)
        self.assertEqual(a.get("/api/v2/health/live").json(), {"status": "ok"})
        self.assertEqual(a.get("/api/v2/health/ready").json(), {"status": "ready"})
        self.assertEqual(a.get("/api/deployment").status_code, 404)
        self.assertEqual(a.get("/api/v1/state").status_code, 404)
        self.assertEqual(a.get("/api/v2/targets").status_code, 401)
        a.cookies.set("codex_rc_session", "synthetic-local-cookie")
        self.assertEqual(a.get("/api/v2/targets").status_code, 401)
        self.login(a, "fixture-alice")
        self.login(b, "fixture-bob")
        self.login(admin)
        self.assertNotIn("mode", a.get("/api/v2/diagnostics").json())
        self.assertEqual([x["id"] for x in a.get("/api/v2/targets").json()["items"]], [self.target_a])
        self.assertEqual([x["id"] for x in b.get("/api/v2/targets").json()["items"]], [self.target_b])
        self.assertEqual(admin.get("/api/v2/targets").json()["items"], [])
        self.assertEqual(admin.get("/api/v2/targets/" + self.target_a).status_code, 404)
        self.assertEqual(a.get("/api/v2/targets/" + self.target_b).status_code, 404)
        self.assertEqual(a.get("/api/v2/targets/" + self.target_a).status_code, 200)
        workspace = b.get("/api/v2/auth/session").json()["workspace"]["id"]
        self.assertEqual(a.get("/api/v2/workspaces/" + workspace + "/members").status_code, 404)
        self.assertEqual(a.get("/api/v2/admin/users").status_code, 403)
        self.assertEqual(
            a.post("/api/v2/targets/" + self.target_a + "/connect", json={}, headers=HEADERS).status_code, 422
        )
        self.assertEqual(a.post("/api/v2/targets", json={}, headers=HEADERS).status_code, 422)
        self.assertEqual(
            a.get("/api/v2/targets", headers={"X-User-Id": self.bob["id"]}).json()["items"][0]["id"],
            self.target_a,
        )
        self.assertEqual(a.get("/api/v2/targets").headers["cache-control"], "no-store")

    def active_login_count(self, uid):
        with self.repo.db() as db:
            return db.execute(
                "SELECT COUNT(*) FROM web_sessions WHERE user_id=? AND expires_at>?", (uid, time())
            ).fetchone()[0]

    def test_login_beyond_32_only_replaces_the_current_valid_session(self):
        client, other = self.client(), self.client()
        name = "fixture-alice"
        payload = dict(username=name, password=PASSWORD)
        path = "/api/v2/auth/login"
        self.login(client, name)
        previous = client.cookies.get(COOKIE)
        self.login(other, "fixture-bob")
        bob_token = other.cookies.get(COOKIE)
        uid = self.alice["id"]
        password_hash = self.repo.login_record(name)["password_hash"]
        for i in range(31):
            self.repo.issue(uid, password_hash, f"fixture-{i}", time() + 3600)
        for user in (client, other):
            self.assertEqual(user.post(path, json=payload, headers=HEADERS).status_code, 409)
        self.assertIsNotNone(self.app.state.auth.identity(bob_token))
        self.assertIsNotNone(self.app.state.auth.identity(previous))
        self.assertEqual(other.post("/api/v2/auth/logout", headers=HEADERS).status_code, 200)
        self.login(other, name)
        self.assertIsNone(self.app.state.auth.identity(bob_token))
        self.assertIsNotNone(self.app.state.auth.identity(previous))
        self.assertEqual(self.active_login_count(uid), 33)
        self.assertTrue(all(self.repo.identity(f"fixture-{i}") for i in range(31)))
        with self.repo.db(write=True) as db:
            db.execute("UPDATE web_sessions SET expires_at=0 WHERE digest='fixture-0'")
        self.login(self.client(), name)
        self.assertEqual(self.active_login_count(uid), 33)

    def test_failed_login_rotation_keeps_previous_session(self):
        client = self.client()
        self.login(client, "fixture-alice")
        previous = client.cookies.get(COOKIE)
        with self.repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fail_rotation BEFORE INSERT ON web_sessions
                          BEGIN SELECT RAISE(ABORT, 'fixture failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.issue(
                self.alice["id"],
                self.repo.login_record("fixture-alice")["password_hash"],
                "fixture-next",
                time() + 3600,
            )
        self.assertIsNotNone(self.app.state.auth.identity(previous))

    def test_login_identity_change_has_distinct_conflict(self):
        with patch.object(self.repo, "issue", side_effect=ValueError("User identity changed.")):
            result = self.client().post(
                "/api/v2/auth/login", json=dict(username="fixture-alice", password=PASSWORD), headers=HEADERS
            )
        self.assertEqual(result.status_code, 409)
        self.assertNotIn("设备", result.json()["detail"])
        self.assertFalse(self.active_login_count(self.alice["id"]))

    def test_retired_support_api_preserves_private_history(self):
        path = "/api/v2/support/tickets"
        with self.repo.db(write=True) as db:
            db.execute(
                """INSERT INTO support_tickets(id, requester_id,request_id,title,description,category,priority,created_at,updated_at)
                VALUES('fixture',?,'fixture','fixture','private history','other','normal',1,1)""",
                (self.admin["id"],),
            )
        for name in ("fixture-admin", "fixture-alice"):
            client = self.client()
            self.login(client, name)
            self.assertNotIn("supportTickets", client.get("/api/v2/auth/session").json())
            self.assertEqual(client.get(path).status_code, 404)
            self.assertEqual(client.post(path, headers=HEADERS, json={}).status_code, 404)
        self.assertFalse(any(route.path.startswith(path) for route in self.app.routes))
        with self.repo.db() as db:
            self.assertEqual(
                db.execute("SELECT description FROM support_tickets WHERE id='fixture'").fetchone()[0],
                "private history",
            )

    def test_portable_updates_only_check_for_admin(self):
        from codex_rc.server.release_notices import ReleaseNotices
        from uuid import uuid4

        path = "/api/v2/admin/updates"
        notices = ReleaseNotices(self.config.database.parent / "updates", "stable", "a" * 40)
        self.app = create_app(self.config, notices=notices)
        admin, user = self.client(), self.client()
        self.login(admin)
        self.login(user, "fixture-alice")
        self.assertEqual(user.get(path).status_code, 403)
        self.assertTrue(admin.get("/api/v2/auth/session").json()["manageUpdates"])
        body = dict(operationId=str(uuid4()), action="check")
        with patch.object(notices, "fetch", return_value=["1.0.0"]) as fetch:
            for _ in range(2):
                status = admin.post(path, json=body, headers=HEADERS)
                self.assertEqual(status.status_code, 202)
                self.assertEqual(status.json()["latest"], "1.0.0")
                self.assertFalse(status.json()["installable"])
            self.assertEqual(fetch.await_count, 1)
        body.update(action="install", target="1.0.0", operationId=str(uuid4()))
        self.assertEqual(admin.post(path, json=body, headers=HEADERS).status_code, 403)

    def test_update_settings_require_consent_and_current_revision(self):
        from codex_rc.server import update_state
        from uuid import uuid4

        client = self.client()
        self.login(client)
        directory = self.config.database.parent / "updates"
        directory.mkdir(mode=0o700)
        update_state.write(
            directory, "policy.json", dict(channel="stable", admins=[self.admin["id"]], policyVersion=2)
        )
        path = "/api/v2/admin/updates"
        self.assertEqual(client.get(path).json()["strategy"], "notify")
        settings = dict(period="weekly", strategy="auto", channel="stable", revision=None)

        def send():
            return client.post(
                path,
                json=dict(action="configure", operationId=str(uuid4()), settings=settings),
                headers=HEADERS,
            )

        self.assertEqual(send().status_code, 409)
        settings.update(confirmAutomatic=True)
        saved = send()
        self.assertEqual(saved.status_code, 202)
        self.assertEqual(saved.json()["strategy"], "auto")
        self.assertNotIn("owner", saved.json())
        self.assertEqual(send().status_code, 409)
        settings.update(period="off", revision=saved.json()["revision"])
        self.assertEqual(send().status_code, 409)
        settings.update(strategy="ignore", confirmAutomatic=False)
        self.assertEqual(send().json()["period"], "off")
        self.assertFalse((directory / "job.json").exists())

    @patch("codex_rc.server.updates.subprocess.run")
    def test_update_access_is_opt_in_admin_scoped_and_idempotent(self, wake):
        from codex_rc.server import update_state
        from uuid import uuid4

        path = "/api/v2/admin/updates"
        admin, other = self.client(), self.client()
        self.assertEqual(admin.get(path).status_code, 401)
        self.login(admin)
        self.login(other, "fixture-alice")
        self.assertEqual(admin.get(path).status_code, 403)
        directory = self.config.database.parent / "updates"
        directory.mkdir(mode=0o700)
        update_state.write(
            directory, "policy.json", dict(channel="stable", admins=[self.admin["id"], self.alice["id"]])
        )
        self.assertTrue(admin.get("/api/v2/auth/session").json()["manageUpdates"])
        self.assertEqual(other.get(path).status_code, 403)
        self.assertEqual(admin.get(path).json()["state"], "idle")
        payload = dict(operationId=str(uuid4()), action="install", target="0.1.0")

        def send(client, body):
            return client.post(path, json=body, headers=HEADERS)

        with self.repo.db(write=True) as db:
            db.execute("UPDATE web_sessions SET issued_at=?", (time() - 3600,))
        self.assertEqual(send(other, payload).status_code, 403)
        self.assertEqual(send(admin, payload).status_code, 409)
        update_state.write(directory, "cache.json", dict(latest="0.1.0", installable=True))
        self.assertEqual(send(admin, dict(payload, url="http://example.invalid")).status_code, 422)
        wake.assert_not_called()
        check = dict(operationId=str(uuid4()), action="check")
        wake.side_effect = OSError("no user bus")
        self.assertEqual(send(admin, check).status_code, 202)
        self.assertEqual(send(admin, check).json()["operationId"], check["operationId"])
        wake.assert_called_once()
        job = update_state.read(directory, "job.json")
        self.assertEqual(job["state"], "queued")
        update_state.write(directory, "job.json", dict(job, state="completed"))
        wake.reset_mock(side_effect=True)
        self.assertEqual(send(admin, payload).status_code, 202)
        self.assertEqual(send(admin, payload).json()["operationId"], payload["operationId"])
        self.assertEqual(send(admin, dict(payload, operationId=str(uuid4()))).status_code, 409)
        self.assertNotIn("identity", admin.get(path).json())
        wake.assert_called_once()
        self.assertEqual(
            wake.call_args.args[0],
            ["/usr/bin/systemctl", "--user", "--no-block", "start", "codex-rc-update.service"],
        )
        self.assertEqual(wake.call_args.kwargs["timeout"], 1)
        (directory / "policy.json").unlink()
        self.assertEqual(admin.get(path).status_code, 403)

    def test_login_cookie_devices_and_restart(self):
        a, b = self.client(), self.client()
        result = self.login(a, "fixture-alice", remember=True)
        cookie = result.headers["set-cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Secure", cookie)
        self.assertIn("Max-Age=2592000", cookie)
        self.login(b, "fixture-bob")
        other = b.get("/api/v2/auth/session").json()["deviceId"]
        self.assertEqual(a.get("/api/v2/devices").status_code, 404)
        for method in ("PATCH", "DELETE"):
            self.assertEqual(a.request(method, "/api/v2/devices/" + other, headers=HEADERS).status_code, 404)
        with self.assertRaises(KeyError):
            self.repo.revoke(self.alice["id"], other)
        self.assertTrue(b.get("/api/v2/auth/session").json()["authenticated"])
        token = a.cookies.get(COOKIE)
        restarted = TestClient(create_app(self.config), base_url=ORIGIN)
        self.addCleanup(restarted.close)
        restarted.cookies.set(COOKIE, token)
        self.assertEqual(restarted.get("/api/v2/targets").json()["items"][0]["id"], self.target_a)
        device = a.get("/api/v2/auth/session").json()["deviceId"]
        self.assertEqual(a.delete("/api/v2/devices/" + device, headers=HEADERS).status_code, 404)
        self.assertEqual(
            a.post("/api/v2/auth/logout", headers={**HEADERS, "X-RC-Device": device}).status_code, 200
        )
        self.assertFalse(restarted.get("/api/v2/auth/session").json()["authenticated"])
        with self.repo.db(write=True) as db:
            db.execute("UPDATE web_sessions SET expires_at=?", (time() - 1,))
        self.assertEqual(b.get("/api/v2/targets").status_code, 401)

    def test_unscoped_login_and_legacy_cookie_cannot_authenticate(self):
        from fastapi.testclient import TestClient as Browser

        tab = self.enterContext(TestClient(self.app, base_url=ORIGIN))
        self.login(tab, "fixture-alice")
        browser = self.enterContext(Browser(self.app, base_url=ORIGIN))
        browser.cookies.set("codex_rc_central_session", tab.cookies[COOKIE])
        self.assertFalse(browser.get("/api/v2/auth/session").json()["authenticated"])
        self.assertEqual(browser.get("/api/v2/targets").status_code, 401)
        response = browser.post(
            "/api/v2/auth/login", json=dict(username="fixture-bob", password=PASSWORD), headers=HEADERS
        )
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("set-cookie", response.headers)
        self.assertEqual(browser.post("/api/v2/auth/logout", headers=HEADERS).status_code, 422)
        self.assertTrue(tab.get("/api/v2/auth/session").json()["authenticated"])

    def test_browser_login_race_and_stale_version(self):
        from concurrent.futures import ThreadPoolExecutor
        from fastapi.testclient import TestClient as Browser
        from threading import Barrier

        c = self.enterContext(Browser(self.app, base_url=ORIGIN))
        initial = c.get("/api/v2/auth/session").json()
        headers = HEADERS | {"X-RC-Login": initial["loginVersion"]}
        gate = Barrier(2)

        def attempt(name):
            gate.wait()
            return c.post("/api/v2/auth/login", json=dict(username=name, password=PASSWORD), headers=headers)

        with ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(attempt, ["fixture-alice", "fixture-bob"]))
        self.assertEqual(sorted(x.status_code for x in answers), [200, 409])
        self.assertEqual(
            self.active_login_count(self.alice["id"]) + self.active_login_count(self.bob["id"]), 1
        )
        for response in answers:
            if response.status_code == 409:
                self.assertNotIn("set-cookie", response.headers)
        device = c.get("/api/v2/auth/session").json()["deviceId"]
        self.assertEqual(c.get("/api/v2/targets").status_code, 401)
        self.assertEqual(c.get("/api/v2/targets", headers={"X-RC-Device": device}).status_code, 200)
        self.assertEqual(c.get("/api/v2/tabs/" + "a" * 32 + "/auth/session").status_code, 404)
        self.assertEqual(
            c.post("/api/v2/auth/logout", headers=HEADERS | {"X-RC-Device": device}).status_code, 200
        )
        self.assertEqual(
            c.post(
                "/api/v2/auth/login", json=dict(username="fixture-alice", password=PASSWORD), headers=headers
            ).status_code,
            409,
        )
        current = c.get("/api/v2/auth/session").json()
        self.assertFalse(current["authenticated"])
        self.assertNotEqual(current["loginVersion"], initial["loginVersion"])
        self.assertEqual(
            c.post(
                "/api/v2/auth/login",
                json=dict(username="fixture-bob", password=PASSWORD),
                headers=HEADERS | {"X-RC-Login": current["loginVersion"]},
            ).status_code,
            200,
        )
        for path in ("/api/v2/targets", "/api/v2/auth/session"):
            self.assertEqual(c.get(path, headers={"X-RC-Device": device}).status_code, 401)
        self.assertEqual(
            c.post("/api/v2/auth/logout", headers=HEADERS | {"X-RC-Device": device}).status_code, 401
        )
        self.assertEqual(c.get("/api/v2/auth/session").json()["user"]["username"], "fixture-bob")

    def test_admin_create_disable_and_recent_authorization(self):
        admin, a = self.client(), self.client()
        self.login(admin)
        self.login(a, "fixture-alice")
        body = {"username": "fixture-new", "password": OTHER}
        self.assertEqual(a.post("/api/v2/admin/users", json=body, headers=HEADERS).status_code, 403)
        self.assertEqual(admin.post("/api/v2/admin/users", json=body).status_code, 403)
        self.assertEqual(
            admin.post(
                "/api/v2/admin/users", json=body | {"platformRole": "invalid"}, headers=HEADERS
            ).status_code,
            422,
        )
        result = admin.post("/api/v2/admin/users", json=body, headers=HEADERS)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json()["platformRole"], "user")
        self.assertNotIn("password", result.text)
        self.assertEqual(admin.post("/api/v2/admin/users", json=body, headers=HEADERS).status_code, 409)
        self.assertEqual(
            admin.patch(
                "/api/v2/admin/users/" + self.alice["id"], json={"enabled": False}, headers=HEADERS
            ).status_code,
            200,
        )
        self.assertEqual(a.get("/api/v2/targets").status_code, 401)
        self.assertEqual(
            a.post(
                "/api/v2/auth/login",
                json={"username": "fixture-alice", "password": PASSWORD},
                headers=HEADERS,
            ).status_code,
            401,
        )
        identity = self.app.state.auth.identity(admin.cookies.get(COOKIE))
        self.repo.revoke(identity.user_id, identity.device_id)
        with self.assertRaises(PermissionError):
            self.repo.create_user("stale-admin", hash_password(OTHER), identity)

    def test_web_role_changes_are_transactional_and_revoke_old_authority(self):
        admin, alice, bob = self.client(), self.client(), self.client()
        self.login(admin)
        self.login(alice, "fixture-alice")
        self.login(bob, "fixture-bob")
        base = "/api/v2/admin/users/"
        alice_role = base + self.alice["id"] + "/role"
        admin_role = base + self.admin["id"] + "/role"
        role = {"platformRole": "admin"}
        ordinary = {"platformRole": "user"}
        self.assertEqual(alice.patch(alice_role, json=role, headers=HEADERS).status_code, 403)
        self.assertEqual(admin.patch(alice_role, json=role).status_code, 403)
        self.assertEqual(admin.patch(admin_role, json=ordinary, headers=HEADERS).status_code, 409)
        new = admin.post(
            base.rstrip("/"),
            json={
                "username": "fixture-new-admin",
                "password": OTHER,
                **role,
            },
            headers=HEADERS,
        )
        self.assertEqual(new.status_code, 201, new.text)
        self.assertEqual(new.json()["platformRole"], "admin")
        self.assertTrue(new.json()["mustChangePassword"])
        self.assertEqual(admin.patch(admin_role, json=ordinary, headers=HEADERS).status_code, 409)
        recovery = admin.post(
            "/api/v2/admin/account-tickets",
            json={
                "username": "fixture-alice",
                "purpose": "recovery",
            },
            headers=HEADERS,
        )
        self.assertEqual(recovery.status_code, 201, recovery.text)
        with self.repo.db(write=True) as db:
            db.execute(
                "INSERT INTO account_recovery VALUES (?, 'fixture-digest', NULL, NULL)", (self.alice["id"],)
            )
        promoted = admin.patch(alice_role, json=role, headers=HEADERS)
        self.assertEqual(promoted.status_code, 200, promoted.text)
        self.assertEqual(promoted.json()["platformRole"], "admin")
        self.assertEqual(alice.get("/api/v2/targets").status_code, 401)
        self.assertEqual(bob.get("/api/v2/targets").status_code, 200)
        with self.repo.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM account_recovery WHERE user_id=?", (self.alice["id"],)
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM account_tickets WHERE subject=?", (self.alice["id"],)
                ).fetchone()[0],
                0,
            )
        self.login(alice, "fixture-alice")
        self.assertEqual(alice.get(base.rstrip("/")).status_code, 200)
        self.assertEqual({t["id"] for t in alice.get("/api/v2/targets").json()["items"]}, {self.target_a})
        issued = alice.post(
            "/api/v2/admin/account-tickets",
            json={
                "username": "fixture-invited",
                "purpose": "invite",
            },
            headers=HEADERS,
        )
        self.assertEqual(issued.status_code, 201, issued.text)
        self.assertEqual(admin.patch(admin_role, json=ordinary, headers=HEADERS).status_code, 200)
        self.assertEqual(admin.get(base.rstrip("/")).status_code, 401)
        self.login(admin)
        self.assertEqual(admin.get(base.rstrip("/")).status_code, 403)
        self.assertEqual(alice.patch(alice_role, json=ordinary, headers=HEADERS).status_code, 409)
        # A stale client and a bad role cannot modify the remaining administrator.
        self.assertEqual(admin.patch(alice_role, json=ordinary, headers=HEADERS).status_code, 403)
        self.assertEqual(
            alice.patch(alice_role, json={"platformRole": "owner"}, headers=HEADERS).status_code, 422
        )
        self.assertEqual(
            alice.patch(base + self.bob["id"] + "/role", json=role, headers=HEADERS).status_code, 200
        )
        self.assertEqual(alice.patch(alice_role, json=ordinary, headers=HEADERS).status_code, 200)
        self.assertEqual(alice.get(base.rstrip("/")).status_code, 401)
        with self.repo.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM account_tickets WHERE issuer=?", (self.alice["id"],)
                ).fetchone()[0],
                0,
            )

    def test_manage_administrator_accounts_with_ready_admin_protection(self):
        admin, alice, bob = self.client(), self.client(), self.client()
        self.login(admin)
        self.login(alice, "fixture-alice")
        self.login(bob, "fixture-bob")
        base = "/api/v2/admin/users/"
        primary = base + self.admin["id"]
        peer = base + self.alice["id"]
        for endpoint, method, body in (
            (primary, "PATCH", {"enabled": False}),
            (primary + "/offboard", "POST", {}),
            (primary + "/temporary-password", "POST", {"password": OTHER}),
        ):
            self.assertEqual(admin.request(method, endpoint, json=body, headers=HEADERS).status_code, 409)
        pending = admin.post(
            base.rstrip("/"),
            headers=HEADERS,
            json={
                "username": "fixture-pending-admin",
                "password": OTHER,
                "platformRole": "admin",
            },
        )
        self.assertEqual(pending.status_code, 201)
        self.assertEqual(admin.patch(primary, headers=HEADERS, json={"enabled": False}).status_code, 409)
        self.assertEqual(
            admin.patch(peer + "/role", headers=HEADERS, json={"platformRole": "admin"}).status_code, 200
        )
        self.login(alice, "fixture-alice")
        proof = alice.post("/api/v2/admin/open-invitations", headers=HEADERS, json={})
        self.assertEqual(proof.status_code, 201)
        self.assertEqual(
            bob.post(peer + "/temporary-password", headers=HEADERS, json={"password": OTHER}).status_code, 403
        )
        self.assertEqual(
            admin.post(peer + "/temporary-password", headers=HEADERS, json={"password": OTHER}).status_code,
            200,
        )
        self.assertEqual(alice.get("/api/v2/admin/users").status_code, 401)
        self.assertEqual(admin.patch(primary, headers=HEADERS, json={"enabled": False}).status_code, 409)
        with self.repo.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM account_tickets WHERE issuer=?", (self.alice["id"],)
                ).fetchone()[0],
                0,
            )
        self.login(alice, "fixture-alice", password=OTHER)
        self.assertTrue(alice.get("/api/v2/auth/session").json()["mustChangePassword"])
        self.assertEqual(alice.get("/api/v2/admin/users").status_code, 403)
        response = alice.post(
            "/api/v2/auth/password",
            headers=HEADERS,
            json={
                "currentPassword": OTHER,
                "newPassword": OTHER + "-changed",
                "remember": False,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(alice.get("/api/v2/admin/users").status_code, 200)
        disabled = admin.patch(peer, headers=HEADERS, json={"enabled": False})
        self.assertEqual(disabled.status_code, 200)
        self.assertEqual(disabled.json()["platformRole"], "admin")
        self.assertFalse(disabled.json()["enabled"])
        self.assertEqual(alice.get("/api/v2/admin/users").status_code, 401)
        self.assertEqual(admin.patch(peer, headers=HEADERS, json={"enabled": True}).status_code, 200)
        self.login(alice, "fixture-alice", password=OTHER + "-changed")
        self.assertEqual(alice.get("/api/v2/admin/users").status_code, 200)
        removed = admin.post(peer + "/offboard", headers=HEADERS, json={})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertTrue(removed.json()["departed"])
        self.assertFalse(removed.json()["enabled"])
        self.assertEqual(alice.get("/api/v2/admin/users").status_code, 401)
        self.assertEqual(admin.patch(peer, headers=HEADERS, json={"enabled": True}).status_code, 409)
        self.assertEqual({t["id"] for t in bob.get("/api/v2/targets").json()["items"]}, {self.target_b})
        with self.repo.db() as db:
            self.assertEqual(
                db.execute("SELECT status FROM targets WHERE id=?", (self.target_a,)).fetchone()[0],
                "disabled",
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM target_grants WHERE user_id=?", (self.alice["id"],)
                ).fetchone()[0],
                0,
            )

    def test_confirm_refreshes_only_current_device_and_preserves_absolute_deadline(self):
        c = self.client()
        self.login(c, "fixture-alice", remember=True)
        with self.repo.db(write=True) as db:
            db.execute("UPDATE web_sessions SET issued_at=?", (time() - 1000,))
            expiry = db.execute("SELECT expires_at FROM web_sessions").fetchone()[0]
        self.assertFalse(c.get("/api/v2/auth/session").json()["needsConfirmation"])
        self.assertEqual(
            c.post("/api/v2/auth/confirm", headers=HEADERS, json={"password": OTHER}).status_code, 403
        )
        self.assertFalse(c.get("/api/v2/auth/session").json()["needsConfirmation"])
        self.assertEqual(
            c.post("/api/v2/auth/confirm", headers=HEADERS, json={"password": PASSWORD}).status_code, 200
        )
        self.assertFalse(c.get("/api/v2/auth/session").json()["needsConfirmation"])
        with self.repo.db() as db:
            self.assertEqual(
                [tuple(row) for row in db.execute("SELECT expires_at FROM web_sessions")], [(expiry,)]
            )

    def test_invalid_login_rate_and_generic_error(self):
        client = self.client()
        for _ in range(8):
            result = client.post(
                "/api/v2/auth/login", json={"username": "fixture-alice", "password": OTHER}, headers=HEADERS
            )
            self.assertEqual(result.status_code, 401)
            self.assertNotIn(OTHER, result.text)
            self.assertEqual(set(result.json()), {"detail", "code", "requestId"})
        self.assertEqual(
            client.post(
                "/api/v2/auth/login", json={"username": "fixture-alice", "password": OTHER}, headers=HEADERS
            ).status_code,
            429,
        )


class InitialPasswordTests(unittest.TestCase):
    def test_initial_admin_lan_restriction_rotation_and_owner_gating(self):
        from codex_rc.passwords import initial_password_hash
        from starlette.websockets import WebSocketDisconnect

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lan = "192.168.50.10"
            endpoint = f"https://{lan}:6901"
            loopback = "https://127.0.0.1:6901"
            config = ServerConfig(
                root / "central.db",
                b"k" * 32,
                frozenset({endpoint, loopback}),
                root,
                root,
                root,
                port=6901,
                lan_host=lan,
            )
            app = create_app(config)
            repo = app.state.repository
            repo.bootstrap_admin("admin", initial_password_hash("admin", "admin"), must_change_password=True)
            body = {"username": "admin", "password": "admin", "remember": True}
            with TestClient(app, base_url=loopback) as proxy:
                self.assertEqual(
                    proxy.post(
                        "/api/v2/auth/login", json=body, headers={"Origin": endpoint, "Host": lan + ":6901"}
                    ).status_code,
                    403,
                )
            headers = {"Origin": endpoint}
            with TestClient(app, base_url=endpoint) as web:
                self.assertEqual(web.post("/api/v2/auth/login", json=body, headers=headers).status_code, 200)
                cookie = web.cookies.get("__Host-rc-login-6901")
                self.assertTrue(web.get("/api/v2/auth/session").json()["mustChangePassword"])
                self.assertEqual(web.get("/api/v2/targets").status_code, 403)
                self.assertEqual(web.get("/api/v2/admin/users").status_code, 403)
                self.assertEqual(
                    web.post("/api/v2/auth/confirm", headers=headers, json={"password": "admin"}).status_code,
                    403,
                )
                with (
                    self.assertRaises(WebSocketDisconnect),
                    web.websocket_connect(
                        endpoint.replace("https:", "wss:") + PREFIX + "/events", headers=headers
                    ),
                ):
                    pass
                new_password = "synthetic-central-renewed"
                response = web.post(
                    "/api/v2/auth/password",
                    headers=headers,
                    json={"currentPassword": "admin", "newPassword": new_password, "remember": True},
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertFalse(web.get("/api/v2/auth/session").json()["mustChangePassword"])
                self.assertEqual(web.get("/api/v2/targets").status_code, 200)
                self.assertNotEqual(cookie, web.cookies.get("__Host-rc-login-6901"))
                created = web.post(
                    "/api/v2/admin/users",
                    headers=headers,
                    json={"username": "fixture-user", "password": PASSWORD},
                )
                self.assertTrue(created.json()["mustChangePassword"])
            with TestClient(create_app(config), base_url=loopback) as web:
                headers = {"Origin": loopback}
                self.assertEqual(web.post("/api/v2/auth/login", headers=headers, json=body).status_code, 401)
                web.cookies.set("__Host-rc-login-6901", cookie, path="/", domain="127.0.0.1")
                self.assertEqual(web.get("/api/v2/targets").status_code, 401)
                self.assertEqual(
                    web.post(
                        "/api/v2/auth/login", headers=headers, json={**body, "password": new_password}
                    ).status_code,
                    200,
                )
                self.assertEqual(web.get("/api/v2/targets").status_code, 200)
                self.assertEqual(web.post("/api/v2/auth/logout", headers=headers).status_code, 200)
                self.assertEqual(
                    web.post(
                        "/api/v2/auth/login",
                        headers=headers,
                        json={"username": "fixture-user", "password": PASSWORD},
                    ).status_code,
                    200,
                )
                self.assertTrue(web.get("/api/v2/auth/session").json()["mustChangePassword"])
                self.assertEqual(web.get("/api/v2/targets").status_code, 403)
