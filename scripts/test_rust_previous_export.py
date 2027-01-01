"""Synthetic offline predecessor exports. No executable or service is started."""

import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_previous_export as loader
from rust_previous_export import PreviousExport, load_previous

PREVIOUS = "b" * 40
EARLIER = "a" * 40
OTHER = "c" * 40
WRONG = "d" * 64
INDEX = "index.html"
MANIFEST = "portable-release.json"
ENTRY = "assets/app-12345678.js"
COMMON = "assets/common-87654321.js"
OLD = "assets/old-11111111.css"
OLDER = "assets/older-22222222.js"
OLDEST = "assets/oldest-33333333.svg"
STAMP = f'<meta name="codex-rc-build" content="{PREVIOUS}">\n'.encode()
BINARY = b"synthetic bytes, never execute"
EVIDENCE = "build-evidence.json"
INFO = "package-info.json"
INVENTORY = "component-inventory.json"
REVIEW = "notice-review.json"
PINS = {INFO: "packageInfoSha256", INVENTORY: "componentInventorySha256", REVIEW: "noticeReviewSha256"}


def digest(data):
    return sha256(data).hexdigest()


def encoded(document):
    return (json.dumps(document, indent=2) + "\n").encode()


def tree_digest(files):
    tree = sha256()
    for name, data in sorted(files.items()):
        tree.update(name.encode() + b"\0" + sha256(data).digest())
    return tree.hexdigest()


def representations(name, letter):
    body = letter * 1024
    # Node's brotliCompressSync(Buffer.alloc(1024, letter)) for the two fixture inputs.
    br = {b"a": "1bff03f825c2a2b1402037", b"b": "1bff03f825c4a2b1402037"}
    return {name: body, name + ".br": bytes.fromhex(br[letter]), name + ".gz": gzip.compress(body, mtime=0)}


def workbench(depth=1, *, same=False):
    clean = {
        INDEX: f'<head><script src="/{ENTRY}"></script></head>'.encode(),
        "sw.js": b"worker",
        "assets/boot.js": b"bootstrap",
        COMMON: b"shared",
        **representations(ENTRY, b"b"),
    }
    files = clean.copy()
    files[INDEX] = clean[INDEX].replace(b"</head>", STAMP + b"</head>")
    generations = [representations(OLD, b"a"), {OLDER: b"older"}, {OLDEST: b"oldest"}]
    past = [OLD, OLDER, OLDEST][:depth]
    for group in generations[:depth]:
        files.update(group)

    def rows(names):
        return [
            dict(name=Path(path).name, bytes=len(files[path]), sha256=digest(files[path]))
            for path in sorted(names)
        ]

    manifest = dict(
        format=1,
        commit=PREVIOUS,
        previousCommit=EARLIER,
        previousIndexSha256=digest(b"earlier index"),
        currentIndexSha256=digest(files[INDEX]),
        retained=rows(past),
        shared=rows([COMMON, ENTRY] if same or not past else [COMMON]),
        assetHistory=[sorted([Path(COMMON).name, Path(name).name]) for name in past],
    )
    files[MANIFEST] = encoded(manifest)
    return files, clean


