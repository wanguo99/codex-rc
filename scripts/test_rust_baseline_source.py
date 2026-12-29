"""F24-154. Synthetic trees, PAX archives and private outputs. No Git process."""

import base64
from contextlib import chdir, redirect_stderr, redirect_stdout
from hashlib import sha1, sha256, sha512
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_baseline_source as web
from rust_previous_commit import BASELINES, DEFAULT, RC1

CURRENT = "a" * 40
VARIABLE = "b" * 40
REF = "refs/tags/v0.0.5"
UNKNOWN = "refs/tags/v0.0.6"
HEAD = ("rev-parse", "--verify", "HEAD^{commit}")
OBJECTS = ("rev-parse", "--path-format=absolute", "--git-path", "objects")
PACKAGE = "frontend/package.json"
LOCK = "frontend/package-lock.json"
SOURCE = "frontend/src/" + "x" * 105 + ".ts"


def fixture():
    package = dict(
        name="codex-rc-web",
        version="0.0.5-rc.1",
        dependencies={"ui": "1.0.0"},
        devDependencies={"@fixture/build": "2.0.0"},
    )
    packages = {"": package}
    for name, version in (package["dependencies"] | package["devDependencies"]).items():
        packages["node_modules/" + name] = dict(
            version=version,
            resolved=f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz",
            integrity="sha512-" + base64.b64encode(sha512(name.encode()).digest()).decode(),
        )
    lock = dict(name=package["name"], version=package["version"], lockfileVersion=3, packages=packages)
    return {
        PACKAGE: json.dumps(package).encode(),
        LOCK: json.dumps(lock).encode(),
        SOURCE: b"export const fixture = 1;\n",
        "frontend/index.html": b"<title>fixture</title>\n",
    }


def listing(files):
    result = bytearray()
    for name, data in files.items():
        oid = sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
        mode = "100755" if name == SOURCE else "100644"
        result.extend(f"{mode} blob {oid} {len(data):7}\t{name}\0".encode())
    return bytes(result)


def archive(files, previous=RC1, extra=()):
    buf = io.BytesIO()
    with tarfile.open(
        fileobj=buf, mode="w:", format=tarfile.PAX_FORMAT, pax_headers={"comment": previous}
    ) as tar:
        rows = [("frontend", tarfile.DIRTYPE, b""), ("frontend/src", tarfile.DIRTYPE, b"")]
        rows.extend((name, tarfile.REGTYPE, data) for name, data in files.items())
        for name, kind, data in [*rows, *extra]:
            item = tarfile.TarInfo(name)
            item.type = kind
            item.mode = 0o775 if name == SOURCE else 0o664
            item.size = len(data)
            if kind in (tarfile.LNKTYPE, tarfile.SYMTYPE):
                item.linkname = PACKAGE
            tar.addfile(item, io.BytesIO(data))
    return buf.getvalue()


