"""Check synthetic account transitions and the exact 001 receipts. No products, sockets or user data."""

from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import reconcile_state as lab


def encoded(obj, *, indent=None):
    return (json.dumps(obj, sort_keys=True, indent=indent) + "\n").encode()


def response(code, **body):
    return SimpleNamespace(status_code=code, json=lambda: body)


def observe(obj, code=0, stderr=b""):
    return lab.observation(subprocess.CompletedProcess([], code, encoded(obj), stderr))


class Business(unittest.TestCase):
    def invoke(self, *, login=200, authenticated=True, workspace="w", items=None, withdrawn=404, targets=200):
        identity = SimpleNamespace(user_id="u", workspace_id="w", username="new")
        role = "active" if login == 200 else "disabled"
        data = SimpleNamespace(
            accounts={role: (identity, object())}, devices=set(), retained="one", removed="two"
        )
        browser = Mock(headers={})
        browser.post.return_value = response(login)
        browser.get.side_effect = [
            response(200, authenticated=False, loginVersion=object()),
            response(
                200,
                authenticated=authenticated,
                mustChangePassword=False,
                user={"id": "u"},
                workspace={"id": workspace},
                deviceId="d",
            ),
            response(targets, items=items if items is not None else [dict(id="one", role="owner")]),
            response(200, state="offline"),
            response(withdrawn),
        ]
        reply = lab.business(browser, role, data, False)
        self.assertEqual(browser.post.call_count, 1)
        self.assertEqual(browser.get.call_count, 5 if authenticated else 3)
        return reply

    def test_active_has_exact_scope(self):
        self.assertEqual(self.invoke(), lab.expected()["released"]["active"])
        grant = dict(id="one", role="owner")
        for kwargs in (
            dict(items=[]),
            dict(items=[grant, grant]),
            dict(items=[grant, dict(id="two", role="owner")]),
            dict(workspace="other"),
            dict(withdrawn=200),
            dict(items=[dict(id="one", role="reader")]),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(AssertionError):
                self.invoke(**kwargs)

    def test_denial_requires_all_three_observations(self):
        negative = dict(login=401, authenticated=False, targets=401)
        self.assertEqual(self.invoke(**negative), lab.expected()["restart"]["disabled"])
        for kwargs in (dict(login=403), dict(login=429), dict(authenticated=True), dict(targets=200)):
            with self.subTest(kwargs=kwargs), self.assertRaises(AssertionError):
                self.invoke(**(negative | kwargs))


class Receipts(unittest.TestCase):
    def test_both_starts_and_the_available_source_are_required(self):
        valid = lab.expected()
        self.assertTrue(observe(valid)["passed"])
        for phase in lab.PHASES:
            for role in (*lab.ROLES, "database"):
                for field in valid[phase][role]:
                    row = json.loads(encoded(valid))
                    del row[phase][role][field]
                    self.assertFalse(observe(row)["passed"])
        for path, value in (
            (("restart", "departed", "login"), 200),
            (("released", "disabled", "targets"), 200),
            (("source", "active", "withdrawn"), 404),
            (("restart", "database", "pendingRequests"), 3),
            (("reconcile", "apply", "authorization"), "isolated"),
            (("sourceAuthorityRollbackUnchanged",), 1),
            (("sameDirectory",), False),
            (("extra",), "discard"),
        ):
            row = json.loads(encoded(valid))
            cursor = row
            for key in path[:-1]:
                cursor = cursor[key]
            cursor[path[-1]] = value
            self.assertFalse(observe(row)["passed"])

    def test_only_bounded_diagnostics_on_failure(self):
        failed = dict(stage="restart.departed", error="AssertionError", line=143)
        self.assertEqual(observe(failed, 1), dict(failed, passed=False, exit=1))
        for result in (
            observe(failed | {"extra": "discard"}, 1),
            observe(failed | {"stage": "discard"}, 1),
            observe(failed | {"error": "discard"}, 1),
            observe(failed | {"line": True}, 1),
            observe(lab.expected(), 1),
            observe(lab.expected(), 0, b"discard"),
            observe(lab.expected(), 124),
        ):
            self.assertFalse(result["passed"])
            self.assertEqual(result["stage"], "runner")
            self.assertNotIn("discard", str(result))

    def test_001_builds_and_two_completed_reports(self):
        root = Path(__file__).resolve().parents[1]
        folder = root / "docs/acceptance/001"
        bundle = json.loads((folder / "reconcile-state.json").read_text())
        matrix = json.loads((folder / "matrix.json").read_text())
        pins = json.loads((root / "integration/batches/001.json").read_text())
        self.assertEqual(set(bundle), {"trials", "report"})
        report = bundle["report"]
        self.assertEqual(lab.BATCH, matrix["batch"])
        self.assertEqual(lab.MAIN, pins["main"])
        self.assertEqual(lab.RUST, pins["feature/rust-rc-backend"])
        proofs = {g: {k: matrix["groups"][g][k] for k in ("binarySha256", "run")} for g in "ACD"}
        expected = dict(
            batch=lab.BATCH,
            source=lab.MAIN,
            rust=lab.RUST,
            programs=proofs,
            driver=hashlib.sha256(Path(lab.__file__).read_bytes()).hexdigest(),
            results={g: observe(lab.expected()) for g in "CD"},
        )
        self.assertEqual(encoded(report), encoded(expected))
        digest = hashlib.sha256(encoded(report, indent=2)).hexdigest()
        self.assertEqual(set(bundle["trials"]), {"first", "repeat"})
        times = []
        for name in ("first", "repeat"):
            trial = bundle["trials"][name]
            self.assertEqual(set(trial), {"completedUtc", "sha256"})
            self.assertEqual(trial["sha256"], digest)
            stamp = datetime.fromisoformat(trial["completedUtc"])
            self.assertEqual(stamp.utcoffset(), timedelta(0))
            times.append(stamp)
        self.assertLess(*times)


if __name__ == "__main__":
    unittest.main()
