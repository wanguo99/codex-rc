"""Offline Rust signing vectors. All keys, executables and source exports are synthetic."""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import rust_release_sign as release


OLD = "a" * 40
NEW = "b" * 40
VERSION = "1.2.3"
ARCHIVE = "codex-rc-rust-candidate.tar.gz"
PROGRAM = b"synthetic bytes, not an executable"
FILES = [
    "codex-rc",
    "package-info.json",
    "build-evidence.json",
    "component-inventory.json",
    "notice-review.json",
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def raw(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def keypair(root, name):
    private = Ed25519PrivateKey.generate()
    secret = root / (name + ".pem")
    public = root / (name + ".pub")
    secret.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    secret.chmod(0o600)
    public.write_bytes(
        private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    public.chmod(0o600)
    return secret, public, private


class SigningTests(unittest.TestCase):
    def setUp(self):
        parent = Path(os.environ["TMPDIR"]).resolve(strict=True)
        self.assertFalse(parent.is_relative_to("/tmp"))
        tmp = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key, self.public, self.signer = keypair(self.root, "test")
        self.other, self.other_pub, _ = keypair(self.root, "other")
        self.candidate = self.root / "candidate"
        self.candidate.mkdir()
        self.previous = self.root / "prior" / "codex-rc"
        self.previous.parent.mkdir()
        self.previous.write_bytes(b"synthetic previous bytes")
        self.out = self.root / "signed"
        self.source = self.root / "source"
        self.options = dict(previous=self.previous, public_key=self.public, commit=NEW, version=VERSION)
        self.assets = {"index.html": sha(b"page"), "sw.js": sha(b"worker")}
        self.prior()
        self.build()

    def package(self, commit, version, profile):
        stream = b"".join(
            name.encode() + b"\0" + bytes.fromhex(value) for name, value in sorted(self.assets.items())
        )
        return dict(
            version=version,
            webVersion=version,
            schemaVersion=25,
            os="linux",
            arch="x86_64",
            apiVersion=2,
            coreSessionsOnly=True,
            commit=commit,
            rustCommit=commit,
            webCommit=commit,
            buildProfile=profile,
            frontendSha256=sha(stream),
            frontendFiles=len(self.assets),
            exampleSha256=sha(b"template"),
            updateKeySha256=sha(self.public.read_bytes()),
            sqliteVersion="3.54.1",
        )

    def prior(self, version="1.2.2", **changes):
        report = self.package(OLD, version, "package") | changes
        self.previous.with_name("package-info.json").write_bytes(raw(report))
        self.previous.with_name("build-evidence.json").write_bytes(
            raw(
                dict(
                    sourceCommit=OLD,
                    binarySha256=sha(self.previous.read_bytes()),
                    packageInfoSha256=sha(raw(report)),
                    profile="package",
                )
            )
        )

    def build(self, version=VERSION, *, info=None, evidence=None, inventory=None, review=None, alter=None):
        report = self.package(NEW, version, "update") | (info or {})
        proof = dict(
            sourceCommit=NEW,
            binarySha256=sha(PROGRAM),
            packageInfoSha256=sha(raw(report)),
            profile="update",
            previousCommit=OLD,
            previousBinarySha256=sha(self.previous.read_bytes()),
        ) | (evidence or {})
        identity = dict(commit=NEW, previousCommit=OLD, packageSha256=sha(PROGRAM))
        audit = dict(
            **identity,
            packageBytes=len(PROGRAM),
            requiresManualReview=True,
            rust=dict(version=version, target="x86_64-unknown-linux-gnu"),
            frontend=dict(current=dict(version=report["webVersion"])),
            native=dict(sqlite=dict(VERSION="3.54.1")),
            embedded=self.assets,
        ) | (inventory or {})
        notices = dict(**identity, missingTexts=[], requiresManualReview=True) | (review or {})
        items = dict(zip(FILES, (PROGRAM, raw(report), raw(proof), raw(audit), raw(notices)), strict=True))
        for name, body in items.items():
            (self.candidate / name).write_bytes(body)
        (self.candidate / "SHA256SUMS").write_bytes(
            "".join(f"{sha(body)}  {name}\n" for name, body in items.items()).encode()
        )
        items["README.md"] = (
            f"Offline guide https://github.com/wanguo99/codex-rc/archive/{NEW}.tar.gz".encode()
        )
        items["rust-rc.toml.example"] = b"template"
        items["rust-rc.service"] = b"example service"
        items["SHA256SUMS"] = "".join(f"{sha(body)}  {name}\n" for name, body in items.items()).encode()
        self.members = items
        archive = self.candidate / ARCHIVE
        with tarfile.open(archive, "w:gz", format=tarfile.USTAR_FORMAT) as package:
            for name, body in items.items():
                member = tarfile.TarInfo(name)
                member.size = len(body)
                member.uname = member.gname = "root"
                member.mode = 0o755 if name == "codex-rc" else 0o644
                if alter:
                    alter(member)
                package.addfile(member, io.BytesIO(body))
        self.sidecar()

    def sidecar(self):
        archive = self.candidate / ARCHIVE
        (self.candidate / (ARCHIVE + ".sha256")).write_text(f"{sha(archive.read_bytes())}  {ARCHIVE}\n")

    def source_export(self, version=VERSION):
        tag = "v" + version
        files = {
            "rust/Cargo.toml": f'[package]\nversion = "{version}"\n'.encode(),
            "frontend/package.json": raw({"version": version}),
            "docs/api-v2.json": raw({"info": {"version": version}}),
            "backend/codex_rc/__init__.py": f'__version__ = "{version}"\n'.encode(),
            f"docs/releases/{tag}.md": b"Fixture release guide",
            "scripts/github-release.pub": self.public.read_bytes(),
        }
        for name, data in files.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return dict(tag=tag, source_root=self.source, version=version)

    def sign(self, **kwargs):
        return release.sign(self.candidate, self.out, **(self.options | {"key": self.key} | kwargs))

    def verify(self, **kwargs):
        return release.verify(self.out, **(self.options | kwargs))

    def refuse(self, **kwargs):
        with self.assertRaises((ValueError, OSError, tarfile.TarError)):
            self.sign(**kwargs)
        self.assertFalse(os.path.lexists(self.out))

    def devtool_previous(self):
        self.prior(buildProfile="build")
        path = self.previous.with_name("build-evidence.json")

        def source(name):
            return dict(path=name, commit=OLD, digest=sha(name.encode()))

        web, backend = source("frontend"), source("rust")
        info = json.loads(self.previous.with_name("package-info.json").read_bytes())
        proof = json.loads(path.read_bytes()) | dict(
            profile="config-rust-backend-origin-frontend",
            buildProfile="build",
            dirty=False,
            commit=OLD,
            webCommit=OLD,
            frontend=web,
            backend=backend,
            sources={"frontend": web, "rust-backend": backend},
            frontendSha256=info["frontendSha256"],
            binaryBytes=self.previous.stat().st_size,
            image="sha256:" + sha(b"builder"),
            snapshot=sha(b"snapshot"),
            run="20261229T090000Z-" + "1" * 32,
        )
        path.write_bytes(raw(proof))
        self.build(evidence=dict(previousPackageInfoSha256=proof["packageInfoSha256"]))
        return path, proof

    def test_clean_in_tree_c_build_can_precede_a_private_update(self):
        path, proof = self.devtool_previous()
        result = self.sign()
        self.assertEqual(self.verify(), result)
        self.assertEqual(result["mode"], "private")
        self.assertFalse(result["publish"] or result["latest"] or result["prerelease"])
        path.write_bytes(raw(proof | dict(dirty=True)))
        with self.assertRaises(ValueError):
            self.verify()

    def test_devtool_is_not_a_tagged_predecessor_or_an_update_receipt(self):
        _, proof = self.devtool_previous()
        with self.assertRaisesRegex(release.ReleaseError, "private update"):
            self.sign(**self.source_export())
        self.assertFalse(self.out.exists())
        self.build(evidence=dict(buildProfile="update", sources=proof["sources"]))
        with self.assertRaisesRegex(release.ReleaseError, "private update"):
            self.sign()
        self.assertFalse(self.out.exists())

    def test_refuse_mixed_predecessor_sources_and_damaged_receipts(self):
        path, proof = self.devtool_previous()
        for change in (
            dict(profile="build"),
            dict(buildProfile="package"),
            dict(dirty=True),
            dict(trackedSourceModified=True),
            dict(release=True),
            dict(commit=NEW),
            dict(webCommit=NEW),
            dict(frontendSha256=sha(b"unrelated")),
            dict(sources={}),
            dict(backend=proof["frontend"]),
            dict(binaryBytes=1),
            dict(snapshot="missing"),
            dict(snapshot=int("7" * 64)),
            dict(image="floating"),
            dict(run="other"),
        ):
            with self.subTest(change=change):
                path.write_bytes(raw(proof | change))
                self.refuse()
        for field, key in (("backend", "rust-backend"), ("frontend", "frontend")):
            for change in (dict(path="elsewhere"), dict(commit=NEW), dict(digest="short")):
                with self.subTest(source=key, change=change):
                    entry = proof[field] | change
                    path.write_bytes(raw(proof | {field: entry, "sources": proof["sources"] | {key: entry}}))
                    self.refuse()

    def test_private_same_version_distinct_key_and_openssl_interop(self):
        self.prior(VERSION)
        self.build(info={"webVersion": "1.2.4"})
        args = dict(public_key=self.other_pub)
        result = self.sign(key=self.other, **args)
        self.assertEqual(self.verify(**args), result)
        self.assertEqual(result["mode"], "private")
        self.assertFalse(result["publish"] or result["latest"] or result["prerelease"])
        self.assertNotIn("sourceUrl", result)
        stem = "codex-rc-rust-linux-amd64"
        self.assertEqual(
            set(os.listdir(self.out)), {stem + ".tar.gz", stem + ".json", stem + ".json.sig", "SHA256SUMS"}
        )
        archive = (self.candidate / ARCHIVE).read_bytes()
        self.assertEqual((self.out / (stem + ".tar.gz")).read_bytes(), archive)
        expected = dict(
            format=2,
            runtime="rust",
            platform="linux-amd64",
            version=VERSION,
            commit=NEW,
            previous=OLD,
            schema=25,
            sha256=sha(archive),
            size=len(archive),
            binary=sha(PROGRAM),
            channel="private",
            tag=None,
            previousBinary=sha(self.previous.read_bytes()),
            packageInfoSha256=sha((self.candidate / "package-info.json").read_bytes()),
            previousPackageInfoSha256=sha(self.previous.with_name("package-info.json").read_bytes()),
        )
        self.assertEqual(result["manifest"], expected)
        self.assertEqual((self.out / release.MANIFEST).read_bytes(), raw(expected))
        self.assertEqual((self.out / release.SIGNATURE).stat().st_size, 64)
        subprocess.run(
            [
                "/usr/bin/openssl",
                "pkeyutl",
                "-verify",
                "-rawin",
                "-pubin",
                "-inkey",
                self.other_pub,
                "-in",
                self.out / release.MANIFEST,
                "-sigfile",
                self.out / release.SIGNATURE,
            ],
            stdin=subprocess.DEVNULL,
            check=True,
            capture_output=True,
            timeout=10,
        )
        with self.assertRaises(InvalidSignature):
            self.verify()

    def test_hypothetical_tags_cli_never_publish(self):
        script = Path(release.__file__)
        for version, channel in [("1.2.3-rc", "preview"), ("1.2.3-rc.10", "preview"), (VERSION, "stable")]:
            with self.subTest(version=version):
                self.build(version)
                self.source_export(version)
                out = self.root / version
                common = [
                    out,
                    "--previous",
                    self.previous,
                    "--commit",
                    NEW,
                    "--version",
                    version,
                    "--tag",
                    "v" + version,
                    "--source-root",
                    self.source,
                    "--public-key",
                    self.public,
                ]

                def cli(*args):
                    cmd = [sys.executable, "-IB", script, *args, *common]
                    reply = subprocess.run(
                        cmd, stdin=subprocess.DEVNULL, check=True, capture_output=True, timeout=10
                    )
                    self.assertFalse(reply.stderr)
                    return json.loads(reply.stdout)

                result = cli("sign", self.candidate, "--key", self.key)
                self.assertEqual(cli("verify"), result)
                self.assertEqual(result["mode"], "hypothetical-tag")
                self.assertFalse(result["publish"])
                self.assertEqual(result["manifest"]["channel"], channel)
                self.assertEqual(result["manifest"]["tag"], "v" + version)
                self.assertEqual(result["latest"], channel == "stable")
                self.assertEqual(result["prerelease"], channel == "preview")
                self.assertEqual(
                    result["sourceUrl"], f"https://github.com/wanguo99/codex-rc/archive/{NEW}.tar.gz"
                )
                self.assertIn(result["sourceUrl"], result["notes"])
                self.assertIn("Fixture release guide", result["notes"])
                with self.assertRaises(ValueError):
                    release.verify(out, **(self.options | {"version": version}))

    def test_version_or_source_mismatch_blocks_tagged_output(self):
        args = self.source_export()
        self.refuse(tag="v" + VERSION)
        self.refuse(source_root=self.source)
        self.refuse(tag="v1.2.2", source_root=self.source)
        self.refuse(tag="v../release", source_root=self.source)
        for name, bad in {
            "rust/Cargo.toml": b'[package]\nversion = "9.0.0"\n',
            "frontend/package.json": raw({"version": "9.0.0"}),
            "docs/api-v2.json": raw({"info": {"version": "9.0.0"}}),
            "backend/codex_rc/__init__.py": b'__version__ = "9.0.0"',
            "scripts/github-release.pub": self.other_pub.read_bytes(),
            f"docs/releases/v{VERSION}.md": b"\n",
        }.items():
            with self.subTest(name=name):
                (self.source / name).write_bytes(bad)
                self.refuse(**args)
                self.source_export()
        self.build(info={"webVersion": "9.0.0"})
        self.refuse(**args)
        self.build(info={"updateKeySha256": sha(self.other_pub.read_bytes())})
        self.refuse(**args)
        self.build()
        self.prior(updateKeySha256=sha(self.other_pub.read_bytes()))
        self.refuse(**args)
        self.prior()
        (self.source / "backend/codex_rc/__init__.py").write_text(f'"""\n__version__ = "{VERSION}"\n"""\n')
        self.refuse(**args)
        self.source_export()
        self.sign(**args)
        (self.source / f"docs/releases/v{VERSION}.md").unlink()
        with self.assertRaises(OSError):
            self.verify(**args)

    def test_private_package_cannot_be_promoted_to_tag(self):
        self.sign()
        with self.assertRaises(ValueError):
            self.verify(**self.source_export())

    def test_tag_requires_strictly_newer_version_including_equivalent_rc_numbers(self):
        for prior, version in ((VERSION, VERSION), ("1.2.3-rc", "1.2.3-rc.0"), ("1.2.3-rc.1", "1.2.3-rc.01")):
            with self.subTest(prior=prior, version=version):
                self.prior(prior)
                self.build(version)
                with self.assertRaisesRegex(ValueError, "increase"):
                    self.sign(**self.source_export(version))
                self.assertFalse(self.out.exists())

    def test_preapproval_is_bound_before_private_key_access(self):
        args = self.source_export()
        self.key.unlink()
        with self.assertRaisesRegex(ValueError, "Tested manifest changed"):
            self.sign(**args, approved_manifest={"commit": NEW})
        self.assertFalse(self.out.exists())

    def test_channel_must_follow_tag_even_for_a_direct_plan(self):
        args = self.source_export()
        data = self.sign(**args)["manifest"]
        for change in ({"tag": "v1.2.4"}, {"channel": "private"}, {"channel": "preview"}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "channel"):
                release.release_plan(data | change, self.source, sha(self.public.read_bytes()))

    def test_predecessor_must_match_even_if_files_remain_well_formed(self):
        self.refuse(commit="c" * 40)
        self.refuse(commit=OLD)
        self.refuse(version="1.2.4")
        self.prior("1.3.0")
        self.refuse()
        self.prior(schemaVersion=24)
        self.refuse()
        self.prior(webCommit=NEW)
        self.refuse()
        self.prior()
        self.previous.write_bytes(b"changed")
        self.refuse()
        self.prior()
        self.refuse()

    def test_recheck_bound_previous_package_metadata(self):
        self.sign()
        self.prior(webVersion="1.2.1")
        with self.assertRaises(ValueError):
            self.verify()

    def test_bound_previous_build_evidence_rechecked_on_sign_and_verify(self):
        path = self.previous.with_name(release.EVIDENCE)
        proof = dict(
            previousPackageInfoSha256=sha(self.previous.with_name(release.INFO).read_bytes()),
            previousEvidenceSha256=sha(path.read_bytes()),
        )
        for changes in ({"previousEvidenceSha256": "1" * 64}, {"previousPackageInfoSha256": None}):
            self.build(evidence=proof | changes)
            self.refuse()
        self.build(evidence=proof)
        self.sign()
        self.verify()
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "Previous build evidence mismatch"):
            self.verify()

    def test_wrong_candidate_evidence_and_review(self):
        for options in [
            dict(info=dict(os="windows")),
            dict(info=dict(arch="aarch64")),
            dict(info=dict(commit=OLD)),
            dict(info=dict(webCommit=OLD)),
            dict(info=dict(previousCommit="e" * 40)),
            dict(info=dict(schemaVersion=True)),
            dict(info=dict(buildProfile="package"), evidence=dict(profile="package")),
            dict(info=dict(apiVersion=2.0)),
            dict(info=dict(frontendSha256="3" * 64)),
            dict(evidence=dict(trackedSourceModified=True)),
            dict(evidence=dict(previousCommit="d" * 40)),
            dict(evidence=dict(previousBinarySha256="9" * 64)),
            dict(evidence=dict(previousPackageInfoSha256="8" * 64)),
            dict(evidence=dict(binarySha256="1" * 64)),
            dict(evidence=dict(packageInfoSha256="0" * 64)),
            dict(inventory=dict(packageBytes=1)),
            dict(inventory=dict(previousCommit=NEW)),
            dict(review=dict(missingTexts=["missing"])),
            dict(review=dict(commit=OLD)),
        ]:
            with self.subTest(options=options):
                self.build(**options)
                self.refuse()

    def test_validation_precedes_signing_and_does_not_run_candidates(self):
        with (
            patch.object(release.serialization, "load_pem_private_key") as load,
            patch("subprocess.run") as run,
        ):
            for name in FILES + ["SHA256SUMS", ARCHIVE + ".sha256"]:
                with self.subTest(name=name):
                    self.build()
                    (self.candidate / name).write_bytes(b"substitution")
                    self.refuse()
            run.assert_not_called()
            load.assert_not_called()

    def test_corrupt_archive_or_disallowed_member(self):
        for field, value in [
            ("name", "../escape"),
            ("name", "/escape"),
            ("name", "package-info.json"),
            ("mode", 0o4755),
            ("type", tarfile.SYMTYPE),
            ("type", tarfile.LNKTYPE),
            ("type", tarfile.DIRTYPE),
            ("type", tarfile.GNUTYPE_SPARSE),
            ("linkname", "elsewhere"),
        ]:

            def alter(member):
                if member.name == "codex-rc":
                    setattr(member, field, value)

            with self.subTest(field=field, value=value):
                self.build(alter=alter)
                self.refuse()
        self.build()
        archive = self.candidate / ARCHIVE
        blob = archive.read_bytes()
        for bad in (blob[:-3], blob + blob):
            archive.write_bytes(bad)
            self.sidecar()
            with self.assertRaises((ValueError, EOFError, OSError)):
                self.sign()
            self.assertFalse(self.out.exists())

    def test_signed_manifest_is_strict_and_cannot_change_identity(self):
        signed = self.sign()["manifest"]
        for field, value in {
            "format": 1,
            "runtime": "python",
            "platform": "windows-amd64",
            "schema": True,
            "commit": "d" * 40,
            "previous": "e" * 40,
            "version": "1.2.1",
            "size": True,
            "sha256": "0" * 64,
            "binary": "0" * 64,
            "previousBinary": "0" * 64,
            "packageInfoSha256": "0" * 64,
            "previousPackageInfoSha256": "0" * 64,
            "tag": "v" + VERSION,
            "channel": "stable",
            "extra": True,
        }.items():
            with self.subTest(field=field):
                forged = raw(signed | {field: value})
                (self.out / release.MANIFEST).write_bytes(forged)
                (self.out / release.SIGNATURE).write_bytes(self.signer.sign(forged))
                with self.assertRaises(ValueError):
                    self.verify()
        duplicate = b'{"format":2,' + raw(signed)[1:]
        (self.out / release.MANIFEST).write_bytes(duplicate)
        (self.out / release.SIGNATURE).write_bytes(self.signer.sign(duplicate))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.verify()

    def test_assembler_output_in_separate_directory(self):
        import rust_linux_candidate as assembler

        self.assertEqual(tuple(release.MEMBERS), assembler.MEMBERS)
        self.assertEqual(ARCHIVE, assembler.ARCHIVE)
        stage = self.root / "assembled"
        stage.mkdir()
        assembler.write_archive(stage, self.candidate / "codex-rc", self.members)
        checks = {name: sha(data) for name, data in self.members.items()}
        assembler.verify(stage, self.candidate / "codex-rc", self.members, checks)
        plan = self.sign(archive_dir=stage)
        self.assertEqual(self.verify(), plan)
        self.assertEqual((self.out / release.ARCHIVE).read_bytes(), (stage / ARCHIVE).read_bytes())

    def test_damage_to_any_of_four_files_fails_before_unpack(self):
        self.sign()
        with patch.object(release, "unpack", side_effect=AssertionError("unverified archive inspected")):
            for name in release.OUTPUTS:
                with self.subTest(name=name):
                    path = self.out / name
                    original = path.read_bytes()
                    path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                    with self.assertRaises((InvalidSignature, ValueError)):
                        self.verify()
                    path.write_bytes(original)
            extra = self.out / "unexpected"
            extra.write_bytes(b"extra")
            with self.assertRaises(ValueError):
                self.verify()
            extra.unlink()
            for name in release.OUTPUTS:
                path = self.out / name
                original = path.read_bytes()
                path.unlink()
                with self.assertRaises(ValueError):
                    self.verify()
                path.write_bytes(original)

    def test_private_key_permissions_links_and_key_pair(self):
        self.refuse(key=self.other)
        self.key.chmod(0o640)
        self.refuse()
        self.key.chmod(0o600)
        self.public.chmod(0o620)
        self.refuse()
        self.public.chmod(0o600)
        for path in (self.key, self.public, self.previous, self.candidate / ARCHIVE):
            with self.subTest(name=path.name):
                original = path.with_name(path.name + ".old")
                path.rename(original)
                path.symlink_to(original)
                self.refuse()
                path.unlink()
                original.rename(path)
                os.link(path, original)
                self.refuse()
                original.unlink()
        self.key.write_bytes(b"not a private key")
        self.refuse()

    def test_preexisting_output_is_never_overwritten(self):
        self.out.mkdir()
        marker = self.out / "keep"
        marker.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.sign()
        self.assertEqual(list(self.out.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"keep")
        self.out = self.root / "link"
        self.out.symlink_to(self.root / "missing")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.sign()
        self.assertTrue(self.out.is_symlink())
        self.assertFalse(self.out.exists())

    def test_output_write_error_leaves_no_partial_bundle(self):
        with patch.object(release.os, "fsync", side_effect=[None, None, OSError("fixture")]):
            with self.assertRaises(OSError):
                self.sign()
        self.assertFalse(self.out.exists())

    def test_version_grammar_and_numeric_order(self):
        ordered = ["0.9.0", "1.0.0-rc", "1.0.0-rc.2", "1.0.0-rc.10", "1.0.0", "1.0.10"]
        self.assertEqual(sorted(reversed(ordered), key=release.version_key), ordered)
        for tag in ["1.0.0-rc.", "v1.0.0", "00.0.1", "1.0.0-rc.1234567", "1.0.0\n", "1.0.1/../../x"]:
            with self.subTest(version=tag), self.assertRaises(ValueError):
                release.version_key(tag)


if __name__ == "__main__":
    unittest.main()
