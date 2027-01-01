"""An awaited failure must never become evidence, even when a test catches it."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest import TestCase, main


class ObserveAsyncTests(TestCase):
    def test_success_only_and_original_locations(self):
        observer = Path(__file__).with_name("observe-async.mjs").resolve()
        with tempfile.TemporaryDirectory() as folder:
            lab = Path(folder)
            env = dict(os.environ, RC_INVENTORY_LAB=folder, RC_ASSERT_DIR=folder, RC_INVENTORY_OBSERVE="0")
            for prefix in ("tests", "run/frontend/tests", "other"):
                script = lab / prefix / "fixture.mjs"
                script.parent.mkdir(parents=True)
                script.write_text(
                    "import assert from 'node:assert/strict'\n"
                    "await assert.rejects(Promise.reject(new Error('sample')), /sample/)\n"
                    "await assert.doesNotReject(Promise.resolve(17))\n"
                    "let caught = 0\n"
                    "try { await assert.rejects(Promise.resolve(17)) } catch { caught++ }\n"
                    "try { await assert.doesNotReject(Promise.reject(new Error())) } catch { caught++ }\n"
                    "assert.equal(caught, 2)\n"
                )
                subprocess.run(["node", "--import", observer, script], env=env, check=True)
            rows = (lab / "assertions.jsonl").read_text().splitlines()
            self.assertEqual(
                [json.loads(line) for line in rows],
                [
                    {f"{folder}/fixture.mjs:2": 1, f"{folder}/fixture.mjs:3": 1}
                    for folder in ("docs/web-feature-inventory/tests", "frontend/tests")
                ],
            )


if __name__ == "__main__":
    main()
