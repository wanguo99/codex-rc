"""The Linux build must never accept an unverified cached SQLite archive."""

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "sqlite_builder", Path(__file__).resolve().parents[1] / "scripts/build-portable-sqlite.py"
)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class SQLiteBuildCacheTests(unittest.TestCase):
    def test_valid_cache_avoids_network_and_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(builder, "urlopen") as network:
            cache = Path(temp)
            archive = cache / (builder.ARCHIVE + ".zip")
            content = b"synthetic pinned archive"
            archive.write_bytes(content)
            with patch.object(builder, "SHA3_256", hashlib.sha3_256(content).hexdigest()):
                self.assertEqual(builder.verified_source(cache), content)
                archive.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "pinned digest"):
                    builder.verified_source(cache)
            network.assert_not_called()
