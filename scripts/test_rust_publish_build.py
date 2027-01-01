"""F24-082/083. Run only as an ordinary user inside the offline test image."""

from contextlib import chdir
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import rust_linux_candidate as linux
import rust_linux_gate as gate
import rust_publish_build as build
import rust_publish_source as source
import rust_release_sign as signing
import test_rust_linux_gate as fixtures
from test_rust_publish_source import commit, git

IMAGE = "sha256:" + "1" * 64


class Cache(unittest.TestCase):
    def test_isolated_shell_has_only_pinned_inputs_and_no_caller_overrides(self):
        with tempfile.TemporaryDirectory(dir=linux.offline()) as temporary:
            work = Path(temporary)
            checkout = work / "source"
            fixtures.save(
                checkout,
                "scripts/container-build-rust.sh",
                b"""
set -euo pipefail
[[ $# == 1 && $1 == update && $PWD == "$HOME/source" && $(umask) == 0077 ]]
[[ $TMPDIR == "$HOME" && $TEMP == "$HOME" && $TMP == "$HOME" && $RUST_TMPDIR == "$HOME" ]]
[[ $XDG_CACHE_HOME == "$HOME" && $GIT_ALLOW_PROTOCOL == "" && $GIT_CONFIG_NOSYSTEM == 1 ]]
[[ -z ${PREVIOUS_EVIDENCE_SHA256+x} ]]
[[ -z ${DOCKER_HOST+x} && -z ${GIT_DIR+x} && -z ${npm_config_cache+x} && -z ${CARGO_HOME+x} ]]
[[ $PREVIOUS_EXE == "$HOME/prior/codex-rc" && $OUT == "$HOME/output" ]]
printf "%s" "$RUST_BUILDER_IMAGE"
""",
            )
            extra = dict(
                OUT=str(work / "output"), PREVIOUS_EXE=str(work / "prior/codex-rc"), RUST_BUILDER_IMAGE=IMAGE
            )
            with patch.dict(
                os.environ,
                DOCKER_HOST="disabled",
                GIT_DIR="ignored",
                OUT="ignored",
                PREVIOUS_EVIDENCE_SHA256="ignored",
            ):
                output = build.run(
                    ["/bin/bash", "scripts/container-build-rust.sh", "update"],
                    work,
                    cwd=checkout,
                    extra=extra,
                )
            self.assertEqual(output, IMAGE.encode())

    def test_actual_frozen_and_offline_resolution_and_changed_inputs(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=linux.offline()) as temporary:
            work = Path(temporary)
            for name in build.LOCKS:
                fixtures.save(work, name, (root / name).read_bytes())
            prior = work / "prior"
            package = dict(name="old-fixture", version="0.0.3")
            fixtures.save(prior, "package.json", package)
            fixtures.save(
                prior, "package-lock.json", dict(**package, lockfileVersion=3, packages={"": package})
            )

            def preflight(ok):
                with tempfile.TemporaryDirectory(dir=work) as tmp:
                    env = {key: tmp for key in ("HOME", "TMP", "TEMP", "TMPDIR", "XDG_CACHE_HOME")}
                    env.update(
                        CARGO_HOME=tmp + "/cargo",
                        npm_config_cache=tmp + "/npm",
                        CARGO_NET_OFFLINE="true",
                        npm_config_offline="true",
                        PATH=os.environ["PATH"],
                    )
                    result = subprocess.run(
                        ["bash", "-c", build.CACHE, "cache", work, prior],
                        cwd=work,
                        env=env,
                        timeout=180,
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                    )
                    self.assertEqual(result.returncode == 0, ok)
                    if ok:
                        self.assertEqual(result.stdout, build.cache_locks(work))
                    else:
                        self.assertFalse(result.stdout)

            preflight(True)
            fixtures.save(prior, "package.json", dict(**package, dependencies={"missing-fixture": "0.0.1"}))
            preflight(False)
            fixtures.save(prior, "package.json", package)
            for name in build.LOCKS:
                with self.subTest(name=name):
                    path = work / name
                    content = path.read_bytes()
                    path.write_bytes(content + b"\n")
                    preflight(False)
                    path.write_bytes(content)