def reports(files, profile, legacy):
    hashes = {path: digest(body) for path, body in files.items()}
    manifest = json.loads(files[MANIFEST]) if MANIFEST in files else {"retained": [], "shared": []}
    info = dict(
        os="linux",
        arch="x86_64",
        apiVersion=2,
        coreSessionsOnly=True,
        version="0.0.4",
        webVersion="0.0.5",
        schemaVersion=25,
        sqliteVersion="3.50.1",
        commit=PREVIOUS,
        rustCommit=PREVIOUS,
        webCommit=PREVIOUS,
        buildProfile=profile,
        frontendFiles=len(files),
        frontendSha256=tree_digest(files),
        exampleSha256=digest(b"example"),
        updateKeySha256=digest(b"public"),
    )
    if not legacy:
        info["currentIndexSha256"] = hashes[INDEX]
    identity = dict(
        packageSha256=digest(BINARY), commit=PREVIOUS, previousCommit=EARLIER, requiresManualReview=True
    )
    current = dict(
        version=info["webVersion"],
        indexSha256=hashes[INDEX],
        lockSha256=digest(b"lock"),
        encoded=sum(name.endswith((".br", ".gz")) for name in files),
    )
    prior = dict(version="0.0.5-rc.1", indexSha256=digest(b"earlier index"), lockSha256=digest(b"old lock"))
    inventory = dict(
        **identity,
        packageBytes=len(BINARY),
        embedded=hashes,
        frontend={"current": current, "previous": prior},
        previousAssets={
            "assets/" + row["name"]: group for group in ("shared", "retained") for row in manifest[group]
        },
        webCode={key: value for key, value in hashes.items() if key.endswith((".js", ".css"))},
        fonts={},
        notices={},
    )
    review = dict(**identity, missingTexts=[])
    evidence = dict(sourceCommit=PREVIOUS, profile=profile, binarySha256=digest(BINARY), release=False)
    if profile == "package":
        evidence["webBaseline"] = dict(
            currentCommit=PREVIOUS,
            previousWebCommit=EARLIER,
            indexSha256=prior["indexSha256"],
            lockSha256=prior["lockSha256"],
            webVersion=prior["version"],
            webSourceSha256=digest(b"source"),
            archiveSha256=digest(b"archive"),
            frontendSha256=digest(b"baseline"),
        )
    else:
        evidence.update(previousCommit=EARLIER, previousBinarySha256=digest(b"older program"))
    return {INFO: info, INVENTORY: inventory, REVIEW: review, EVIDENCE: evidence}


def history_changes(files, *, same=False, parent=EARLIER, actual=None):
    """A previous update measured both the unstamped rebuild and the installed index."""
    groups = json.loads(files[MANIFEST])["assetHistory"]
    sources = []
    changes = [
        ((EVIDENCE, "previousEvidenceSha256"), digest(b"independently measured older evidence")),
        ((EVIDENCE, "previousPackageInfoSha256"), digest(b"older package info")),
        ((INVENTORY, "previousIndexSha256"), actual or digest(b"earlier index")),
        ((INVENTORY, "frontend", "previous", "indexSha256"), digest(b"earlier clean rebuild")),
        ((INVENTORY, "assetHistory"), groups),
        ((INVENTORY, "historySources"), sources),
    ]
    if groups and not same:
        sources.append({"tag": "previous", "commit": parent})
    for number in range(1, len(groups) - len(sources) + 1):
        tag = f"history{number}"
        revision = "cde"[number - 1] * 40
        sources.append({"tag": tag, "commit": revision})
        web = dict(version="0.0.4", indexSha256=digest(revision.encode()), lockSha256=digest(tag.encode()))
        changes.append(((INVENTORY, "frontend", tag), web))
    return changes


def snapshot(work):
    return {p.relative_to(work): p.read_bytes() for p in work.rglob("*") if p.is_file()}


