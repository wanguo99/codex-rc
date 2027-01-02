"""Cross-check the offline Rust download, inspect and prepare path.

In a private network-none builder use the updates::download test filter with
--locked --message-format=json-render-diagnostics. Set RUST_RELEASE_TEST_BIN
to the test artifact's executable under the private TMPDIR. Run with Python -B.
The simulated transport never connects to a network or opens a listening port.
"""

import json
import subprocess
import unittest

import test_rust_release_verify as verify


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Also checks for an offline non-root builder and a private test binary.
        verify.VerificationTests.setUpClass()
        cls.driver = verify.VerificationTests.driver

    def exercise(self, version):
        fixture = verify.VerificationTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.bundle(tagged=True, version=version)
        root = fixture.root
        env = {key: str(root) for key in ("TMPDIR", "TEMP", "TMP", "HOME", "XDG_CACHE_HOME")}
        prior = fixture.f.previous.read_bytes()
        original = {p.name: p.read_bytes() for p in fixture.out.iterdir()}
        result = subprocess.run(
            [
                self.driver,
                "--exact",
                "updates::download::tests::signer_download_interop",
                "--ignored",
                "--nocapture",
                "--test-threads=1",
            ],
            input=json.dumps(fixture.options).encode(),
            env=env,
            cwd=root,
            timeout=30,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors="replace"))
        self.assertIn(b"download fixture prepared", result.stdout)
        self.assertEqual(fixture.marker.read_bytes(), b"x")
        self.assertEqual(fixture.f.previous.read_bytes(), prior)
        self.assertEqual({p.name: p.read_bytes() for p in fixture.out.iterdir()}, original)
        self.assertEqual(
            {p.name for p in fixture.f.previous.parent.iterdir()},
            {"codex-rc", "package-info.json", "build-evidence.json"},
        )

    def test_hypothetical_stable(self):
        self.exercise("1.2.3")

    def test_hypothetical_preview(self):
        self.exercise("1.2.3-rc.1")


if __name__ == "__main__":
    unittest.main()
