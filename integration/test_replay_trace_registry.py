"""Only reviewed page factories may enter the browser transport ledger."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import ROOT, FE, git, read_pins
from candidate_controls import bound
import replay_trace as trace
from scripts.build.common import digest


class RegistryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.src = Path(temporary.name)
        self.path = self.src / "scripts/frontend_acceptance/registry_fixture.mjs"
        self.path.parent.mkdir(parents=True)
        self.routes = self.src / "web.jsonl"
        self.routes.write_text('{"id":"H027","transport":["GET /api/v2/auth/session"]}\n')
        self.fixtures = {}
        for batch in ("017", "018", "019"):
            pin = read_pins(ROOT / f"integration/batches/{batch}.json")[FE]
            self.fixtures[batch] = git(
                ROOT, "show", pin + ":scripts/frontend_acceptance/registry_fixture.mjs"
            )

    def test_prior_and_current_fixture_receive_same_observer(self):
        self.assertEqual(self.fixtures["017"], self.fixtures["018"])
        self.assertTrue(self.fixtures["019"].startswith(self.fixtures["018"]))
        for batch in ("018", "019"):
            with self.subTest(batch=batch), TemporaryDirectory() as tmp:
                src = Path(tmp)
                page = src / self.path.relative_to(self.src)
                page.parent.mkdir(parents=True)
                page.write_bytes(self.fixtures[batch])
                self.assertEqual(digest(page), trace.REGISTRY_019 if batch == "019" else trace.REGISTRY)
                self.assertTrue(trace.install(src, self.routes))
                self.assertEqual(page.read_text().count("watch(page, origin)"), 1)
                self.assertIn("!permit(req)", page.read_text())
                self.assertEqual("recordAccountDeadline" in page.read_text(), batch == "019")

    def test_unknown_fixture_fails_before_any_instrumentation(self):
        self.path.write_bytes(self.fixtures["019"] + b"\n")
        with self.assertRaisesRegex(ValueError, "Unreviewed browser fixture"):
            trace.install(self.src, self.routes)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_specialized_binding_remains_exact(self):
        install = bound(trace.install, REGISTRY=trace.REPORT_EXPORT)
        self.path.write_bytes(self.fixtures["019"])
        with self.assertRaises(ValueError):
            install(self.src, self.routes)
        self.path.write_bytes(self.fixtures["017"] + b"\nexport { report }\n")
        self.assertEqual(digest(self.path), trace.REPORT_EXPORT)
        self.assertTrue(install(self.src, self.routes))


class HeldResponseTests(unittest.TestCase):
    def test_login_helper_must_be_the_reviewed_copy(self):
        pin = read_pins(ROOT / "integration/batches/024.json")[FE]
        with TemporaryDirectory() as path:
            src = Path(path)
            folder = src / "scripts/frontend_acceptance"
            folder.mkdir(parents=True)
            contracts = src / "web.jsonl"
            contracts.write_text('{"id":"H027","transport":["GET /api/v2/auth/session"]}\n')
            for name in ("registry_fixture.mjs", "held_response.mjs"):
                (folder / name).write_bytes(git(ROOT, "show", pin + ":scripts/frontend_acceptance/" + name))
            install = bound(trace.install, REGISTRY=trace.REGISTRY_024)
            helper = folder / "held_response.mjs"
            original = helper.read_bytes()
            helper.write_bytes(original + b"\n")
            with self.assertRaisesRegex(ValueError, "login response"):
                install(src, contracts)
            helper.write_bytes(original)
            with self.assertRaisesRegex(ValueError, "Unreviewed browser fixture"):
                trace.install(src, contracts)
            self.assertTrue(install(src, contracts))


if __name__ == "__main__":
    unittest.main()
