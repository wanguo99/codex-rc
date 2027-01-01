"""F24-133 and the synthetic F24-154 predecessor chain, entirely offline.

Use the non-root, network-none builder with a private TMPDIR. Each test owns
a new repository without remotes. No checkout of this project, release key,
existing profile, workflow runner, tag push or publication is involved.
Set RUST_RELEASE_TEST_BIN as for test_rust_release_verify to also exercise
the native worker's preflight and preparation code on the gated artifacts.
"""

import json
import os
import subprocess
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature

import rust_linux_candidate as linux
import rust_linux_gate as gate
import rust_previous_commit as selection
import rust_release_sign as signing
import test_rust_linux_gate as fixtures


PIN = "91a7096a5f8d24a3277621ad53b84c1f2bfaa533"
HISTORICAL = ("v0.0.5-rc.2", "v0.0.5")


class ReleaseChain(unittest.TestCase):
    def repository(self, version="1.2.2"):
        f = fixtures.Gate()
        self.addCleanup(f.doCleanups)
        f.create("v" + version)
        self.assertEqual(fixtures.git(f.repo, "remote"), "")
        f.previous = f.sha
        return f

    def build(self, *, previous_schema=25):
        f = self.repository()
        f.version("v1.2.3")
        f.build(previous_schema=previous_schema)
        return f

    def check(self, f, **event):
        self.assertFalse(f.key.exists())
        self.assertFalse(f.output.exists())
        receipt = gate.check(**(f.options | event), dist=f.dist)
        self.assertFalse(receipt["publish"])
        self.assertEqual(receipt["archiveSha256"], linux.digest(f.archive / linux.ARCHIVE))
        self.assertEqual(receipt["previous"], f.previous)
        self.assertFalse(f.output.exists())
        return receipt

    def deliver(self, f, receipt, *, preview=False):
        self.assertTrue(receipt["signing"])
        self.assertEqual((receipt["event"], receipt["ref"]), ("push", f.ref))
        f.make_key()
        result = f.sign(receipt)
        f.key.unlink()
        verified = gate.verify(**f.options, output=f.output, tested_sha256=receipt["testedSha256"])
        self.assertEqual(result, verified)
        self.assertEqual(result["mode"], "hypothetical-tag")
        self.assertEqual((result["prerelease"], result["latest"]), (preview, not preview))
        self.assertFalse(result["publish"])

        # Check the wire independently of both Python verification helpers.
        self.assertEqual(set(os.listdir(f.output)), signing.OUTPUTS)
        data = {name: (f.output / name).read_bytes() for name in signing.OUTPUTS}
        archive = data[signing.ARCHIVE]
        self.assertEqual(archive, (f.archive / linux.ARCHIVE).read_bytes())
        self.assertEqual(data[signing.SUMS], f"{linux.sha(archive)}  {signing.ARCHIVE}\n".encode())
        f.secret.public_key().verify(data[signing.SIGNATURE], data[signing.MANIFEST])
        manifest = json.loads(data[signing.MANIFEST])
        self.assertEqual(
            manifest,
            dict(
                format=2,
                runtime="rust",
                platform="linux-amd64",
                version=receipt["version"],
                tag=receipt["tag"],
                channel="preview" if preview else "stable",
                previous=f.previous,
                commit=f.sha,
                schema=25,
                size=len(archive),
                sha256=receipt["archiveSha256"],
                binary=linux.digest(f.candidate / "codex-rc"),
                previousBinary=linux.digest(f.old),
                packageInfoSha256=linux.digest(f.candidate / "package-info.json"),
                previousPackageInfoSha256=linux.digest(f.old.with_name("package-info.json")),
            ),
        )
        self.assertEqual(manifest, result["manifest"])
        notes = (f.repo / "docs/releases" / (receipt["tag"] + ".md")).read_text()
        link = f"https://github.com/wanguo99/codex-rc/archive/{f.sha}.tar.gz"
        self.assertEqual(result["sourceUrl"], link)
        self.assertEqual(result["notes"], f"{notes}\n\n[下载此版本对应源码及构建脚本]({link})\n")
        self.assertEqual(linux.sha(notes.encode()), receipt["notesSha256"])
        self.assertEqual(fixtures.git(f.repo, "remote"), "")
        return data

    def test_manual_branch_and_tag_receipts_cannot_authorize_the_same_push(self):
        f = self.build()
        manual = [self.check(f, event="workflow_dispatch", ref=ref) for ref in ("refs/heads/main", f.ref)]
        pushed = self.check(f)
        self.assertEqual(len({r["testedSha256"] for r in [*manual, pushed]}), 3)
        for receipt in manual:
            self.assertFalse(receipt["signing"])
            self.assertEqual(receipt["archiveSha256"], pushed["archiveSha256"])
            dispatch = f.options | {"event": receipt["event"], "ref": receipt["ref"]}
            with self.assertRaisesRegex(ValueError, "Dispatch"):
                gate.sign(**dispatch, tested_sha256=pushed["testedSha256"], key=f.key, output=f.output)
            with self.assertRaisesRegex(ValueError, "approval"):
                f.sign(receipt)
            self.assertFalse(f.output.exists())
        self.deliver(f, pushed)
        for receipt in manual:
            with self.assertRaisesRegex(ValueError, "approval"):
                gate.verify(**f.options, tested_sha256=receipt["testedSha256"], output=f.output)
        with self.assertRaisesRegex(ValueError, "Dispatch"):
            gate.verify(
                **(f.options | {"event": "workflow_dispatch"}),
                tested_sha256=pushed["testedSha256"],
                output=f.output,
            )

    def test_delivered_four_files_individually_rechecked_without_private_key(self):
        f = self.build()
        receipt = self.check(f)
        original = self.deliver(f, receipt)
        self.assertFalse(f.key.exists())

        def verify():
            return gate.verify(**f.options, tested_sha256=receipt["testedSha256"], output=f.output)

        for name, value in original.items():
            with self.subTest(file=name):
                path = f.output / name
                path.write_bytes(value[:-1] + bytes([value[-1] ^ 1]))
                with self.assertRaises((ValueError, InvalidSignature)):
                    verify()
                path.write_bytes(value)
        extra = f.output / "unapproved"
        extra.write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "four"):
            verify()
        extra.unlink()
        self.assertEqual(verify()["manifest"]["sha256"], receipt["archiveSha256"])

    def test_resigned_different_archive_has_valid_signature_but_no_test_approval(self):
        f = self.build()
        receipt = self.check(f)
        original = self.deliver(f, receipt)
        altered = bytearray(original[signing.ARCHIVE])
        altered[4] ^= 1  # gzip timestamp only, leaving all nine members unchanged
        changed = bytes(altered)
        manifest = json.loads(original[signing.MANIFEST]) | {"sha256": linux.sha(changed)}
        raw = signing.encoded(manifest)
        (f.output / signing.ARCHIVE).write_bytes(changed)
        (f.output / signing.SUMS).write_bytes(signing.checksum(signing.ARCHIVE, linux.sha(changed)))
        (f.output / signing.MANIFEST).write_bytes(raw)
        (f.output / signing.SIGNATURE).write_bytes(f.secret.sign(raw))

        # A valid signature alone cannot prove that replacement was tested.
        standalone = signing.verify(
            f.output,
            previous=f.old,
            public_key=f.repo / gate.PUBLIC_KEY,
            commit=f.sha,
            version=receipt["version"],
            tag=receipt["tag"],
            source_root=f.repo,
        )
        self.assertEqual(standalone["manifest"], manifest)
        args = f.options | {"tested_sha256": receipt["testedSha256"]}
        with self.assertRaisesRegex(ValueError, "handoff"):
            gate.verify(**args, output=f.output)

        # Also replace the candidate-side archive and its self-reported hash.
        (f.archive / linux.ARCHIVE).write_bytes(changed)
        (f.archive / linux.OUTER).write_bytes(signing.checksum(linux.ARCHIVE, linux.sha(changed)))
        with self.assertRaisesRegex(ValueError, "approval"):
            gate.verify(**args, output=f.output)
        f.make_key()
        untested = f.tmp / "untested"
        with self.assertRaisesRegex(ValueError, "approval"):
            gate.sign(**args, key=f.key, output=untested)
        self.assertFalse(untested.exists())

    def test_unhealthy_update_cannot_use_archive_hash_as_approval(self):
        # The predecessor is healthy. Only the replacement serves an authorized
        # response to an anonymous request, so the real TLS rehearsal must fail.
        bad = fixtures.SERVER.replace(
            '401 if self.path == "/api/v2/targets"',
            '401 if self.path == "/api/v2/targets" and INDEX == b"previous"',
        )
        with patch.object(fixtures, "SERVER", bad):
            f = self.build()
        with self.assertRaisesRegex(ValueError, "Unexpected loopback"):
            self.check(f)
        f.make_key()
        with self.assertRaisesRegex(ValueError, "approval"):
            f.sign({"testedSha256": linux.digest(f.archive / linux.ARCHIVE)})
        self.assertFalse(f.output.exists())

    @unittest.skipUnless(os.environ.get("RUST_RELEASE_TEST_BIN"), "Requires the filtered Rust test binary")
    def test_native_worker_accepts_only_the_approved_tagged_handoff(self):
        import test_rust_release_verify as native

        native.VerificationTests.setUpClass()
        for tag, channel in (("v1.2.3-rc.2", "preview"), ("v1.2.3", "stable")):
            with self.subTest(tag=tag):
                f = self.repository()
                f.version(tag)
                f.old = f.tmp / "prior/codex-rc"
                f.build()
                f.old.chmod(0o500)
                receipt = self.check(f)
                data = self.deliver(f, receipt, preview=channel == "preview")
                options = dict(
                    commit=f.previous,
                    current=json.loads(f.old.with_name(signing.INFO).read_bytes()),
                    key=list(f.secret.public_key().public_bytes_raw()),
                    source="github",
                    target=receipt["version"],
                    channel=channel,
                    hash=linux.sha(data[signing.MANIFEST]),
                    inspect=True,
                    prepare=True,
                    after="none",
                )
                for changes in (
                    {"source": "local", "inspect": False, "prepare": False},
                    {"hash": "0" * 64, "prepare": False},
                    {},
                ):
                    expected = options | changes
                    env = {name: str(f.tmp) for name in ("TMPDIR", "TEMP", "TMP", "HOME", "XDG_CACHE_HOME")}
                    result = subprocess.run(
                        [
                            native.VerificationTests.driver,
                            "--exact",
                            native.DRIVER,
                            "--ignored",
                            "--nocapture",
                        ],
                        input=signing.encoded(expected),
                        cwd=f.tmp,
                        env=env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        timeout=25,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertIn(
                        b"fixture prepared" if expected["prepare"] else b"fixture rejected", result.stdout
                    )
                    self.assertEqual(set(os.listdir(f.old.parent)), set(signing.TESTED[:3]))

    def test_incompatible_old_schema_has_no_online_receipt(self):
        # These are package reports only. A database migration needs a
        # separate offline rehearsal and never passes through this gate.
        for schema in (23, 24):
            with self.subTest(schema=schema):
                f = self.build(previous_schema=schema)
                with self.assertRaisesRegex(ValueError, "Update identity"):
                    self.check(f)
                self.assertFalse(f.key.exists() or f.output.exists())

    def test_only_exact_tag_refs_select_a_pin_before_the_fallback_and_default(self):
        f = self.repository("0.0.4")
        older = "v0.0.5-rc.1"
        older_ref = "refs/tags/" + older
        self.assertEqual(selection.BASELINES[older_ref], "0ea9d680365c88439c49e35cc67c8d64a1d4d94a")
        f.version(older)
        with patch.dict(selection.BASELINES, {older_ref: f.first}):
            self.assertEqual(gate.plan(**f.options)["previous"], f.first)

        f.version("v0.0.5-rc.20")
        branch = "refs/heads/v0.0.5"
        fixtures.git(f.repo, "update-ref", branch, f.sha)
        dispatch = f.options | {"event": "workflow_dispatch", "ref": branch}
        with patch.object(selection, "DEFAULT", f.first):
            for route in (f.options, dispatch):
                with self.subTest(ref=route["ref"]):
                    self.assertEqual(gate.plan(**route)["previous"], f.previous)
                    for missing in (None, ""):
                        request = route | {"baseline": missing}
                        if route["event"] == "push":
                            with self.assertRaisesRegex(ValueError, "CODEX_RC_PREVIOUS_COMMIT"):
                                gate.plan(**request)
                        else:
                            self.assertEqual(gate.plan(**request)["previous"], f.first)

    def test_both_historical_refs_use_one_predecessor_and_rehearse_real_rollback(self):
        f = self.repository("0.0.5-rc.1")
        fallback = f.first
        prior_identity = None
        # No original commit is imported. First verify both exact configured
        # pins, then substitute only their object ids inside this test process.
        refs = ["refs/tags/" + tag for tag in HISTORICAL]
        self.assertEqual({ref: selection.BASELINES[ref] for ref in refs}, dict.fromkeys(refs, PIN))
        self.assertNotEqual(PIN, f.previous)
        for i, tag in enumerate(HISTORICAL):
            with self.subTest(tag=tag):
                f.version(tag)
                f.options["baseline"] = fallback
                # The real pin is absent in this disposable Git history. Even
                # a perfectly valid fallback ancestor must not replace it.
                with self.assertRaisesRegex(ValueError, "Git verification"):
                    gate.plan(**f.options)
                dispatch = f.options | {"event": "workflow_dispatch", "ref": "refs/heads/main"}
                self.assertEqual(gate.plan(**dispatch)["previous"], fallback)
                f.candidate = f.tmp / f"candidate-{i}"
                f.archive = f.tmp / f"archive-{i}"
                f.output = f.tmp / f"delivered-{i}"
                f.dist = f.tmp / f"dist-{i}"
                f.build(previous_version="0.0.5-rc.1", reuse_previous=bool(i))
                prior = (
                    f.old.stat().st_ino,
                    linux.digest(f.old),
                    linux.digest(f.old.with_name(signing.INFO)),
                )
                if prior_identity is None:
                    prior_identity = prior
                self.assertEqual(prior, prior_identity)

                calls = []
                real_startup = gate.startup

                def observe(binary, root, index_sha, assets, *, fresh, predecessor):
                    digest = linux.digest(binary)
                    calls.append((digest, root.name, fresh))
                    if digest == prior[1]:
                        measured, manifest, inventory = predecessor
                        self.assertEqual(measured, binary)
                        self.assertEqual(manifest["previous"], f.previous)
                        self.assertEqual(manifest["previousPackageInfoSha256"], prior[2])
                        self.assertEqual(inventory["frontend"]["previous"]["indexSha256"], index_sha)
                    else:
                        self.assertIsNone(predecessor)
                    return real_startup(binary, root, index_sha, assets, fresh=fresh, predecessor=predecessor)

                with patch.dict(selection.BASELINES, dict.fromkeys(refs, f.previous)):
                    with patch.object(gate, "startup", observe):
                        receipt = self.check(f)
                    self.assertEqual(receipt["tag"], tag)
                    self.assertNotEqual(receipt["previous"], fallback)
                    self.assertEqual(
                        calls,
                        [
                            (prior[1], "upgrade", True),
                            (linux.digest(f.candidate / signing.BINARY), "upgrade", False),
                            (prior[1], "upgrade", False),
                            (linux.digest(f.candidate / signing.BINARY), "fresh", True),
                        ],
                    )
                    bundle = self.deliver(f, receipt, preview=tag.endswith("-rc.2"))
                    manifest = json.loads(bundle[signing.MANIFEST])
                    self.assertEqual(
                        (manifest["previousBinary"], manifest["previousPackageInfoSha256"]), prior[1:]
                    )
                self.assertEqual(selection.BASELINES[f.ref], PIN)
                fallback = f.sha  # Even rc.2 must not replace rc.1 for the stable tag.


if __name__ == "__main__":
    unittest.main()
