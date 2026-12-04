"""Deployment-owner audit export reads only bounded, pseudonymous records."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import time
import unittest

from codex_rc import audit
from codex_rc.auth import Auth, Identity
from codex_rc.central.repository import CentralRepository
from codex_rc.cli import main
from codex_rc.operations import Operations


class AuditExportTests(unittest.TestCase):
    def test_incremental_export_retention_and_private_file_permission(self):
        for mode in ("local", "central"):
            with self.subTest(mode=mode), TemporaryDirectory() as directory:
                path = Path(directory) / "state.db"
                store = Auth("fixture-secret", path) if mode == "local" else CentralRepository(path)
                if mode == "local":
                    ops = Operations(store)
                    op, _ = ops.begin(
                        Identity("fixture-device", "owner"), "fixture-operation", "answer:fixture", {}
                    )
                    ops.update(op, "unknown")
                    store.audit(
                        "fixture-device",
                        "fixture-secret-action",
                        "fixture-secret-outcome",
                        "fixture-secret-object",
                    )
                else:
                    user = store.bootstrap_admin("fixture-user", "hash")
                    target = store.add_placeholder(user["id"], "fixture-target", "ssh")
                    with store.db(write=True) as db:
                        ws = db.execute("SELECT id FROM workspaces").fetchone()[0]
                        db.execute(
                            """INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at,actor_device) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                            (
                                target,
                                ws,
                                user["id"],
                                "fixture-operation",
                                "fixture-thread",
                                "interaction",
                                "fixture-secret",
                                "unknown",
                                time(),
                                time(),
                                "fixture-device",
                            ),
                        )
                    store.audit(
                        None, "fixture-secret-action", "fixture-secret-outcome", "fixture-secret-object"
                    )

                def run(*options, success=True):
                    capture = StringIO()
                    with redirect_stdout(capture), redirect_stderr(StringIO()):
                        code = main(["export-audit", "--mode", mode, "--database", str(path), *options])
                    self.assertEqual(code, 0 if success else 1)
                    if success:
                        self.assertNotIn("fixture-", capture.getvalue())
                        return json.loads(capture.getvalue())

                before = path.stat().st_mtime_ns
                first = run("--limit", "1")
                again = run("--limit", "1")
                self.assertEqual(again, first)
                self.assertTrue(first["hasMore"])
                end = run(
                    "--after",
                    str(first["nextAfter"]),
                    "--stream",
                    first["stream"],
                    "--last-event",
                    first["items"][-1]["eventId"],
                )
                self.assertEqual(end["items"][-1]["action"], "other")
                self.assertEqual(end["items"][-1]["outcome"], "other")
                self.assertEqual(end["diagnostics"]["unknownOperations"], 1)
                run("--after", "1", "--last-event", "wrong", success=False)
                run("--after", "9223372036854775808", success=False)
                run("--stream", "another", success=False)
                self.assertEqual(path.stat().st_mtime_ns, before)
                with sqlite3.connect(path) as db:
                    clock = "at" if mode == "local" else "created_at"
                    audit.configure(db, clock, audit.AuditPolicy(1, 100))
                    db.execute(f"UPDATE audit SET {clock}=0")
                    if mode == "central":
                        query = "INSERT INTO audit(created_at,action,outcome) VALUES (?,'login','success')"
                    else:
                        query = "INSERT INTO audit(at,action,outcome) VALUES (?,'login','success')"
                    db.executemany(query, [(time(),)] * 105)
                page = run()
                self.assertTrue(page["retentionGap"])
                self.assertGreater(page["purgedThrough"], first["nextAfter"])
                self.assertEqual(page["diagnostics"]["unknownOperations"], 1)
                self.assertEqual(page["diagnostics"]["auditEvents"], 100)
                self.assertTrue(page["diagnostics"]["auditNearCapacity"])
                self.assertEqual(len({item["eventId"] for item in page["items"]}), 100)
                path.chmod(0o644)
                run(success=False)

    def test_policy_rejects_invalid_config(self):
        for args in ((0, 100), (3651, 100), (1, 99), (30, 1000001)):
            with self.assertRaises(ValueError):
                audit.AuditPolicy(*args)
