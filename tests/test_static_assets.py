import unittest
from codex_rc.static_assets import FINGERPRINTED, accepted_encodings


class StaticAssetsTests(unittest.TestCase):
    def test_lazy_dependency_names(self):
        for name in ("WorkspaceModal.vue_setup-abcdefgh.js", "runtime-dom.esm-bundler-abcdefgh.js"):
            self.assertTrue(FINGERPRINTED.fullmatch(name))
        for name in (".hidden-abcdefgh.js", "../asset-abcdefgh.js", "unhashed.js", "data-abcdefgh.json"):
            self.assertFalse(FINGERPRINTED.fullmatch(name))

    def test_static_encoding_preferences_respect_quality(self):
        self.assertEqual(accepted_encodings("gzip;q=0.8, br;q=0.4"), ["gzip", "br"])
        self.assertEqual(accepted_encodings("br;q=0, *;q=0.5"), ["gzip"])
        self.assertEqual(accepted_encodings("gzip;q=invalid, identity"), [])
