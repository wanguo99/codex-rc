import unittest
from pathlib import Path
from codex_rc.sessions import SessionManager, ThreadState, Pending, Conflict

ORIGIN = "https://localhost:6201"
SECRET = "synthetic-password-only-not-real"
HEADERS = {"Origin": ORIGIN}


class SafetyStateTests(unittest.TestCase):
    def test_incomplete_approval_denies_allow(self):
        p = Pending(
            "fixture",
            1,
            "item/commandExecution/requestApproval",
            {
                "command": "x" * (256 * 1024 + 1),
                "cwd": "/workspace/test",
                "availableDecisions": ["accept", "decline"],
            },
        )
        self.assertTrue(p.public()["contextIncomplete"])
        self.assertEqual(p.public()["options"], ["decline"])
        with self.assertRaises(Conflict):
            p.response("accept", None)

    def test_account_change_invalidates_state(self):
        m = SessionManager(Path("/unused"))
        m.states["fixture"] = ThreadState("fixture", {"id": "fixture", "status": {"type": "idle"}})
        epoch = m.epoch
        m.event({"method": "account/updated", "params": {}}, 1)
        self.assertNotEqual(epoch, m.epoch)
        self.assertEqual(m.state()["threads"], [])
