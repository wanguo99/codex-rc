"""Offline checks for the A upload fixture. No product, listener or browser is started."""

from asyncio import create_task, wait_for
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import ROOT
import upload_switch as lab
import upload_switch_probe as probe


class UploadReceipt(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            engine="chromium",
            browserVersion=lab.VERSIONS["chromium"],
            backend="python",
            checks=[dict(id=k) for k in lab.CHECKS],
            **lab.SERVED,
        )
        self.facts = dict(**lab.EXPECTED, resumes=2, release="send-returned")

    def decode(self, *facts, code=0):
        data = json.dumps(self.row) + "\n" + "\n".join("UPLOAD " + json.dumps(row) for row in facts)
        return lab.receipts(data, code, "chromium", 221, None)

    def test_published_a_web_and_observed_release_outcomes(self):
        for n in ("001", "007"):
            record = json.loads((ROOT / f"docs/acceptance/{n}/completion.json").read_bytes())
            self.assertEqual(record["served"], lab.SERVED)
        self.assertEqual(len(probe.CONTENT), lab.EXPECTED["originalBytes"])
        for release in ("send-returned", "send-error"):
            fact = self.facts | {"release": release}
            result = self.decode(fact)
            self.assertTrue(result["passed"] and result["assets"])
            self.assertEqual(result["upload"], fact)
            self.assertEqual(result["checks"], lab.CHECKS)

    def test_missing_extra_or_mismatched_proof(self):
        with self.assertRaises(ValueError):
            self.decode()
        with self.assertRaises(ValueError):
            self.decode(self.facts, self.facts)
        for fact in (
            {"status": 409},
            {"posts": 2},
            {"originalBytes": 0},
            {"secondFiles": 1},
            {"starts": 1},
            {"steers": 1},
            {"interrupts": 1},
            {"answers": False},
            {"resumes": -1},
            {"release": "pending"},
            {"extra": 0},
        ):
            with self.subTest(fact=fact), self.assertRaises(ValueError):
                self.decode(self.facts | fact)
        self.row["manifestSha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.decode(self.facts)

    def test_failure_keeps_checked_prefix_without_claiming_disk_verification(self):
        self.row["checks"].pop()
        with self.assertRaises(ValueError):
            self.decode(self.facts)
        self.row.update(failed="FE3.account.scope", kind="assertion", line=22)
        self.row["boundary"] = dict(blocked=0, errors=1, categories=["resize"], private="omitted")
        result = self.decode(code=1)
        self.assertFalse(result["passed"])
        self.assertEqual(result["checks"], lab.CHECKS[:-1])
        self.assertNotIn("upload", result)
        self.assertEqual(result["failure"], "FE3.account.scope")
        self.assertEqual(result["boundary"], dict(blocked=0, errors={"resize": 1}))
        self.assertNotIn("omitted", json.dumps(result))

    def test_both_directories_and_partial_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            second = root / "workspace/example"
            second.mkdir(parents=True)
            saved = root / "workspace" / probe.FIRST
            saved.write_bytes(probe.CONTENT)
            self.assertEqual(probe.check_files(root), len(probe.CONTENT))
            for path in (second / probe.FIRST, saved.parent / "next.bin", saved.parent / ".upload.part"):
                path.write_bytes(probe.CONTENT)
                with self.subTest(path=path.name), self.assertRaises(AssertionError):
                    probe.check_files(root)
                path.unlink()
            saved.write_bytes(b"X" * len(probe.CONTENT))
            with self.assertRaises(AssertionError):
                probe.check_files(root)


class PendingResponse(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.gate = probe.ReceiptGate("initial")
        self.scope = dict(
            type="http", method="POST", path="/api/v2/targets/one/threads/initial/project-files"
        )
        content = json.dumps({"name": probe.FIRST, "size": len(probe.CONTENT)}).encode()
        self.messages = [
            {"type": "http.response.start", "status": 201},
            {"type": "http.response.body", "body": content[:6], "more_body": True},
            {"type": "http.response.body", "body": content[6:]},
        ]
        self.sent = []

    async def app(self, scope, receive, send):
        for message in self.messages:
            await send(message)

    async def send(self, message):
        self.sent.append(message)

    async def test_hold_without_rewriting_or_retrying(self):
        run = self.gate.wrap(self.app)
        task = create_task(run(self.scope, None, self.send))
        await wait_for(self.gate.ready.wait(), 1)
        self.assertFalse(self.sent or self.gate.finished.is_set())
        self.assertEqual(self.gate.status, 201)
        self.gate.release.set()
        await wait_for(task, 1)
        self.assertTrue(self.gate.finished.is_set())
        self.assertEqual(self.gate.outcome, "send-returned")
        self.assertEqual(self.sent, self.messages)
        with self.assertRaises(AssertionError):
            await run(self.scope, None, self.send)
        self.assertEqual(self.sent, self.messages)

    async def test_client_already_gone(self):
        async def closed(message):
            self.sent.append(message)
            raise BrokenPipeError

        self.gate.release.set()
        await self.gate.wrap(self.app)(self.scope, None, closed)
        self.assertEqual(self.sent, self.messages[:1])
        self.assertEqual(self.gate.outcome, "send-error")
        self.assertTrue(self.gate.finished.is_set())

    async def test_other_requests_are_unheld_and_wrong_receipt_rejected(self):
        run = self.gate.wrap(self.app)
        await run(self.scope | {"method": "GET"}, None, self.send)
        self.assertEqual(self.sent, self.messages)
        self.assertEqual(self.gate.posts, 0)
        self.messages[0]["status"] = 409
        with self.assertRaises(AssertionError):
            await run(self.scope, None, self.send)
        self.assertFalse(self.gate.ready.is_set())


if __name__ == "__main__":
    unittest.main()
