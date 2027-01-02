from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from native_results import cargo


class Interleaving(unittest.TestCase):
    def test_separate_ok_is_required_and_ambiguous_output_is_rejected(self):
        header = "config-python-rust revision dirty attempt\n"
        ignored = ("python_reference", "signer_download_interop", "installed_probe", "signer_interop")
        footer = "".join(f"test probe::{n} ... ignored, extra\n" for n in ignored)
        footer += (
            "test result: ok. 1 passed; 0 failed; 4 ignored; 0 measured; 0 filtered out; finished in 1.0s\n"
        )
        prefix = "test a::b ... "
        line = prefix + "Slow preference GET queue_ms=0 account_ms=2000 total_ms=2000\nok\n"
        with TemporaryDirectory() as d:
            log = Path(d) / "cargo.log"

            def verify(body):
                log.write_text(header + body + footer)
                return cargo(log, dict(profile="config-python-rust", run="attempt"), "revision")

            direct = verify(prefix + "ok\n")
            merged = verify(line)
            self.assertEqual(direct["passedNamesSha256"], merged["passedNamesSha256"])
            self.assertEqual(merged["interleavedSlowRead"], ["a::b"])
            self.assertNotEqual(merged["log"], direct["log"])
            for body in (
                line.replace("ok\n", ""),
                line.replace("ok\n", "FAILED\n"),
                line.replace("total_ms=2000", "total_ms=2001"),
                line + prefix + "ok\n",
                line.replace("ok\n", "unrelated\nok\n"),
                line.replace("Slow preference", "Other"),
            ):
                with self.assertRaises(ValueError):
                    verify(body)
