import io
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

verify = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-release-source.py"))[
    "verify"
]


class SourceDeliveryTests(unittest.TestCase):
    def test_exact_tree_required_without_extracting(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=repo).decode().strip()

            git("init", "-q")
            script = repo / "build"
            script.write_bytes(b"build")
            git("add", "--chmod=+x", "build")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
            commit = git("rev-parse", "HEAD")
            archive = repo / "source.tar.gz"
            valid = ("build", b"build", 0o755)

            def check(*files):
                with tarfile.open(archive, "w:gz") as package:
                    for name, data, mode in files:
                        item = tarfile.TarInfo(f"codex-rc-{commit}/{name}")
                        item.size = len(data)
                        item.mode = mode
                        package.addfile(item, io.BytesIO(data))
                return verify(archive, commit, repo)

            self.assertEqual(check(valid), 1)
            for case in [
                (),
                (valid, valid),
                (("build", b"other", 0o755),),
                (("build", b"build", 0o644),),
                (("../outside", b"build", 0o755),),
            ]:
                with self.subTest(case=case), self.assertRaises(ValueError):
                    check(*case)
