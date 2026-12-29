"""Offline Linux interop with the filtered Rust test binary.

In the private network-none builder, run the updates::release test filter
with --locked --message-format=json-render-diagnostics. Set RUST_RELEASE_TEST_BIN
to the test artifact's executable in that stream and run this file with
Python -B. All fixtures are synthetic.
The production verifier has no Python dependency.
"""

import gzip
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import unittest
from unittest.mock import patch

import rust_linux_candidate as assembler
import rust_release_sign as release
import test_rust_release_sign as fixtures


DRIVER = "updates::release::tests::signer_interop"
PROGRAM = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
int main(int argc, char **argv) {
    char cwd[4096];
    if (argc != 2 || strcmp(argv[1], "--package-info") || !getcwd(cwd, sizeof(cwd))) return 11;
    const char *private[] = {"TMPDIR", "TEMP", "TMP", "HOME", "XDG_CACHE_HOME"};
    for (int i = 0; i < 5; i++) {
        const char *value = getenv(private[i]);
        if (!value || strcmp(value, cwd)) return 12;
    }
    if (getenv("PATH") || getenv("RUST_RELEASE_TEST_BIN")) return 13;
    FILE *receipt = fopen("../../probed", "a");
    if (!receipt) return 14;
    fputc('x', receipt);
    fclose(receipt);
    BODY
}
"""


class VerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = assembler.offline()
        cls.driver = Path(os.environ["RUST_RELEASE_TEST_BIN"]).resolve(strict=True)
        if not cls.driver.is_relative_to(tmp) or not cls.driver.name.startswith(("codex_rc-", "codex-rc-")):
            raise ValueError("Expected the isolated Rust test executable")

    def setUp(self):
        self.f = fixtures.SigningTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.f.previous.parent.chmod(0o700)
        self.f.previous.chmod(0o700)
        self.root = self.f.root
        self.marker = self.root / "probed"
        self.out = self.f.out
        self.archive = self.out / release.ARCHIVE
        self.manifest = self.out / release.MANIFEST
        self.signature = self.out / release.SIGNATURE

    def bundle(self, *, tagged=False, version=fixtures.VERSION, info=None, body=None, prior="1.2.2"):
        self.f.prior(prior)
        report = self.f.package(fixtures.NEW, version, "update") | (info or {})
        data = json.dumps(fixtures.raw(report).decode("ascii"))
        body = (body or "fputs(REPORT, stdout); return 0;").replace("REPORT", data)
        executable = self.root / "probe"
        subprocess.run(
            ["/usr/bin/cc", "-fPIE", "-pie", "-x", "c", "-", "-o", executable],
            input=PROGRAM.replace("BODY", body).encode(),
            check=True,
            timeout=15,
        )
        with patch.object(fixtures, "PROGRAM", executable.read_bytes()):
            self.f.build(version, info=info)
        stage = self.root / "assembled"
        stage.mkdir(mode=0o700)
        binary = self.f.candidate / "codex-rc"
        checks = {name: fixtures.sha(data) for name, data in self.f.members.items()}
        assembler.write_archive(stage, binary, self.f.members)
        assembler.verify(stage, binary, self.f.members, checks)
        args = self.f.source_export(version) if tagged else {"version": version}
        self.f.sign(archive_dir=stage, **args)
        self.f.verify(**args)
        self.options = dict(
            commit=fixtures.OLD,
            channel="preview" if "-rc" in version else "stable",
            current=json.loads(self.f.previous.with_name("package-info.json").read_bytes()),
            key=list(self.f.signer.public_key().public_bytes_raw()),
            source="github" if tagged else "local",
            target=version if tagged else fixtures.NEW,
            after="none",
        )

    def check(self, *, inspect=True, prepare=True, probed=None, **changes):
        if probed is None:
            probed = prepare
        self.marker.unlink(missing_ok=True)
        options = dict(
            self.options, hash=fixtures.sha(self.manifest.read_bytes()), inspect=inspect, prepare=prepare
        )
        env = {name: str(self.root) for name in ("TMPDIR", "TMP", "TEMP", "HOME", "XDG_CACHE_HOME")}
        before = self.f.previous.read_bytes()
        result = subprocess.run(
            [self.driver, "--exact", DRIVER, "--ignored", "--nocapture", "--test-threads=1"],
            input=fixtures.raw(options | changes),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env | {"RUST_RELEASE_TEST_BIN": str(self.driver), "PATH": "/usr/bin"},
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors="replace"))
        self.assertIn(b"fixture prepared" if prepare else b"fixture rejected", result.stdout)
        self.assertEqual(self.marker.read_bytes() if self.marker.exists() else b"", b"x" if probed else b"")
        self.assertEqual(self.f.previous.read_bytes(), before)
        self.assertEqual(
            set(os.listdir(self.f.previous.parent)), {"codex-rc", "package-info.json", "build-evidence.json"}
        )

    def resign(self, **changes):
        data = json.loads(self.manifest.read_bytes()) | changes
        self.manifest.write_bytes(fixtures.raw(data))
        self.signature.write_bytes(self.f.signer.sign(self.manifest.read_bytes()))

    def replace_archive(self, compressed, **changes):
        self.archive.write_bytes(compressed)
        sha = fixtures.sha(compressed)
        (self.out / release.SUMS).write_bytes(release.checksum(release.ARCHIVE, sha))
        self.resign(size=len(compressed), sha256=sha, **changes)

    def test_private_same_version_and_staged_identity(self):
        self.bundle(prior=fixtures.VERSION, info={"webVersion": "1.2.4", "updateKeySha256": "1" * 64})
        self.check()
        self.check(after="replace")
        self.check(after="old")
        self.check(target=fixtures.VERSION, prepare=False)
        self.check(hash="0" * 64, prepare=False)
        self.check(source="github", target=fixtures.VERSION, inspect=False, prepare=False)

    def test_hypothetical_stable(self):
        self.bundle(tagged=True)
        self.check()
        self.check(channel="preview")
        self.check(source="local", target=fixtures.NEW, inspect=False, prepare=False)
        self.check(target=fixtures.NEW, prepare=False)
        self.resign(tag="v1.2.4")
        self.check(inspect=False, prepare=False)

    def test_hypothetical_preview(self):
        self.bundle(tagged=True, version="1.2.3-rc.1")
        self.check()
        self.check(channel="stable", inspect=False, prepare=False)

    def test_wrong_signature_source_predecessor_and_binding(self):
        self.bundle()
        self.check(key=[0] * 32, inspect=False, prepare=False)
        self.check(commit="c" * 40, inspect=False, prepare=False)
        self.check(
            current=self.options["current"] | {"sqliteVersion": "3.50.0"}, inspect=False, prepare=False
        )
        raw = self.signature.read_bytes()
        self.signature.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        self.check(inspect=False, prepare=False)
        self.signature.write_bytes(raw)
        manifest = self.manifest.read_bytes()
        for name, value in (
            ("format", 1),
            ("runtime", "other"),
            ("platform", "linux-arm64"),
            ("schema", 24),
            ("previousBinary", "a" * 64),
            ("previousPackageInfoSha256", "c" * 64),
            ("size", 1),
            ("sha256", "0" * 64),
            ("previous", "d" * 40),
            ("version", "1.2.1"),
        ):
            with self.subTest(field=name):
                self.manifest.write_bytes(manifest)
                self.resign(**{name: value})
                self.check(inspect=False, prepare=False)
        for name, value in (("binary", "f" * 64), ("packageInfoSha256", "a" * 64), ("commit", "c" * 40)):
            with self.subTest(field=name):
                self.manifest.write_bytes(manifest)
                self.resign(**{name: value})
                self.check(prepare=False)

    def test_outer_directory_and_contents(self):
        self.bundle()
        for name in release.OUTPUTS:
            with self.subTest(name=name):
                original = self.out / name
                alias = self.root / name
                original.rename(alias)
                original.symlink_to(alias)
                self.check(prepare=False, inspect=False)
                original.unlink()
                alias.rename(original)
        extra = self.out / "extra"
        extra.write_bytes(b"unapproved")
        self.check(prepare=False, inspect=False)
        extra.unlink()
        sums = self.out / release.SUMS
        outer = sums.read_bytes()
        sums.write_bytes(outer + outer)
        self.check(prepare=False, inspect=False)
        sums.write_bytes(outer)
        raw = self.archive.read_bytes()
        self.archive.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        self.check(prepare=False, inspect=False)

    def test_signed_ustar_header_padding_and_end_markers(self):
        self.bundle()
        tar = gzip.decompress(self.archive.read_bytes())
        with tarfile.open(fileobj=io.BytesIO(tar), mode="r:") as archive:
            members = archive.getmembers()
        end = members[-1].offset_data + (members[-1].size + 511) // 512 * 512
        padding = members[1].offset_data + members[1].size
        self.assertNotEqual(padding % 512, 0)
        for changes in (
            {"name": "../codex-rc"},
            {"name": "./codex-rc"},
            {"type": tarfile.SYMTYPE, "linkname": "target"},
            {"type": tarfile.LNKTYPE, "linkname": "codex-rc"},
            {"mode": 0o4755},
            {"mtime": 1},
            {"size": release.LIMIT + 1},
            {"uid": 1},
        ):
            with self.subTest(header=changes):
                member = members[0].replace()
                for field, value in changes.items():
                    setattr(member, field, value)
                header = member.tobuf(tarfile.USTAR_FORMAT)
                self.replace_archive(gzip.compress(header + tar[512:], mtime=0))
                self.check(prepare=False)
        for label, invalid in (
            ("member padding", tar[:padding] + b"!" + tar[padding + 1 :]),
            ("checksum", tar[:148] + b"999999" + tar[154:]),
            ("extra member", tar[:end] + tar[:512] + tar[end:]),
            ("nonzero trailer", tar[:-1] + b"!"),
            ("short trailer", tar[:-512]),
            ("excess trailer", tar + bytes(512)),
            ("extra payload", tar + b"payload"),
        ):
            with self.subTest(archive=label):
                self.replace_archive(gzip.compress(invalid, mtime=0))
                self.check(prepare=False)

    def test_gzip_integrity_and_trailing_data(self):
        self.bundle()
        raw = self.archive.read_bytes()
        for label, invalid in (
            ("truncated", raw[:-1]),
            ("crc", raw[:-8] + bytes([raw[-8] ^ 1]) + raw[-7:]),
            ("trailing", raw + b"extra"),
            ("second stream", raw + gzip.compress(b"extra", mtime=0)),
            ("empty stream", raw + gzip.compress(b"", mtime=0)),
        ):
            with self.subTest(archive=label):
                self.replace_archive(invalid)
                self.check(prepare=False)

    def rewrite(self, items):
        values = self.f.members | items
        if "SHA256SUMS" not in items:
            values["SHA256SUMS"] = b"".join(
                release.checksum(name, fixtures.sha(values[name])) for name in assembler.MEMBERS[:-1]
            )
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:", format=tarfile.USTAR_FORMAT) as archive:
            for name, data in values.items():
                member = tarfile.TarInfo(name)
                member.uname = member.gname = "root"
                member.mode = 0o755 if name == "codex-rc" else 0o644
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
        self.replace_archive(
            gzip.compress(stream.getvalue(), mtime=0),
            binary=fixtures.sha(values["codex-rc"]),
            packageInfoSha256=fixtures.sha(values["package-info.json"]),
        )

    def test_rehashed_reports_and_embedded_assets(self):
        self.bundle()
        for name, field, value in (
            (release.INFO, "arch", "arm64"),
            (release.INFO, "buildProfile", "package"),
            (release.INFO, "previousCommit", "e" * 40),
            (release.INFO, "schemaVersion", 26),
            (release.EVIDENCE, "previousCommit", "f" * 40),
            (release.EVIDENCE, "trackedSourceModified", True),
            (release.EVIDENCE, "previousPackageInfoSha256", None),
            (release.INVENTORY, "embedded", {**self.f.assets, "index.html": "0" * 64}),
            (release.INVENTORY, "packageBytes", 9),
            (release.INVENTORY, "requiresManualReview", False),
            (release.REVIEW, "missingTexts", ["absent"]),
            (release.REVIEW, "commit", fixtures.OLD),
        ):
            with self.subTest(member=name, field=field):
                obj = json.loads(self.f.members[name]) | {field: value}
                self.rewrite({name: fixtures.raw(obj)})
                self.check(prepare=False)
        for name in ("README.md", "rust-rc.toml.example", "SHA256SUMS"):
            with self.subTest(member=name):
                self.rewrite({name: b"different"})
                self.check(prepare=False)

    def test_non_elf_program_with_consistent_hashes(self):
        self.bundle()
        data = b"synthetic invalid program"
        values = {release.BINARY: data}
        for name in (release.EVIDENCE, release.INVENTORY, release.REVIEW):
            report = json.loads(self.f.members[name])
            report["binarySha256" if name == release.EVIDENCE else "packageSha256"] = fixtures.sha(data)
            if name == release.INVENTORY:
                report["packageBytes"] = len(data)
            values[name] = fixtures.raw(report)
        self.rewrite(values)
        self.check(prepare=False)

    def test_probe_report_not_exact(self):
        self.bundle(body="fputs(REPORT, stdout); fputc(10, stdout); return 0;")
        self.check(prepare=False, probed=True)

    def test_probe_exit_failure(self):
        self.bundle(body="fputs(REPORT, stdout); return 7;")
        self.check(prepare=False, probed=True)

    def test_probe_timeout_after_partial_report(self):
        self.bundle(body="fputc(123, stdout); fflush(stdout); sleep(30); return 0;")
        self.check(prepare=False, probed=True)

    def test_same_signed_bytes_replaced_during_probe(self):
        self.bundle(
            body=(
                'if (rename("../../replacement", "../../signed/codex-rc-rust-linux-amd64.json")) return 15;'
                "fputs(REPORT, stdout); return 0;"
            )
        )
        replacement = self.root / "replacement"
        replacement.write_bytes(self.manifest.read_bytes())
        replacement.chmod(0o600)
        self.check(prepare=False, probed=True)
        self.assertFalse(replacement.exists())

    def test_probe_output_limit(self):
        self.bundle(body="for (int i = 0; i < 1000000; i++) fputc(65, stdout); return 0;")
        self.check(prepare=False, probed=True)


if __name__ == "__main__":
    unittest.main()
