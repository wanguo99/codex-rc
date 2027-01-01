"""Run with PYTHONPATH=backend:scripts. Only synthetic fixture data is used."""

import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from rust_diff import ORDER, private_environment, verify


class DifferentialTests(unittest.TestCase):
    def test_no_inherited_profile(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            external = {
                "HOME": "old",
                "CODEX_HOME": "old",
                "CODEX_RC_CONFIG_DIR": "old",
                "CODEX_RC_CENTRAL_DIR": "old",
                "SSH_AUTH_SOCK": "old",
                "HTTPS_PROXY": "old",
            }
            with patch.dict(os.environ, external):
                with private_environment(root):
                    for name in external:
                        if name in ("HOME", "CODEX_HOME"):
                            self.assertEqual(Path(os.environ[name]).parent, root)
                        else:
                            self.assertNotIn(name, os.environ)
                self.assertEqual(os.environ["HOME"], "old")

    def setUp(self):
        self.report = {
            "auth": {"rotated": True, "stale": 401},
            "E02": ["targets.changed", "workbench.pong"],
            "anonymous": {"count": 114, "deviations": {ORDER: 405}},
            "H016": {
                "before": 0,
                "after": 0,
                "status": 422,
                "feedback": "rejected",
                "workspace": True,
                "wss": True,
                "fullSettings": True,
                "writes": 1,
            },
            "H114": {
                "single": {"status": 405, "revisionDelta": [0]},
                "cross": {"status": 405, "revisionDelta": [0, 0]},
            },
            "restart": {"admin": True, "appearanceRevision": 0},
            "database": {"schema": 25, "users": 1, "operations": 0, "orderRevision": 0, "auditedLogins": 2},
            "native": [
                {"socket": True, "responses": 0, "calls": {"thread/list": 1, "account/read": 1}}
                for _ in range(2)
            ],
        }

    def test_known_gaps_stay_visible(self):
        failures, gaps = verify(self.report, True)
        self.assertFalse(failures)
        self.assertEqual(set(gaps), {"H016", "H114.anonymous", "H114.single", "H114.cross"})
        self.assertTrue(verify(self.report, False)[0])

    def test_rotation_counted_as_login_is_a_regression(self):
        self.report["database"]["auditedLogins"] = 3
        self.assertIn("database.loginAudit", verify(self.report, True)[0])

    def test_regressions_are_independent(self):
        self.report["H114"]["cross"]["revisionDelta"] = [1, 0]
        self.report["H016"]["after"] = 1
        self.report["native"][0]["calls"]["turn/start"] = 1
        self.report["database"]["operations"] = 1
        self.report["anonymous"]["deviations"]["GET /api/v2/targets"] = 200
        failures, _ = verify(self.report, True)
        self.assertTrue(
            {"H114.cross", "H016.result", "native.sideEffect", "database.state", "anonymous.status"}
            <= set(failures)
        )

    def test_positive_path_retires_gaps(self):
        self.report["anonymous"]["deviations"].clear()
        self.report["H016"].update(status=200, feedback="saved", after=1)
        self.report["restart"]["appearanceRevision"] = 1
        self.report["H114"] = {
            "single": {"status": 200, "revisionDelta": [1]},
            "cross": {"status": 200, "revisionDelta": [1, 1]},
        }
        self.report["database"].update(orderRevision=3, auditedLogins=2)
        for candidate in (True, False):
            self.assertEqual(verify(self.report, candidate), ([], []))