class Publish(unittest.TestCase):
    def setUp(self):
        linux.offline()
        f = self.f = fixtures.Gate()
        self.addCleanup(f.doCleanups)
        f.setUp(tag="v0.0.4", web_version="0.0.5", tagged=False)
        f.version(
            "v0.0.4",
            change={
                ".gitignore": b"*.ignored\n",
                "scripts/container-build-rust.sh": b"exit 42\n",
                "scripts/rust_scratch.sh": b"exit 42\n",
            },
        )
        (f.repo / "fixture.ignored").write_text("excluded")
        f.build()
        self.root = f.tmp / "managed"
        (self.root / "state/central").mkdir(mode=0o700, parents=True)
        fixtures.save(self.root, "config/source-publishers/user.source", os.fsencode(f.repo))
        self.config = fixtures.save(self.root, "config/central.toml", b"config_dir='../state/central'\n")
        self.live = self.root / "codex-rc"
        self.activate(f.old)
        self.candidate = f.tmp / "export"
        self.pub = fixtures.save(f.tmp, "publisher.pub", f.public)
        self.enterContext(chdir(self.root))
        self.enterContext(patch.object(build, "run", side_effect=self.job))
        self.order = []
        self.build_options = dict(
            repository=f.repo,
            commit=f.sha,
            image=IMAGE,
            previous=f.old,
            output=self.candidate,
            previous_binary=linux.digest(f.old),
            previous_info=linux.digest(f.old.with_name(signing.INFO)),
        )
        self.options = dict(
            scratch=f.tmp,
            probe=self.probe,
            previous=f.old,
            image=IMAGE,
            public_key=self.pub,
            bundle=f.output,
            prepare=self.prepare,
            accept=self.accept,
        )

    def activate(self, binary):
        self.live.write_bytes(binary.read_bytes())
        self.live.chmod(0o700)
        self.info = binary.with_name(signing.INFO).read_bytes()
        self.pid = 41

    def probe(self, unit, exe, config):
        self.assertEqual((unit, exe, config), ("codex-rc-rust.service", self.live, self.config))
        return self.pid, self.info

    def job(self, args, work, *, cwd=None, data=None, extra=None, **kwargs):
        # Only the Docker boundary and heavy compilation are simulated. Run
        # the actual standalone worker with no cryptography or checkout import.
        f = self.f
        target = work / "source"
        self.assertNotEqual(target, f.repo)
        self.assertEqual(git(target, "rev-parse", "HEAD"), f.sha)
        self.assertFalse((target / "fixture.ignored").exists())
        self.assertFalse((target / ".git/objects/info/alternates").exists())
        self.assertFalse(f.key.exists())
        if args[0] == "/bin/bash":
            self.assertEqual(args, ["/bin/bash", "scripts/container-build-rust.sh", "update"])
            self.assertEqual(cwd, target)
            self.assertEqual(extra["RUST_BUILDER_IMAGE"], IMAGE)
            self.assertEqual(build.baseline(Path(extra["PREVIOUS_EXE"])), build.baseline(f.old))
            out = Path(extra["OUT"])
            self.assertEqual(out.parent, work)
            shutil.copytree(f.candidate, out)
            for name in (linux.ARCHIVE, linux.OUTER):
                shutil.copyfile(f.archive / name, out / name)
            self.order.append("update")
            return b""
        self.assertEqual(args[:3], ["/usr/bin/docker", "run", "--rm"])
        self.assertEqual(args[args.index("--network") + 1], "none")
        self.assertEqual(args[args.index("--pull") + 1], "never")
        self.assertIn("--read-only", args)
        self.assertIn(IMAGE, args)
        self.assertIn("--cap-drop=ALL", args)
        mounts = [args[i + 1] for i, arg in enumerate(args) if arg == "--mount"]
        self.assertEqual(sum(not arg.endswith(",readonly") for arg in mounts), 1)
        self.assertTrue(all(f"src={work}/" in arg for arg in mounts))
        if build.CACHE in args:
            self.order.append("cache")
            return build.cache_locks(target)
        self.assertEqual(args[-3:], ["-IB", "-c", build.SMOKE])
        self.order.append("smoke")
        script = build.SMOKE
        for name in ("tools", "candidate", "source", "prior/codex-rc"):
            script = script.replace(repr("/" + name), repr(str(work / name)))
        return subprocess.check_output(
            [sys.executable, "-IB", "-c", script], cwd=work, input=data, timeout=60
        )

    def sign(self, digest):
        f = self.f
        return build.sign_private(
            candidate=self.candidate,
            previous=f.old,
            commit=f.sha,
            image=IMAGE,
            tested_sha256=digest,
            key=f.key,
            public_key=self.pub,
            output=f.output,
        )

    def prepare(self, request):
        f = self.f
        self.assertEqual(request, dict(commit=f.sha, **build.baseline(f.old)))
        proof = build.build_candidate(**self.build_options)
        f.make_key()
        with patch.object(gate, "startup", side_effect=AssertionError("Signer ran candidate")):
            self.assertEqual(self.sign(proof["testedSha256"]), proof)
        self.order.append("signed")
        return proof["testedSha256"]

    def accept(self, proof, recheck):
        with self.assertRaises(BlockingIOError), source.release_lock(self.root):
            self.fail("Released the owner lock early")
        self.assertEqual(proof, recheck())
        self.assertEqual(proof["archiveSha256"], linux.digest(self.f.output / signing.ARCHIVE))
        self.assertEqual(proof["manifestSha256"], linux.digest(self.f.output / signing.MANIFEST))
        self.assertEqual(proof["binary"], linux.digest(self.f.candidate / signing.BINARY))
        self.order.append("accepted")

    def test_local_main_private_signing_and_exact_handoff(self):
        result = build.dispatch("user", "publish", **self.options)
        self.assertEqual(self.order, ["cache", "update", "smoke", "signed", "accepted"])
        self.assertEqual(result["previous"], self.f.previous)
        self.assertEqual(result["commit"], self.f.sha)
        self.assertEqual(result["freshSha256"], result["binary"])
        self.assertEqual(result["upgradeSha256"], result["binary"])
        self.assertEqual(result["rollbackSha256"], result["previousBinary"])
        self.assertEqual((self.candidate / signing.BINARY).stat().st_mode & 0o777, 0o500)
        self.assertTrue(all(signing.DIGEST.fullmatch(v) or source.SHA.fullmatch(v) for v in result.values()))
        self.assertEqual(set(os.listdir(self.candidate)), set(build.OUTPUTS))
        self.assertEqual(git(self.f.repo, "show-ref", "--heads").split()[0], self.f.sha)
        manifest = signing.document((self.f.output / signing.MANIFEST).read_bytes())
        self.assertEqual(
            (manifest["version"], manifest["channel"], manifest["tag"]), ("0.0.4", "private", None)
        )
        self.assertEqual(
            signing.document((self.candidate / signing.INFO).read_bytes())["webVersion"], "0.0.5"
        )
        self.assertEqual(self.live.read_bytes(), self.f.old.read_bytes())

    def test_check_without_environment_and_doc_only_publish_skip_both_callbacks(self):
        f = self.f
        with patch.dict(os.environ, {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, clear=True):
            result = build.dispatch("user", "check", **self.options)
            self.assertEqual((result["result"], result["rebuild"]), ("checked", True))
            self.activate(f.candidate / signing.BINARY)
            self.assertEqual(build.dispatch("user", "publish", **self.options)["result"], "unchanged")
        fixtures.save(f.repo, "docs/new.md", b"notes")
        new = commit(f.repo, "notes")
        with patch.dict(os.environ, {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, clear=True):
            result = build.dispatch("user", "publish", **self.options)
            self.assertEqual((result["previous"], result["commit"], result["rebuild"]), (f.sha, new, False))
        self.assertFalse(self.order)
        self.assertFalse(self.candidate.exists())

    def test_unbound_action_wrong_owner_baseline_and_config(self):
        for caller, action in (
            ("user", "--publish"),
            ("user", "restart"),
            ("User", "check"),
            ("../user", "check"),
        ):
            with self.assertRaises(ValueError):
                build.dispatch(caller, action, **self.options)
        self.live.write_bytes(b"other build")
        with self.assertRaisesRegex(ValueError, "predecessor"):
            build.dispatch("user", "publish", **self.options)
        self.activate(self.f.old)
        for field in ("webCommit", "rustCommit", "commit", "arch", "os", "buildProfile"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.info = signing.encoded(json.loads(self.info) | {field: "0" * 40})
                build.dispatch("user", "check", **self.options)
            self.activate(self.f.old)
        self.config.write_text("config_dir='state'\n")
        with self.assertRaisesRegex(ValueError, "state directory"):
            build.dispatch("user", "publish", **self.options)
        self.assertFalse(self.order)

    def test_before_start_wrong_digests_identity_output_or_source(self):
        for change in (
            {"previous_binary": "1" * 64},
            {"previous_info": "1" * 64},
            {"previous_evidence_sha256": ""},
            {"previous_evidence_sha256": "1" * 64},
            {"commit": self.f.previous},
            {"image": "latest"},
            {"output": self.f.repo / "out"},
            {"output": self.f.archive},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                build.build_candidate(**(self.build_options | change))
        (self.f.repo / "frontend/package.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            build.build_candidate(**self.build_options)
        self.assertFalse(self.order)

    def test_pinned_reports_copied_and_required_in_archive(self):
        f = self.f
        path = f.old.with_name(signing.EVIDENCE)
        old = signing.document(path.read_bytes())
        for name, field in (
            (signing.INVENTORY, "componentInventorySha256"),
            (signing.REVIEW, "noticeReviewSha256"),
        ):
            old[field] = linux.digest(fixtures.save(f.old.parent, name, {"source": name}))
        fixtures.save(f.old.parent, signing.EVIDENCE, old)
        pin = linux.digest(path)

        def inspect(args, work, **kwargs):
            if args[0] == "/bin/bash":
                self.assertEqual(kwargs["extra"]["PREVIOUS_EVIDENCE_SHA256"], pin)
                for name in linux.REPORTS:
                    self.assertEqual((work / "prior" / name).read_bytes(), f.old.with_name(name).read_bytes())
            return self.job(args, work, **kwargs)

        # The job returns a plain update that omitted the explicitly requested
        # history. Its remaining hashes are consistent and must not suffice.
        with patch.object(build, "run", side_effect=inspect), self.assertRaisesRegex(ValueError, "omitted"):
            build.build_candidate(**self.build_options, previous_evidence_sha256=pin)
        self.assertEqual(self.order, ["cache", "update"])
        self.assertFalse(self.candidate.exists())
        self.order.clear()
        fixtures.save(f.old.parent, signing.REVIEW, {"source": "drift"})
        with self.assertRaisesRegex(ValueError, "Previous report mismatch"):
            build.build_candidate(**self.build_options, previous_evidence_sha256=pin)
        self.assertFalse(self.order)
        self.assertFalse(self.candidate.exists())

    def test_missing_cache_wrong_receipt_and_failed_smoke_never_export(self):
        for step in ("cache", "smoke", "tamper"):

            def fail(args, work, **kwargs):
                if step == "cache":
                    return b""
                if build.SMOKE in args:
                    if step == "tamper":
                        (work / "candidate/codex-rc").write_bytes(b"swapped")
                        return signing.encoded(build.expected_smoke(json.loads(kwargs["data"])))
                    return b"{}"
                return self.job(args, work, **kwargs)

            with (
                self.subTest(step=step),
                patch.object(build, "run", side_effect=fail),
                self.assertRaises(ValueError),
            ):
                build.build_candidate(**self.build_options)
            self.assertFalse(self.candidate.exists())
        self.assertFalse(self.f.output.exists())

    def test_modified_private_snapshot_or_prior_stops_before_smoke(self):
        for name in ("source/rust/src/schema.sql", "prior/codex-rc"):

            def modify(args, work, **kwargs):
                result = self.job(args, work, **kwargs)
                if args[0] == "/bin/bash":
                    path = work / name
                    path.chmod(0o600)
                    path.write_bytes(b"drift")
                return result

            with (
                self.subTest(name=name),
                patch.object(build, "run", side_effect=modify),
                self.assertRaises(ValueError),
            ):
                build.build_candidate(**self.build_options)
            self.assertEqual(self.order[-2:], ["cache", "update"])
            self.assertFalse(self.candidate.exists())

    def test_candidate_output_failure_removes_own_files_and_never_replaces_existing(self):
        f = self.f
        manifest, _ = gate.validate(
            gate.plan(**{k: f.options[k] for k in ("source", "event", "ref", "commit", "baseline")}),
            f.candidate,
            f.old,
            f.archive,
        )
        with self.assertRaises(FileNotFoundError):
            build.export_candidate(f.candidate, self.candidate, f.old, manifest)
        self.assertFalse(self.candidate.exists())
        marker = fixtures.save(self.candidate, "untouched", b"existing")
        with self.assertRaises(FileExistsError):
            build.export_candidate(f.candidate, self.candidate, f.old, manifest)
        self.assertEqual(marker.read_bytes(), b"existing")

    def test_wrong_review_hash_rejected_even_in_consistent_archive(self):
        f = self.f
        evidence = signing.document((f.candidate / signing.EVIDENCE).read_bytes())
        fixtures.save(f.candidate, signing.EVIDENCE, evidence | dict(noticeReviewSha256="1" * 64))
        fixtures.save(
            f.candidate,
            signing.SUMS,
            b"".join(signing.checksum(name, linux.digest(f.candidate / name)) for name in signing.TESTED),
        )
        # Assembly now refuses this metadata itself. Still test the independent
        # publication check on a well-formed archive with both checksums rebuilt.
        with self.assertRaisesRegex(ValueError, "Unbound history reports"):
            linux.assemble(f.candidate, f.candidate, f.sha, f.dist, root=f.repo)
        self.assertFalse((f.candidate / linux.ARCHIVE).exists())
        members, hashes, _ = signing.unpack((f.archive / linux.ARCHIVE).read_bytes())
        members[signing.EVIDENCE] = (f.candidate / signing.EVIDENCE).read_bytes()
        hashes[signing.EVIDENCE] = linux.sha(members[signing.EVIDENCE])
        members[signing.SUMS] = b"".join(signing.checksum(name, hashes[name]) for name in linux.MEMBERS[:-1])
        linux.write_archive(f.candidate, f.candidate / "codex-rc", members)
        signing.unpack((f.candidate / linux.ARCHIVE).read_bytes())
        with self.assertRaisesRegex(ValueError, "build evidence"):
            build.measured(f.candidate, f.old, f.sha, "0.0.4")

    def test_export_uses_the_four_measured_bytes_even_if_the_signing_stage_is_replaced(self):
        f = self.f
        proof = build.build_candidate(**self.build_options)
        f.make_key()
        read_verified = signing.verified_bundle
        delivered = {}

        def replace_stage(bundle, **options):
            plan, files = read_verified(bundle, **options)
            self.assertNotEqual(bundle, f.output)
            for name, original in files.items():
                delivered[name] = original
                (bundle / name).unlink()
                (bundle / name).write_bytes(b"other-job")
            return plan, files

        with patch.object(signing, "verified_bundle", side_effect=replace_stage):
            self.assertEqual(self.sign(proof["testedSha256"]), proof)
        self.assertEqual(len(delivered), 4)
        self.assertEqual({p.name: p.read_bytes() for p in f.output.iterdir()}, delivered)
        signing.verify(f.output, previous=f.old, public_key=self.pub, commit=f.sha, version="0.0.4")

    def test_cli_signs_the_same_bytes_and_redacts_rejections(self):
        f = self.f
        proof = build.build_candidate(**self.build_options)
        f.make_key()
        command = [
            sys.executable,
            "-B",
            build.__file__,
            "sign",
            "--candidate",
            self.candidate,
            "--previous",
            f.old,
            "--commit",
            f.sha,
            "--output",
            f.output,
            "--key",
            f.key,
            "--public-key",
            self.pub,
            "--image",
            IMAGE,
            "--tested-sha256",
        ]
        failed = subprocess.run([*command, "f" * 64], capture_output=True, timeout=30)
        self.assertEqual(failed.returncode, 1)
        self.assertFalse(failed.stdout or f.output.exists())
        self.assertNotIn(os.fsencode(f.tmp), failed.stderr)
        signed = subprocess.run(
            [*command, proof["testedSha256"]], capture_output=True, timeout=30, check=True
        )
        self.assertFalse(signed.stderr)
        self.assertEqual(json.loads(signed.stdout), proof)
        self.assertEqual((f.output / signing.ARCHIVE).read_bytes(), (f.archive / linux.ARCHIVE).read_bytes())

    def test_unsigned_changed_or_other_job_cannot_reach_consumer(self):
        f = self.f
        proof = build.build_candidate(**self.build_options)
        f.make_key()
        for invalid in ("0" * 64, proof["binary"]):
            with self.assertRaisesRegex(ValueError, "test digest|smoke receipt"):
                self.sign(invalid)
            self.assertFalse(f.output.exists())
        self.sign(proof["testedSha256"])
        prepare = Mock(return_value="1" * 64)
        with self.assertRaisesRegex(ValueError, "tested candidate"):
            build.dispatch("user", "publish", **(self.options | dict(prepare=prepare)))
        prepare.return_value = proof["testedSha256"]
        path = f.output / signing.ARCHIVE
        saved = path.read_bytes()
        path.write_bytes(saved + b"changed")
        with self.assertRaises(ValueError):
            build.dispatch("user", "publish", **(self.options | dict(prepare=prepare)))
        path.write_bytes(saved)

        def replace_after_accept(proof, guard):
            path.write_bytes(b"different")
            guard()

        with self.assertRaises(ValueError):
            build.dispatch(
                "user", "publish", **(self.options | dict(prepare=prepare, accept=replace_after_accept))
            )
        self.assertNotIn("accepted", self.order)

    def test_recheck_detects_pid_config_source_and_lock_drift(self):
        for step in ("pid", "config", "commit", "lock"):

            def prepare(request):
                if step == "pid":
                    self.pid += 1
                elif step == "config":
                    self.config.write_bytes(self.config.read_bytes() + b"# drift\n")
                elif step == "commit":
                    commit(self.f.repo, "changed during build")
                else:
                    (self.root / "publish.lock").unlink()
                return "1" * 64

            with self.subTest(step=step), self.assertRaises((ValueError, FileNotFoundError)):
                build.dispatch("user", "publish", **(self.options | dict(prepare=prepare)))
        self.assertFalse(self.order)


if __name__ == "__main__":
    unittest.main()