class WebBaseline(unittest.TestCase):
    def setUp(self):
        parent = Path(os.environ["TMPDIR"])
        web.repo.directory(parent)
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=parent)))
        self.source = root / "checkout"
        self.objects = self.source / ".git/objects"
        (self.objects / "info").mkdir(mode=0o700, parents=True)
        self.work = root / "work"
        self.work.mkdir(mode=0o700)
        self.output = self.work / "baseline"
        self.enterContext(chdir(self.source))
        self.enterContext(
            patch.dict(
                os.environ,
                TMPDIR=str(self.work),
                GIT_DIR="untrusted",
                GIT_OBJECT_DIRECTORY="untrusted",
                GIT_ALTERNATE_OBJECT_DIRECTORIES="untrusted",
                CODEX_RC_PREVIOUS_COMMIT=CURRENT,
                PREVIOUS_EXE="never-run",
                PREVIOUS_EVIDENCE_SHA256="e" * 64,
                PORTABLE_BASELINE=CURRENT,
                GITHUB_REF=REF,
                GITHUB_EVENT_NAME="workflow_dispatch",
                RUST_WEB_EVENT="workflow_dispatch",
            )
        )
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("Unexpected process")))
        self.enterContext(patch("subprocess.run", side_effect=self.mock_git))
        self.files = fixture()
        self.setup_replies()

    def setup_replies(self, previous=RC1):
        self.calls = []
        self.after_archive = None
        self.tree = ("ls-tree", "-rlz", "--full-tree", previous, "--", "frontend")
        self.archive = ("archive", previous, "frontend")
        self.ancestor = ("merge-base", "--is-ancestor", previous, CURRENT)
        self.replies = {
            ("rev-parse", "--show-toplevel"): os.fsencode(self.source) + b"\n",
            ("rev-parse", "--absolute-git-dir"): os.fsencode(self.source / ".git") + b"\n",
            OBJECTS: os.fsencode(self.objects) + b"\n",
            HEAD: CURRENT.encode() + b"\n",
            ("cat-file", "-t", CURRENT): b"commit\n",
            ("cat-file", "-t", previous): b"commit\n",
            self.ancestor: b"",
            self.tree: listing(self.files),
            self.archive: archive(self.files, previous),
        }

    def mock_git(self, command, *, cwd, env, **kwargs):
        self.assertEqual(command[0], "/usr/bin/git")
        self.assertEqual(cwd, self.source)
        self.assertEqual(env["GIT_ALLOW_PROTOCOL"], "")
        self.assertEqual(env["GIT_NO_LAZY_FETCH"], "1")
        self.assertEqual(env["GIT_NO_REPLACE_OBJECTS"], "1")
        self.assertEqual(env["GIT_OPTIONAL_LOCKS"], "0")
        self.assertEqual(env["GIT_CONFIG_GLOBAL"], os.devnull)
        self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(env["HOME"], str(self.work))
        self.assertNotIn("untrusted", env.values())
        self.assertNotIn("PREVIOUS_EXE", env)
        self.assertNotIn("PREVIOUS_EVIDENCE_SHA256", env)
        self.assertNotIn("RUST_WEB_EVENT", env)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        args = command[1:]
        while args[0] == "-c":
            args = args[2:]
        key = tuple(args)
        self.calls.append(key)
        if key == self.archive and self.after_archive:
            self.after_archive()
        if key[0] == "check-ref-format":
            data = None if ".." in key[1] or "\n" in key[1] else b""
        else:
            data = self.replies[key]
        return subprocess.CompletedProcess(command, int(data is None), data or b"", b"")

    def export(self, **kwargs):
        args = dict(commit=CURRENT, previous_commit=RC1, output=self.output, ref=REF)
        return web.export_frontend(**(args | kwargs))

    def rejected(self, **kwargs):
        with self.assertRaises((ValueError, OSError, tarfile.TarError)):
            self.export(**kwargs)
        self.assertEqual(list(self.work.iterdir()), [])

    def cli(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                web.main([*args, "--output", str(self.output)])
            except SystemExit as exc:
                self.assertNotEqual(exc.code, 0)
                self.assertEqual(stdout.getvalue(), "")
                self.assertTrue(stderr.getvalue())
                return None
        self.assertEqual(stderr.getvalue(), "")
        return json.loads(stdout.getvalue())

    def test_export_exact_tree_and_independently_recompute_evidence(self):
        self.output.mkdir(mode=0o700)
        expected = sha256(self.replies[self.archive]).hexdigest()
        result = self.cli(
            "--ref",
            REF,
            "--commit",
            CURRENT,
            "--previous-commit",
            RC1,
            "--baseline",
            "unused",
            "--archive-sha256",
            expected,
        )
        self.assertEqual(set(self.output.iterdir()), {self.output / "frontend", self.output / web.REPORT})
        self.assertEqual(json.loads((self.output / web.REPORT).read_bytes()), result)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.output / web.REPORT).stat().st_mode), 0o600)
        digest = sha256()
        for name, data in sorted(self.files.items()):
            path = self.output / name
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700 if name == SOURCE else 0o600)
            digest.update(name.removeprefix("frontend/").encode() + b"\0" + sha256(data).digest())
        self.assertEqual(
            result,
            dict(
                format="codex-rc-web-baseline-v1",
                currentCommit=CURRENT,
                previousWebCommit=RC1,
                archiveSha256=expected,
                archivePinned=True,
                selection="pin",
                ref=REF,
                files=len(self.files),
                packageSha256=sha256(self.files[PACKAGE]).hexdigest(),
                lockSha256=sha256(self.files[LOCK]).hexdigest(),
                webSourceSha256=digest.hexdigest(),
                webVersion="0.0.5-rc.1",
            ),
        )
        self.assertEqual(
            self.calls[self.calls.index(HEAD) : self.calls.index(self.archive) + 1],
            [
                HEAD,
                ("check-ref-format", REF),
                ("cat-file", "-t", RC1),
                ("cat-file", "-t", CURRENT),
                self.ancestor,
                self.tree,
                self.archive,
            ],
        )
        self.assertEqual(self.calls.count(HEAD), 2)
        self.assertEqual(self.calls[-1], HEAD)
        self.assertEqual(list(self.work.iterdir()), [self.output])

    def test_all_literal_pins_and_explicit_variable_or_default(self):
        cases = [("--ref", ref, VARIABLE, previous, "pin") for ref, previous in BASELINES.items()]
        cases += [
            ("--branch", "v0.0.5", VARIABLE, VARIABLE, "variable"),
            ("--ref", "refs/heads/v0.0.5-rc.2", VARIABLE, VARIABLE, "variable"),
            ("--ref", REF + "0", VARIABLE, VARIABLE, "variable"),
            ("--ref", "", None, DEFAULT, "default"),
            ("--ref", "", "", DEFAULT, "default"),
        ]
        for index, (key, value, variable, previous, policy) in enumerate(cases):
            with self.subTest(value=value):
                self.output = self.work / f"out-{index}"
                self.setup_replies(previous)
                extra = [] if variable is None else ["--baseline", variable]
                result = self.cli(key, value, "--commit", CURRENT, "--previous-commit", previous, *extra)
                self.assertEqual(result["ref"], value if key == "--ref" else "refs/heads/" + value)
                self.assertEqual(result["previousWebCommit"], previous)
                self.assertEqual(result["selection"], policy)
                self.assertFalse(result["archivePinned"])
                self.assertEqual(self.calls.count(self.archive), 1)

    def test_explicit_event_survives_export_and_handoff(self):
        cases = (
            ("--branch", "feature/task", "workflow_dispatch", None, DEFAULT, "default"),
            ("--ref", "refs/tags/v0.0.5-rc.20", "workflow_dispatch", "", DEFAULT, "default"),
            ("--ref", UNKNOWN, "push", VARIABLE, VARIABLE, "variable"),
            ("--ref", UNKNOWN, "push", DEFAULT, DEFAULT, "variable"),
            ("--ref", "refs/tags/v0.0.3", "push", VARIABLE, DEFAULT, "pin"),
        )
        for index, (route, ref, event, variable, previous, policy) in enumerate(cases):
            with self.subTest(ref=ref, event=event, variable=variable):
                self.output = self.work / f"out-{index}"
                self.setup_replies(previous)
                extra = [] if variable is None else ["--baseline", variable]
                report = self.cli(
                    route, ref, "--event", event, "--commit", CURRENT, "--previous-commit", previous, *extra
                )
                self.assertEqual(report["event"], event)
                self.assertEqual(report["selection"], policy)
                self.assertEqual(report["previousWebCommit"], previous)
                self.assertEqual(self.calls.count(self.ancestor), 1)
                self.assertLess(self.calls.index(self.ancestor), self.calls.index(self.archive))
                receipt = web.digest(self.output / web.REPORT)
                proof = web.check_handoff(self.output, receipt, CURRENT, previous, {"index.html": b"old"})
                self.assertEqual(proof["event"], event)
                self.assertEqual(proof["selection"], policy)

    def test_default_cannot_be_replayed_as_an_unpinned_tag_push(self):
        self.setup_replies(DEFAULT)
        report = self.export(ref=UNKNOWN, previous_commit=DEFAULT, event="workflow_dispatch")
        path = self.output / web.REPORT
        for event in (None, "push", "WORKFLOW_DISPATCH"):
            with self.subTest(event=event):
                changed = dict(report)
                if event is None:
                    del changed["event"]
                else:
                    changed["event"] = event
                path.write_text(json.dumps(changed))
                with self.assertRaises(ValueError):
                    web.check_handoff(self.output, web.digest(path), CURRENT, DEFAULT, {"index.html": b"old"})

    def test_unpinned_ref_needs_explicit_selection_before_any_git_query(self):
        for extra in (
            [],
            ["--event", "push"],
            ["--event", "push", "--baseline", ""],
            ["--event", "push", "--baseline", VARIABLE.upper()],
            ["--event", "push", "--baseline", CURRENT],
            ["--event", "workflow_dispatch", "--baseline", VARIABLE],
            ["--event", "workflow_dispatch", "--event", "push"],
            ["--event", "workflow_dispatch", "--previous-evidence-sha256", "e" * 64],
        ):
            with self.subTest(extra=extra):
                self.assertIsNone(
                    self.cli("--ref", UNKNOWN, "--commit", CURRENT, "--previous-commit", DEFAULT, *extra)
                )
        self.rejected(ref=None, branch="main", previous_commit=DEFAULT)
        self.rejected(ref=UNKNOWN, baseline=VARIABLE, previous_commit=VARIABLE.upper(), event="push")
        self.rejected(ref=UNKNOWN, baseline=CURRENT, previous_commit=CURRENT, event="push")
        self.assertEqual(self.calls, [])

    def test_web_only_build_rechecks_content_and_independent_export_digest(self):
        self.setup_replies(VARIABLE)
        result = self.export(previous_commit=VARIABLE, ref="refs/heads/v0.0.5", baseline=VARIABLE)
        prior = self.output / web.REPORT
        raw = prior.read_bytes()
        built = {"index.html": b"previous", "assets/lazy-12345678.js": b"body"}

        def handoff():
            return web.check_handoff(self.output, sha256(raw).hexdigest(), CURRENT, VARIABLE, built)

        expected = handoff()
        self.assertEqual(expected["previousWebCommit"], VARIABLE)
        self.assertEqual(expected["indexSha256"], sha256(b"previous").hexdigest())
        for folder in ("dist", "node_modules"):
            (self.output / "frontend" / folder).mkdir()
        self.assertEqual(handoff(), expected)
        for name in (SOURCE, PACKAGE, LOCK, web.REPORT):
            with self.subTest(name=name):
                path = self.output / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaises(ValueError):
                    handoff()
                path.write_bytes(original)
        with self.assertRaises(ValueError):
            web.check_handoff(self.output, sha256(raw).hexdigest(), DEFAULT, VARIABLE, built)
        with self.assertRaises(ValueError):
            web.check_handoff(self.output, sha256(raw).hexdigest(), CURRENT, RC1, built)
        built["portable-release.json"] = b"{}"
        with self.assertRaises(ValueError):
            handoff()
        self.assertEqual(json.loads(prior.read_bytes()), result)

    def test_pin_needs_the_real_checked_source_and_locked_web_build(self):
        self.export(archive_sha256=sha256(self.replies[self.archive]).hexdigest())
        receipt = web.digest(self.output / web.REPORT)
        with self.assertRaisesRegex(ValueError, "rc.1"):
            web.check_handoff(self.output, receipt, CURRENT, RC1, {"index.html": b"wrong"})

    def test_wrong_inputs_rejected_before_queries(self):
        for kwargs in [
            dict(ref=None),
            dict(branch="main"),
            dict(ref="v0.0.5"),
            dict(ref=None, branch="refs/tags/v0.0.5"),
            dict(ref=None, branch=""),
            dict(ref="refs/heads/main", baseline=VARIABLE),
            dict(previous_commit=VARIABLE, baseline=VARIABLE),
            dict(commit=RC1),
            dict(commit=CURRENT.upper()),
            dict(commit="HEAD"),
            dict(previous_commit=RC1[:12]),
            dict(previous_commit="other:frontend"),
            dict(archive_sha256="a" * 63),
            dict(archive_sha256="A" * 64),
        ]:
            with self.subTest(kwargs=kwargs):
                self.rejected(**kwargs)
        for variant in [
            [],
            ["--ref", REF, "--branch", "main"],
            ["--ref", REF, "--base", VARIABLE],
            ["--ref", REF, "--previous-exe", "never-run"],
        ]:
            self.assertIsNone(self.cli("--commit", CURRENT, "--previous-commit", RC1, *variant))
        self.assertEqual(self.calls, [])

    def test_repeated_source_arguments_cannot_silently_change_policy(self):
        for extra in (
            ("--ref", REF),
            ("--commit", CURRENT),
            ("--previous-commit", RC1),
            ("--baseline", VARIABLE, "--baseline", ""),
            ("--archive-sha256", "a" * 64, "--archive-sha256", "b" * 64),
        ):
            with self.subTest(extra=extra):
                self.assertIsNone(
                    self.cli("--ref", REF, "--commit", CURRENT, "--previous-commit", RC1, *extra)
                )
        self.assertEqual(self.calls, [])

    def test_local_repository_and_strict_ancestry_before_archive(self):
        for key, value in (
            (HEAD, VARIABLE.encode()),
            (HEAD, None),
            (("rev-parse", "--show-toplevel"), b"/other"),
            (("rev-parse", "--absolute-git-dir"), b"/elsewhere"),
            (OBJECTS, b"/other/objects"),
            (("cat-file", "-t", CURRENT), None),
            (("cat-file", "-t", CURRENT), b"tag\n"),
            (("cat-file", "-t", RC1), None),
            (("cat-file", "-t", RC1), b"tag\n"),
            (self.ancestor, None),
        ):
            with self.subTest(query=key), patch.dict(self.replies, {key: value}):
                self.rejected()
        self.rejected(ref="refs/heads/bad..branch", baseline=RC1)
        self.assertNotIn(self.tree, self.calls)
        self.assertNotIn(self.archive, self.calls)

    def test_selected_variable_is_not_proof_of_ancestry(self):
        self.setup_replies(VARIABLE)
        self.replies[self.ancestor] = None
        self.rejected(ref=UNKNOWN, baseline=VARIABLE, previous_commit=VARIABLE, event="push")
        self.assertEqual(self.calls[-1], self.ancestor)
        self.assertNotIn(self.tree, self.calls)
        self.assertNotIn(self.archive, self.calls)

    def test_alternate_object_sources_and_redirected_object_directory(self):
        for name in ("objects/info/alternates", "commondir", "info/grafts"):
            with self.subTest(name=name):
                alternate = self.source / ".git" / name
                alternate.parent.mkdir(mode=0o700, exist_ok=True)
                alternate.write_bytes(b"fixture")
                self.rejected()
                alternate.unlink()
        other = self.objects.with_name("other")
        self.objects.rename(other)
        self.objects.symlink_to(other)
        self.rejected()
        self.assertNotIn(self.tree, self.calls)

    def test_pack_or_loose_object_cannot_redirect_to_a_different_store(self):
        pack = self.objects / "pack"
        pack.mkdir(mode=0o700)
        for entry, target in ((self.objects / "ab", self.work), (pack / "fixture.pack", self.work / "file")):
            with self.subTest(entry=entry):
                entry.symlink_to(target)
                self.rejected()
                entry.unlink()
        self.assertEqual(self.calls, [])

    def test_unsafe_git_types_paths_and_duplicate_blobs_never_request_archive(self):
        tree = self.replies[self.tree]
        invalid = [
            tree.replace(b"100644 blob", b"160000 commit", 1),
            tree.replace(b"100644 blob", b"120000 blob", 1),
            tree.replace(b"100644 blob", b"040000 tree", 1),
            tree.replace(b"100644 blob", b"100644 blob x", 1),
            tree + tree,
            tree[:-1],
            b"",
        ]
        for name in (
            "../outside",
            "frontend/../escape",
            "frontend/.git/index",
            "frontend//file",
            "frontend/./file",
            "frontend/x\\file",
            "frontend/x\nfile",
            "/frontend/absolute",
            "frontend2/unrelated",
            "backend/file",
        ):
            invalid.append(tree + listing({name: b"ignored"}))
        for value in invalid:
            with self.subTest(value=value[-65:]), patch.dict(self.replies, {self.tree: value}):
                self.rejected()
        self.assertNotIn(self.archive, self.calls)

    def test_file_count_and_size_limits_checked_before_archive(self):
        for limit in ("MAX_FILES", "MAX_BYTES"):
            with self.subTest(limit=limit), patch.object(web, limit, 1):
                self.rejected()
        self.assertNotIn(self.archive, self.calls)

    def test_hash_is_over_original_tar_and_missing_or_bad_commit_is_refused(self):
        raw = self.replies[self.archive]
        # The same source tree with different zero padding is a distinct input.
        expected = sha256(raw + bytes(512)).hexdigest()
        self.rejected(archive_sha256=expected)
        for value in (
            raw + b"x" * 512,
            raw + raw,
            raw[:1200],
            raw.rstrip(b"\0"),
            b"invalid",
            archive(self.files, VARIABLE),
            archive(self.files, ""),
        ):
            with self.subTest(size=len(value)), patch.dict(self.replies, {self.archive: value}):
                self.rejected(archive_sha256=sha256(value).hexdigest())

    def test_links_special_members_duplicate_and_extra_paths_leave_no_output(self):
        for name, kind in (
            ("frontend/link", tarfile.SYMTYPE),
            ("frontend/hard", tarfile.LNKTYPE),
            ("frontend/pipe", tarfile.FIFOTYPE),
            ("frontend/node", tarfile.CHRTYPE),
            (LOCK, tarfile.REGTYPE),
            ("frontend/src", tarfile.DIRTYPE),
            ("frontend/extra", tarfile.REGTYPE),
            ("frontend/submodule", tarfile.DIRTYPE),
            ("frontend/../outside", tarfile.REGTYPE),
            ("/frontend/other", tarfile.REGTYPE),
            ("backend/other", tarfile.REGTYPE),
            ("frontend\\wrong", tarfile.REGTYPE),
        ):
            with self.subTest(name=name, kind=kind):
                self.replies[self.archive] = archive(self.files, extra=[(name, kind, b"")])
                self.rejected()
        self.assertEqual(list(self.source.iterdir()), [self.source / ".git"])

    def test_archive_must_match_every_tracked_blob_even_if_digest_matches(self):
        dropped = {name: data for name, data in self.files.items() if name != SOURCE}
        for value in (
            archive(dropped),
            archive({**self.files, SOURCE: b"x" * len(self.files[SOURCE])}),
            archive({**self.files, SOURCE: b"changed"}),
            archive(dropped, extra=[(SOURCE, tarfile.SYMTYPE, b"")]),
            archive(dropped, extra=[(SOURCE, tarfile.DIRTYPE, b"")]),
        ):
            with self.subTest(size=len(value)), patch.dict(self.replies, {self.archive: value}):
                self.rejected(archive_sha256=sha256(value).hexdigest())

    def test_missing_non_object_and_duplicate_json_dependency_inputs(self):
        for name in (PACKAGE, LOCK):
            for value in (None, b"", b"[]", b"\xff", self.files[name][:-1] + b',"version":"0.0.5-rc.1"}'):
                with self.subTest(name=name, empty=not value):
                    self.files = fixture()
                    if value is None:
                        del self.files[name]
                    else:
                        self.files[name] = value
                    self.setup_replies()
                    self.rejected()

    def test_lock_and_package_must_agree_before_handoff(self):
        for keys, value in (
            (["name"], "another"),
            (["version"], "1.0.0"),
            (["lockfileVersion"], 1),
            (["packages"], []),
            (["packages", ""], None),
            (["packages", "", "version"], "1.0.0"),
            (["packages", "", "license"], "different"),
            (["packages", "", "dependencies"], {}),
            (["packages", "", "devDependencies"], {}),
            (["packages", "node_modules/ui"], None),
            (["packages", "node_modules/ui", "version"], "9.0.0"),
            (["packages", "node_modules/@fixture/build", "link"], True),
            (["packages", "node_modules/ui", "resolved"], "file:../outside"),
            (["packages", "node_modules/ui", "integrity"], "sha512-YQ=="),
            (["packages", "node_modules/../outside"], {}),
        ):
            with self.subTest(keys=keys):
                lock = json.loads(fixture()[LOCK])
                part = lock
                for key in keys[:-1]:
                    part = part[key]
                part[keys[-1]] = value
                self.files[LOCK] = json.dumps(lock).encode()
                self.setup_replies()
                self.rejected()

    def test_public_rc1_cannot_be_replaced_with_a_different_matching_package_pair(self):
        for name in (PACKAGE, LOCK):
            self.files[name] = self.files[name].replace(b"0.0.5-rc.1", b"0.0.5")
        self.setup_replies()
        self.rejected()

    def test_output_must_be_private_empty_and_under_the_scratch_root(self):
        other = self.work.parent / "other"
        other.mkdir(mode=0o700)
        for destination in (other, self.work / ".." / "other", Path("relative")):
            with self.subTest(destination=destination):
                self.rejected(output=destination)
        self.output.symlink_to(other)
        with self.assertRaises(ValueError):
            self.export()
        self.assertEqual(list(other.iterdir()), [])
        self.output.unlink()
        self.output.mkdir(mode=0o700)
        self.output.chmod(0o755)
        with self.assertRaises(ValueError):
            self.export()
        self.output.chmod(0o700)
        marker = self.output / "keep"
        marker.write_bytes(b"other")
        with self.assertRaises(ValueError):
            self.export()
        self.assertEqual(marker.read_bytes(), b"other")
        self.assertEqual(list(self.output.iterdir()), [marker])
        self.assertEqual(self.calls, [])

    def test_checkout_change_and_output_arrival_during_archive(self):
        self.after_archive = lambda: self.replies.update({HEAD: VARIABLE.encode()})
        self.rejected()
        self.setup_replies()

        def populate():
            self.output.mkdir(mode=0o700)
            (self.output / "keep").write_bytes(b"other")

        self.after_archive = populate
        with self.assertRaises(ValueError):
            self.export()
        self.assertEqual((self.output / "keep").read_bytes(), b"other")
        self.assertEqual(list(self.work.iterdir()), [self.output])
        self.assertFalse((self.output / web.REPORT).exists())

    def test_write_and_rename_failures_discard_stage_and_preserve_empty_destination(self):
        self.output.mkdir(mode=0o700)
        original = web.write_new

        def interrupt(path, *args):
            if path.name == web.REPORT:
                self.assertTrue((path.parent / SOURCE).is_file())
                self.assertEqual(list(self.output.iterdir()), [])
                raise OSError("fixture")
            original(path, *args)

        for fault in (
            patch.object(web, "write_new", interrupt),
            patch.object(Path, "rename", side_effect=OSError),
        ):
            before = self.output.stat()
            with fault, self.assertRaises(OSError):
                self.export()
            self.assertTrue(os.path.samestat(self.output.stat(), before))
            self.assertEqual(list(self.output.iterdir()), [])
            self.assertEqual(list(self.work.iterdir()), [self.output])

    def test_missing_changed_or_linked_staged_files_never_reach_handoff(self):
        original = web.write_new

        def damage(path, *args):
            original(path, *args)
            if path.name == web.REPORT:
                change(path.parent, path.parent / SOURCE)

        for change in (
            lambda root, path: path.unlink(),
            lambda root, path: path.write_bytes(b"changed"),
            lambda root, path: path.chmod(0o644),
            lambda root, path: (root / web.REPORT).write_bytes(b"{}"),
            lambda root, path: (root / "other").write_bytes(b"extra"),
            lambda root, path: (root / "extra").hardlink_to(path),
            lambda root, path: (path.unlink(), path.symlink_to(root / PACKAGE)),
        ):
            with self.subTest(change=change), patch.object(web, "write_new", damage):
                self.rejected()

    def test_completed_output_cannot_be_overwritten_or_reused_as_an_update(self):
        self.export()
        report = (self.output / web.REPORT).read_bytes()
        self.assertIsNone(self.cli("--ref", REF, "--commit", CURRENT, "--previous-commit", RC1))
        self.assertIsNone(
            self.cli(
                "--ref", REF, "--commit", CURRENT, "--previous-commit", RC1, "--previous-exe", "never-run"
            )
        )
        self.assertEqual((self.output / web.REPORT).read_bytes(), report)
        self.assertFalse((self.output / "codex-rc").exists())
        self.assertFalse((self.output / "package-info.json").exists())


if __name__ == "__main__":
    unittest.main()
