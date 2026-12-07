import unittest
from codex_rc.static_assets import accepted_encodings


class StaticAssetsTests(unittest.TestCase):
    def test_static_encoding_preferences_respect_quality(self):
        self.assertEqual(accepted_encodings("gzip;q=0.8, br;q=0.4"), ["gzip", "br"])
        self.assertEqual(accepted_encodings("br;q=0, *;q=0.5"), ["gzip"])
        self.assertEqual(accepted_encodings("gzip;q=invalid, identity"), [])
