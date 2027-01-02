"""Check the recovery selectors and synthetic transitions. No products, sockets or user data."""

from contextlib import redirect_stdout
from datetime import datetime, timedelta
import hashlib
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import reconcile_state as lab
from batch import BE, ROOT
from offline_checks import driver_bytes, reviewed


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
    def test_both_candidates_use_the_selected_original_and_preserve_a_failed_restart(self):
        for number in ("001", "007"):
            pins, matrix = reviewed(number)
            groups = matrix["groups"]
            proofs = {g: {k: groups[g][k] for k in ("binarySha256", "run")} for g in "ACD"}
            folder = ROOT / "docs/acceptance" / number
            with self.subTest(number=number), TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
                output = Path(tmp).resolve() / "fresh"
                scratch = output / "lab"
                programs = {k: Path(k) for k in "ACD"}
                success = observe(lab.expected())
                failure = observe(dict(stage="restart.departed", error="AssertionError", line=143), 1)
                driver = driver_bytes(number, "reconcile_state.py")
                fake = {value: proofs[k]["binarySha256"] for k, value in programs.items()}
                with (
                    patch("offline_checks.builds", return_value=(programs, proofs)) as builds,
                    patch("prepare_matrix.extract") as extract,
                    patch("offline_checks.check_fixtures") as fixtures,
                    patch.object(lab, "isolated_run", side_effect=[failure, success]) as run,
                    patch(
                        "scripts.build.common.digest",
                        side_effect=lambda p: (
                            fake[p] if p in fake else hashlib.sha256(p.read_bytes()).hexdigest()
                        ),
                    ),
                    patch.object(lab.sys, "base_prefix", "offline-unit-test"),
                    patch.object(lab.sys, "platform", "linux"),
                    patch.object(lab.os, "geteuid", return_value=1000),
                ):
                    # The extraction mock only creates the host scratch directory.
                    extract.side_effect = lambda root, rev, dest, files: dest.mkdir(exist_ok=True)
                    args = () if number == "001" else (number,)
                    self.assertEqual(lab.run(folder, output, *args), 1)
                builds.assert_called_once_with(folder, pins, matrix, "ACD")
                fixtures.assert_called_once_with(scratch)
                self.assertEqual(
                    extract.call_args_list,
                    [
                        call(ROOT, pins["main"], scratch, ("backend", "tests", "docs/product-inventory")),
                        call(ROOT, pins[BE], scratch, ("scripts",)),
                    ],
                )
                self.assertEqual(
                    run.call_args_list, [call(output, scratch, programs["A"], programs[g]) for g in "CD"]
                )
                self.assertEqual((scratch / "reconcile_state.py").read_bytes(), driver)
                report = json.loads((output / "report.json").read_bytes())
                self.assertEqual(
                    report,
                    dict(
                        batch=matrix["batch"],
                        source=pins["main"],
                        rust=pins[BE],
                        programs=proofs,
                        driver=hashlib.sha256(driver).hexdigest(),
                        results={"C": failure, "D": success},
                    ),
                )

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

    def test_builds_and_two_completed_reports(self):
        for number in ("001", "007"):
            with self.subTest(batch=number):
                self.check_reports(number)

    def check_reports(self, number):
        from offline_checks import reviewed

        root = Path(__file__).resolve().parents[1]
        folder = root / "docs/acceptance" / number
        bundle = json.loads((folder / "reconcile-state.json").read_text())
        pins, matrix = reviewed(number)
        self.assertEqual(set(bundle), {"trials", "report"})
        report = bundle["report"]
        if number == "001":
            self.assertEqual(lab.BATCH, matrix["batch"])
            self.assertEqual(lab.MAIN, pins["main"])
            self.assertEqual(lab.RUST, pins["feature/rust-rc-backend"])
        proofs = {g: {k: matrix["groups"][g][k] for k in ("binarySha256", "run")} for g in "ACD"}
        expected = dict(
            batch=matrix["batch"],
            source=pins["main"],
            rust=pins["feature/rust-rc-backend"],
            programs=proofs,
            driver=hashlib.sha256(driver_bytes(number, "reconcile_state.py")).hexdigest(),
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