class PreviousExportTests(unittest.TestCase):
    def setUp(self):
        self.scratch = loader.linux.offline()
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("Unexpected process")))

    def stage(self, files, clean, *, profile="update", legacy=False, changes=()):
        work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.scratch, prefix="previous-")))
        for folder, tree in (("exported", files), ("previous/frontend/dist", clean)):
            for name, body in tree.items():
                path = work / folder / name
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                path.write_bytes(body)
        prior = work / "previous"
        (prior / "codex-rc").write_bytes(BINARY)
        docs = reports(files, profile, legacy)
        # Reseal deliberately inconsistent metadata so inner checks must notice it.
        for keys, value in changes:
            current = docs
            for key in keys[:-1]:
                current = current[key]
            current[keys[-1]] = value
        for name, field in PINS.items():
            raw = encoded(docs[name])
            (prior / name).write_bytes(raw)
            docs[EVIDENCE].setdefault(field, digest(raw))
            if name == INFO:
                (work / "observed.json").write_bytes(raw)
        evidence = encoded(docs[EVIDENCE])
        (prior / EVIDENCE).write_bytes(evidence)
        return work, digest(evidence)

    def reject(self, work, pin):
        with self.assertRaises(ValueError):
            load_previous(work, PREVIOUS, pin)

    def test_exact_single_shared_only_and_multi_generation_exports_are_read_only(self):
        for depth, same in [(0, True), (1, False), (1, True), (2, False), (3, False)]:
            for legacy in (False, True):
                with self.subTest(depth=depth, same=same, legacy=legacy):
                    files, clean = workbench(depth, same=same)
                    changes = history_changes(files, same=same) if depth and (same or depth > 1) else []
                    work, pin = self.stage(files, clean, legacy=legacy, changes=changes)
                    before = snapshot(work)
                    result = load_previous(work, PREVIOUS, pin)
                    self.assertIsInstance(result, PreviousExport)
                    self.assertEqual(result.files, files)
                    self.assertEqual(result.manifest, json.loads(files[MANIFEST]))
                    self.assertEqual(
                        result.inventory, json.loads((work / "previous" / INVENTORY).read_bytes())
                    )
                    self.assertEqual(result.review, json.loads((work / "previous" / REVIEW).read_bytes()))
                    self.assertEqual(result, load_previous(work, PREVIOUS, pin))
                    self.assertEqual(snapshot(work), before)

    def test_chained_updates_pin_the_installed_index_even_for_backend_only_generations(self):
        for depth in range(4):
            for same in (False, True) if depth else (True,):
                files, clean = workbench(depth, same=same)
                for legacy in (True, False):
                    with self.subTest(depth=depth, same=same, legacy=legacy):
                        edits = history_changes(files, same=same)
                        work, pin = self.stage(files, clean, legacy=legacy, changes=edits)
                        result = load_previous(work, PREVIOUS, pin)
                        inv = result.inventory
                        self.assertEqual(inv["previousIndexSha256"], result.manifest["previousIndexSha256"])
                        self.assertNotEqual(
                            inv["previousIndexSha256"], inv["frontend"]["previous"]["indexSha256"]
                        )
                        self.assertEqual(inv["assetHistory"], result.manifest["assetHistory"])
                        self.assertEqual(len(inv["historySources"]), depth)
                        if depth:
                            expected = "history1" if same else "previous"
                            self.assertEqual(inv["historySources"][0]["tag"], expected)
                        self.assertEqual(result.files, files)

    def test_chained_measurements_cannot_downgrade_or_exchange_the_two_digests(self):
        files, clean = workbench(2)
        valid = history_changes(files)
        for keys, value in (
            ((EVIDENCE, "previousEvidenceSha256"), None),
            ((EVIDENCE, "previousEvidenceSha256"), ""),
            ((EVIDENCE, "previousEvidenceSha256"), WRONG.upper()),
            ((EVIDENCE, "previousPackageInfoSha256"), ""),
            ((EVIDENCE, "previousPackageInfoSha256"), None),
            ((EVIDENCE, "previousPackageInfoSha256"), WRONG.upper()),
            ((INVENTORY, "previousIndexSha256"), digest(b"earlier clean rebuild")),
            ((INVENTORY, "previousIndexSha256"), WRONG),
            ((INVENTORY, "frontend", "previous", "indexSha256"), "invalid"),
            ((INFO, "previousIndexSha256"), digest(b"earlier clean rebuild")),
            ((INVENTORY, "assetHistory"), []),
            ((INVENTORY, "assetHistory"), json.loads(files[MANIFEST])["assetHistory"][::-1]),
        ):
            with self.subTest(keys=keys, value=value):
                self.reject(*self.stage(files, clean, changes=[*valid, (keys, value)]))
        for key in (
            "previousEvidenceSha256",
            "previousPackageInfoSha256",
            "previousIndexSha256",
            "assetHistory",
            "historySources",
        ):
            with self.subTest(missing=key):
                edits = [(path, value) for path, value in valid if path[-1] != key]
                self.reject(*self.stage(files, clean, changes=edits))
        # The old format must still bind the direct, clean predecessor even
        # when an extraneous top-level field happens to match the manifest.
        files, clean = workbench()
        self.reject(
            *self.stage(
                files,
                clean,
                changes=[
                    ((INVENTORY, "previousIndexSha256"), digest(b"earlier index")),
                    ((INVENTORY, "frontend", "previous", "indexSha256"), WRONG),
                ],
            )
        )
        self.reject(
            *self.stage(
                files,
                clean,
                profile="package",
                changes=[
                    ((EVIDENCE, "previousEvidenceSha256"), digest(b"irrelevant")),
                ],
            )
        )

    def test_fully_shared_active_set_can_have_a_larger_direct_or_smaller_older_source(self):
        # A direct predecessor can also contain a since-removed file. In a
        # backend-only update an older subset can survive with no retained file.
        for direct in (True, False):
            files, clean = workbench(int(direct), same=True)
            manifest = json.loads(files[MANIFEST])
            names = [COMMON, ENTRY, OLD] if direct else [COMMON]
            manifest["assetHistory"] = [sorted(Path(path).name for path in names)]
            earlier = b"<head></head>"
            marker = STAMP.replace(PREVIOUS.encode(), EARLIER.encode())
            actual = digest(earlier.replace(b"</head>", marker + b"</head>"))
            manifest["previousIndexSha256"] = actual
            files[MANIFEST] = encoded(manifest)
            edits = history_changes(files, same=not direct, actual=actual)
            edits.append(((INVENTORY, "frontend", "previous", "indexSha256"), digest(earlier)))
            with self.subTest(direct=direct):
                work, pin = self.stage(files, clean, changes=edits)
                result = load_previous(work, PREVIOUS, pin)
                self.assertEqual(result.manifest, manifest)
                self.assertEqual(result.files, files)
                self.assertEqual(result.inventory["previousIndexSha256"], actual)
                edits.append(((INVENTORY, "previousIndexSha256"), digest(earlier)))
                self.reject(*self.stage(files, clean, changes=edits))

    def test_legacy_receipts_can_only_explain_the_direct_generation(self):
        for depth, same in ((1, True), (2, False), (3, True)):
            files, clean = workbench(depth, same=same)
            for profile in ("update", "package"):
                with self.subTest(depth=depth, same=same, profile=profile):
                    # Strip the entire chain, restoring even the old matching
                    # direct index digest and issuing new outer report pins.
                    self.reject(*self.stage(files, clean, legacy=True, profile=profile))

    def test_history_sources_require_exact_order_unique_commits_and_matching_frontends(self):
        files, clean = workbench(3)
        valid = history_changes(files)
        first = {"tag": "previous", "commit": EARLIER}
        next_one = {"tag": "history1", "commit": OTHER}
        last = {"tag": "history2", "commit": "d" * 40}
        for rows in (
            None,
            [],
            [first, next_one],
            [first, next_one, last, {"tag": "history3", "commit": "e" * 40}],
            [first, last, next_one],
            [next_one, first, last],
            [first | {"commit": "e" * 40}, next_one, last],
            [first, None, last],
            [first, next_one | {"extra": "unexpected"}, last],
            [first, next_one | {"tag": "current"}, last],
            [first, next_one | {"tag": "history2"}, last],
            [first, next_one | {"commit": "invalid"}, last],
            [first, next_one | {"commit": PREVIOUS}, last],
            [first, next_one | {"commit": EARLIER}, last],
            [first, next_one, last | {"commit": OTHER}],
        ):
            with self.subTest(rows=rows):
                self.reject(
                    *self.stage(files, clean, changes=[*valid, ((INVENTORY, "historySources"), rows)])
                )
        for keys, value in (
            ((INVENTORY, "frontend", "history1"), None),
            ((INVENTORY, "frontend", "history1", "commit"), EARLIER),
            ((INVENTORY, "frontend", "history2", "indexSha256"), WRONG.upper()),
            ((INVENTORY, "frontend", "history3"), {}),
            ((REVIEW, "historySources"), [first]),
        ):
            with self.subTest(keys=keys):
                self.reject(*self.stage(files, clean, changes=[*valid, (keys, value)]))
        self.reject(*self.stage(files, clean, changes=[(k, v) for k, v in valid if k[-1] != "history1"]))
        # Missing or invented direct predecessors must contradict the shared set.
        self.reject(*self.stage(files, clean, changes=history_changes(files, same=True)))
        files, clean = workbench(2, same=True)
        self.reject(*self.stage(files, clean, changes=history_changes(files)))

    def test_independent_pin_and_commit_are_mandatory(self):
        work, pin = self.stage(*workbench())
        for commit, value in (
            (OTHER, pin),
            (PREVIOUS.upper(), pin),
            (PREVIOUS[:-1], pin),
            (PREVIOUS, WRONG),
            (PREVIOUS, pin.upper()),
            (PREVIOUS, pin + "\n"),
            (PREVIOUS, None),
            (None, pin),
        ):
            with self.subTest(commit=commit, pin=value), self.assertRaises(ValueError):
                load_previous(work, commit, value)

    def test_all_materials_and_observation_bound_as_raw_bytes(self):
        for name in ("codex-rc", INFO, INVENTORY, REVIEW, EVIDENCE, "observed.json"):
            with self.subTest(name=name):
                work, pin = self.stage(*workbench())
                path = work / name if name == "observed.json" else work / "previous" / name
                path.write_bytes(path.read_bytes() + b"\n")
                self.reject(work, pin)
                path.unlink()
                self.reject(work, pin)

    def test_invalid_origin_bindings_even_with_matching_receipt_digests(self):
        for keys, value in (
            ((EVIDENCE, "sourceCommit"), OTHER),
            ((EVIDENCE, "trackedSourceModified"), True),
            ((EVIDENCE, "profile"), "package"),
            ((EVIDENCE, "previousCommit"), OTHER),
            ((EVIDENCE, "previousBinarySha256"), "short"),
            ((EVIDENCE, "webBaseline"), {}),
            ((INFO, "commit"), OTHER),
            ((INFO, "webCommit"), OTHER),
            ((INFO, "rustCommit"), OTHER),
            ((INFO, "arch"), "aarch64"),
            ((INFO, "apiVersion"), 2.0),
            ((INFO, "coreSessionsOnly"), False),
            ((INFO, "frontendSha256"), WRONG),
            ((INFO, "frontendFiles"), 1),
            ((INFO, "currentIndexSha256"), None),
            ((INFO, "currentIndexSha256"), WRONG),
            ((INFO, "previousIndexSha256"), WRONG),
            ((INFO, "previousCommit"), OTHER),
            ((INVENTORY, "packageBytes"), 0),
            ((INVENTORY, "previousAssets"), {}),
            ((INVENTORY, "frontend", "current", "indexSha256"), WRONG),
            ((INVENTORY, "frontend", "previous", "indexSha256"), WRONG),
            ((INVENTORY, "frontend", "current", "version"), "0"),
            ((INVENTORY, "frontend", "current", "encoded"), 1),
            ((INVENTORY, "webCode"), {}),
            ((REVIEW, "missingTexts"), ["missing"]),
        ):
            with self.subTest(keys=keys):
                self.reject(*self.stage(*workbench(), changes=[(keys, value)]))
        for name in (INVENTORY, REVIEW):
            for key, value in (
                ("commit", OTHER),
                ("previousCommit", OTHER),
                ("packageSha256", WRONG),
                ("requiresManualReview", False),
            ):
                with self.subTest(name=name, key=key):
                    self.reject(*self.stage(*workbench(), changes=[((name, key), value)]))

    def test_public_web_baseline_cannot_substitute_an_executable_chain(self):
        files, clean = workbench()
        work, pin = self.stage(files, clean, profile="package")
        self.assertEqual(load_previous(work, PREVIOUS, pin).files, files)
        for keys, value in (
            (("previousCommit",), EARLIER),
            (("previousBinarySha256",), WRONG),
            (("webBaseline", "previousWebCommit"), OTHER),
            (("webBaseline", "currentCommit"), OTHER),
            (("webBaseline", "indexSha256"), WRONG),
            (("webBaseline", "lockSha256"), WRONG),
            (("webBaseline", "archiveSha256"), "invalid"),
        ):
            with self.subTest(keys=keys):
                self.reject(
                    *self.stage(files, clean, profile="package", changes=[((EVIDENCE, *keys), value)])
                )

    def test_export_has_to_match_every_embedded_hash_including_optional_encodings(self):
        files, clean = workbench(2)
        valid = history_changes(files)
        for name in files:
            with self.subTest(name=name):
                changes = [*valid, ((INVENTORY, "embedded", name), WRONG)]
                self.reject(*self.stage(files, clean, legacy=True, changes=changes))
        for name in (OLD, OLD + ".gz", OLD + ".br", ENTRY + ".gz", MANIFEST, "sw.js"):
            with self.subTest(name=name):
                work, pin = self.stage(files, clean, legacy=True, changes=valid)
                path = work / "exported" / name
                path.write_bytes(path.read_bytes() + b"\n")
                self.reject(work, pin)
                path.unlink()
                self.reject(work, pin)
        self.reject(*self.stage(files, clean, changes=[*valid, ((INVENTORY, "embedded", "extra"), WRONG)]))

    def test_missing_old_variants_are_allowed_but_only_bound_js_css_can_own_them(self):
        files, clean = workbench(3)
        valid = history_changes(files)
        for suffix in (".br", ".gz"):
            del files[OLD + suffix]
            work, pin = self.stage(files, clean, changes=valid)
            self.assertEqual(load_previous(work, PREVIOUS, pin).files, files)
        for owner in (OLDEST, "assets/boot.js", "assets/missing-11111111.js", OLD + ".br", INDEX):
            with self.subTest(owner=owner):
                self.reject(*self.stage(files | {owner + ".gz": files[ENTRY + ".gz"]}, clean, changes=valid))

    def test_clean_rebuild_is_exact_even_for_non_fingerprinted_files_and_active_encodings(self):
        files, clean = workbench(3)
        valid = history_changes(files)
        for name, data in clean.items():
            with self.subTest(name=name):
                self.reject(*self.stage(files, clean | {name: data + b"\n"}, changes=valid))
        for name in (OLD, OLD + ".gz", OLDER, OLDEST, MANIFEST):
            with self.subTest(name=name):
                self.reject(*self.stage(files, clean | {name: files[name]}, changes=valid))
        self.reject(*self.stage(files, clean | {"extra.js": b"unexpected"}, changes=valid))
        self.reject(*self.stage(files | {"assets/other-12345678.js": b"unexpected"}, clean, changes=valid))
        self.reject(*self.stage(files | {"assets/old.js": b"legacy mutable input"}, clean, changes=valid))
        self.reject(*self.stage(files, files, changes=valid))

    def test_no_unstamped_path_or_approximate_index_fallback(self):
        files, clean = workbench()
        self.reject(*self.stage(clean, clean, legacy=True))
        self.reject(*self.stage({k: v for k, v in files.items() if k != MANIFEST}, clean))
        index = files[INDEX]
        for bad in (
            clean[INDEX],
            index.replace(STAMP, STAMP * 2),
            index.replace(STAMP, STAMP + b" "),
            index.replace(b"\n</head>", b"\r\n</head>"),
            index.replace(PREVIOUS.encode(), OTHER.encode()),
            index.replace(STAMP, b"") + STAMP,
            index + b" ",
            index + b"<!-- Codex-RC-Build -->",
        ):
            with self.subTest(index=bad):
                report = json.loads(files[MANIFEST])
                report["currentIndexSha256"] = digest(bad)
                self.reject(*self.stage(files | {INDEX: bad, MANIFEST: encoded(report)}, clean, legacy=True))

    def test_unique_stamp_must_be_a_real_head_element_even_if_rebuild_matches(self):
        files, clean = workbench()
        for fragment in (
            b"<!-- </head> -->",
            b"<script>const end='</head>'</script>",
            b'<meta name="codex&#45;rc-build"></head>',
            b"<head></head>",
        ):
            with self.subTest(fragment=fragment):
                raw = clean[INDEX].replace(b"</head>", fragment)
                index = raw.replace(b"</head>", STAMP + b"</head>")
                manifest = json.loads(files[MANIFEST]) | {"currentIndexSha256": digest(index)}
                bad = files | {INDEX: index, MANIFEST: encoded(manifest)}
                self.reject(*self.stage(bad, clean | {INDEX: raw}, legacy=True))

    def test_fully_resealed_stale_manifest_records_and_unjustified_history(self):
        files, clean = workbench(2)
        valid = history_changes(files)
        original = json.loads(files[MANIFEST])
        first, second = original["assetHistory"]
        for edit in (
            {"format": True},
            {"commit": OTHER},
            {"previousCommit": OTHER},
            {"previousIndexSha256": WRONG},
            {"currentIndexSha256": WRONG},
            {"extra": "unknown"},
            {"assetHistory": []},
            {"assetHistory": [first, second, second]},
            {"assetHistory": [first, second, ["foreign-00000000.js"]]},
            {"assetHistory": [first[::-1], second]},
            {"assetHistory": [first, second, first, second]},
            {"shared": []},
            {"shared": original["retained"]},
            {"retained": original["retained"] * 2},
            {"retained": original["retained"][::-1]},
        ):
            with self.subTest(edit=edit):
                self.reject(*self.stage(files | {MANIFEST: encoded(original | edit)}, clean, changes=valid))
        for key, value in (("name", "../old.js"), ("bytes", True), ("bytes", 0), ("sha256", WRONG)):
            report = json.loads(files[MANIFEST])
            report["retained"][0][key] = value
            with self.subTest(key=key):
                self.reject(*self.stage(files | {MANIFEST: encoded(report)}, clean, changes=valid))

    def test_duplicate_keys_invalid_numbers_and_missing_independent_report_digests(self):
        files, clean = workbench()
        duplicated = b'{"format":1,' + files[MANIFEST][1:]
        self.reject(*self.stage(files | {MANIFEST: duplicated}, clean))
        for edit in (b'{"release":false,', b'{"number":NaN,'):
            work, _ = self.stage(files, clean)
            path = work / "previous" / EVIDENCE
            changed = edit + path.read_bytes()[1:]
            path.write_bytes(changed)
            self.reject(work, digest(changed))
        for key in PINS.values():
            work, _ = self.stage(files, clean)
            path = work / "previous" / EVIDENCE
            evidence = json.loads(path.read_bytes())
            del evidence[key]
            raw = encoded(evidence)
            path.write_bytes(raw)
            self.reject(work, digest(raw))

    def test_links_fifo_and_shared_input_inodes_rejected(self):
        for name in ("previous/codex-rc", "previous/" + INVENTORY, "exported/" + COMMON, "observed.json"):
            for link in ("hard", "symbolic"):
                with self.subTest(name=name, link=link):
                    work, pin = self.stage(*workbench())
                    target = work / name
                    backup = work / "independent-input"
                    target.rename(backup)
                    if link == "hard":
                        target.hardlink_to(backup)
                    else:
                        target.symlink_to(backup)
                    self.reject(work, pin)
        work, pin = self.stage(*workbench())
        path = work / "previous/frontend/dist/assets"
        path.rename(work / "saved")
        path.symlink_to(work / "saved")
        self.reject(work, pin)
        work, pin = self.stage(*workbench())
        path = work / "exported" / OLD
        path.unlink()
        os.mkfifo(path)
        self.reject(work, pin)
        work, pin = self.stage(*workbench())
        path = work / "exported" / COMMON
        path.unlink()
        path.hardlink_to(work / "previous/frontend/dist" / COMMON)
        self.reject(work, pin)

    def test_same_bytes_replacement_during_measurement_is_rejected(self):
        original = loader.linux.workbench
        for name in ("observed.json", "previous/codex-rc", "exported/" + OLD, "previous/frontend/dist/sw.js"):
            work, pin = self.stage(*workbench())

            def read_and_replace(path):
                result = original(path)
                if path.name == "dist":
                    changed = work / name
                    replacement = work / "replacement"
                    replacement.write_bytes(changed.read_bytes())
                    replacement.replace(changed)
                return result

            with self.subTest(name=name), patch.object(loader.linux, "workbench", read_and_replace):
                self.reject(work, pin)
            self.assertEqual(load_previous(work, PREVIOUS, pin).files, workbench()[0])


if __name__ == "__main__":
    unittest.main()
