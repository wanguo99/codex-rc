"""Run the generated historical workspace mount against old and current adapter shapes."""

from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fixtures
from fixtures import adapt, fixture_ports


class WorkspaceAdapter(unittest.TestCase):
    def test_rebuild_only_known_generators_without_loading_candidate_code(self):
        with TemporaryDirectory() as folder:
            lab = Path(folder)
            frontend = lab / "frontend"
            file = lab / "scripts/frontend_acceptance/fixtures.py"
            file.parent.mkdir(parents=True)
            file.write_bytes(Path(fixtures.__file__).read_bytes())
            self.assertEqual(fixture_ports(frontend), {})
            (lab / "fe13-source.json").touch()
            self.assertEqual(fixture_ports(frontend), {"drag_lifetime": True, "interaction_preview": True})
            file.write_text("raise RuntimeError('must not execute')\n")
            with patch.object(fixtures, "PREVIEWLESS_FIXTURES", sha256(file.read_bytes()).hexdigest()):
                self.assertEqual(fixture_ports(frontend), {"drag_lifetime": True})
                with patch.object(fixtures, "EARLY_FIXTURES", sha256(b"early").hexdigest()):
                    file.write_bytes(b"early")
                    self.assertEqual(fixture_ports(frontend), {})
                file.write_text("other()")
                with self.assertRaisesRegex(ValueError, "historical workspace adapter"):
                    fixture_ports(frontend)

    def test_optional_preview_is_bound_only_when_available_and_never_overwrites_a_fixture(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / "run/frontend/src"
            api = src / "adapters/v2/workspace.ts"
            api.parent.mkdir(parents=True)
            (src / "SessionRow.vue").write_text("")
            (root / "tools").mkdir()
            tests = root / "tests"
            tests.mkdir()
            harness = tests / "harness.mjs"
            for fe13, present, exposed, legacy in (
                (True, False, False, False),
                (True, True, False, False),
                (False, True, True, False),
                (True, True, True, True),
                (True, True, True, False),
            ):
                with self.subTest(fe13=fe13, present=present, exposed=exposed, legacy=legacy):
                    api.write_text("readInteractionPreview = readInteractionPreview" if present else "")
                    harness.write_text(
                        "permissions: ['clipboard-read', 'clipboard-write'],\nwindow.props=Vue.reactive(props)"
                    )
                    adapt(tests, drag_lifetime=fe13, interaction_preview=fe13 and not legacy)
                    self.assertEqual(len(harness.read_text().splitlines()), 2)
                    mount = (
                        harness.read_text().splitlines()[1].removesuffix("window.props=Vue.reactive(props)")
                    )
                    mount = mount.replace('await import("/src/adapters/v2/workspace.ts")', "ports")
                    preview = "readInteractionPreview() { return this }" if exposed else ""
                    code = """
                        import assert from 'node:assert/strict'
                        class ApiV2Adapter {
                            constructor() {
                                return new Proxy(this, {get: (obj, key) =>
                                    key === 'readInteractionPreview' ? obj[key] : () => {} })
                            }
                            PREVIEW
                        }
                        const ports = { ApiV2Adapter }
                        async function run(path, adapter) {
                            const props = {adapter}
                            MOUNT
                            return adapter
                        }
                        const name = 'workspace/SessionWorkspace.vue'
                        const original = () => 42
                        const override = await run(name, {readInteractionPreview: original})
                        assert.equal(override.readInteractionPreview, original)
                        const missing = await run(name, {})
                        assert.equal(typeof missing.readInteractions, 'function')
                        if (EXPECTED) assert.ok(missing.readInteractionPreview() instanceof ApiV2Adapter)
                        else assert.ok(!('readInteractionPreview' in missing))
                        assert.deepEqual(await run('other.vue', {}), {})
                    """
                    code = code.replace("PREVIEW", preview).replace("MOUNT", mount)
                    code = code.replace("EXPECTED", str(fe13 and exposed and not legacy).lower())
                    subprocess.run(["node", "--input-type=module"], input=code, text=True, check=True)
