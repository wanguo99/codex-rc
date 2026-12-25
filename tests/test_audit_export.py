"""Deployment-owner audit export reads only bounded, pseudonymous records."""

from contextlib import closing, redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import time
import unittest

from codex_rc import audit
from codex_rc.central.operation_journal import CentralOperations
from codex_rc.central.repository import CentralRepository, SCHEMA_VERSION
from codex_rc.cli import main


class AuditExportTests(unittest.TestCase):
    def test_capacity_counts_each_reserved_member_once_per_target(self):
        with TemporaryDirectory() as directory:
            store = CentralRepository(Path(directory) / "state.db")
            with store.db(write=True) as db:
                store.upgrade(db, SCHEMA_VERSION)
            user = store.bootstrap_admin("fixture-user", "hash")["id"]
            target, other = (store.add_placeholder(user, name, "ssh") for name in ("one", "two"))
            with store.db(write=True) as db:
                workspace = db.execute("SELECT id FROM workspaces").fetchone()[0]
                db.executemany(
                    """INSERT INTO central_operations
                       (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at)
                       VALUES (?,?,?,?,'thread','archive','fixture','confirmed',1,1)""",
                    ((target if i < 8999 else other, workspace, user, f"operation-{i}") for i in range(9000)),
                )

                def near_capacity():
                    return audit.export_page(db)["diagnostics"]["operationNearCapacity"]

                self.assertFalse(near_capacity())  # 8,999 and 1, on different targets.

                # Member 0 already has a corresponding operation. All other
                # members occupy a slot regardless of their final decision.
                def reserve(start, chunk):
                    db.execute(
                        """INSERT INTO central_batches VALUES(?,?,?,?,'device','scope','epoch',
                           'executor','archive','fixture',?,1)""",
                        (target, f"batch-{start}", workspace, user, len(chunk)),
                    )
                    db.executemany(
                        """INSERT INTO central_batch_members VALUES(?,?,?,?,?,'fixture',?,1)""",
                        (
                            (
                                target,
                                f"batch-{start}",
                                pos,
                                "thread" if value == "admitted" else f"thread-{start + pos}",
                                "operation-0" if value == "admitted" else f"member-{start + pos}",
                                value,
                            )
                            for pos, value in enumerate(chunk)
                        ),
                    )

                reserve(0, ["admitted"])
                self.assertEqual(CentralOperations.used(db, target), 8999)
                self.assertFalse(near_capacity())
                reserve(1, ["pending"])
                self.assertEqual(CentralOperations.used(db, target), 9000)
                self.assertTrue(near_capacity())
                decisions = ["rejected"] + ["skipped"] * 999
                for start in range(0, len(decisions), 20):
                    reserve(start + 2, decisions[start : start + 20])
                self.assertEqual(CentralOperations.used(db, target), 10000)
                self.assertEqual(CentralOperations.used(db, other), 1)
                self.assertTrue(near_capacity())

    def test_incremental_export_retention_and_private_file_permission(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state.db"
            store = CentralRepository(path)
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
            store.audit(None, "fixture-secret-action", "fixture-secret-outcome", "fixture-secret-object")

            def run(*options, success=True):
                capture = StringIO()
                with redirect_stdout(capture), redirect_stderr(StringIO()):
                    code = main(["export-audit", "--database", str(path), *options])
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
            with closing(sqlite3.connect(path)) as db, db:
                clock = "created_at"
                audit.configure(db, clock, audit.AuditPolicy(1, 100))
                db.execute(f"UPDATE audit SET {clock}=0")
                query = "INSERT INTO audit(created_at,action,outcome) VALUES (?,'login','success')"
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
