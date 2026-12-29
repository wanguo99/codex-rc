"""Negative checks for source, retention and package provenance."""

from copy import deepcopy
import unittest

from original_release import LOCKS, contents, original_inputs, portable


class OriginalRelease(unittest.TestCase):
    def setUp(self):
        self.stamp = dict(
            format=1,
            commit="next",
            previousCommit="prior",
            currentIndexSha256="a" * 64,
            previousIndexSha256="b" * 64,
            assetHistory=[["font.woff2", "prior.js"]],
            retained=[dict(name="prior.js", sha256="a")],
            shared=[dict(name="font.woff2", sha256="b")],
        )
        self.files = {"assets/current.js": "c", "assets/font.woff2": "b", "sw.js": "s"}
        self.bundle = dict(
            pythonModules=["codex_rc.__main__"],
            native=[],
            webCode={"web/assets/current.js": "c", "web/assets/prior.js": "a", "web/sw.js": "s"},
            fonts={"web/assets/font.woff2": "b"},
        )

    def test_refuse_wrong_backend_version_or_build_profile(self):
        data = dict(run="20261230T010000Z-" + "0" * 32, profile="config-rust-backend-rust-frontend")
        selected = {name: dict(commit="next", path=name) for name in ("backend", "frontend")}
        files = {k: ["a" * 64, False] for k in (*LOCKS, "devtool", "docs/events-v2.json", "docs/api-v2.json")}
        with self.assertRaisesRegex(ValueError, "Original sources"):
            original_inputs(data, "next", selected | {"rust-backend": {}}, files)
        with self.assertRaisesRegex(ValueError, "profile"):
            original_inputs(data | {"commit": "next"}, "next", selected, files)
        selected["frontend"]["commit"] = "earlier"
        with self.assertRaisesRegex(ValueError, "Original sources"):
            original_inputs(data, "next", selected, files)

    def test_reject_missing_history_or_changed_version(self):
        self.assertEqual(portable(self.stamp, "prior", "next", "a" * 64), 1)
        for bad in (
            dict(commit="other"),
            dict(retained=[]),
            dict(assetHistory=[]),
            dict(previousIndexSha256="a" * 64),
        ):
            with self.assertRaises(ValueError):
                portable(self.stamp | bad, "prior", "next", "a" * 64)

    def test_assets_are_exactly_current_and_preserved_versions(self):
        self.assertEqual(contents(self.stamp, self.bundle, self.files)["code"], 3)
        for key in ("web/assets/unselected.js", "web/assets/current.js", "web/assets/prior.js"):
            changed = deepcopy(self.bundle)
            changed["webCode"][key] = "substitute"
            with self.assertRaises(ValueError):
                contents(self.stamp, changed, self.files)
        with self.assertRaisesRegex(ValueError, "Retention"):
            contents(self.stamp, self.bundle, self.files | {"assets/prior.js": "a"})
        with self.assertRaisesRegex(ValueError, "Python"):
            contents(self.stamp, self.bundle | {"pythonModules": []}, self.files)


if __name__ == "__main__":
    unittest.main()
