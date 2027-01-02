"""Check exact report bytes and history identities in synthetic Linux candidates."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.append(str(Path(__file__).resolve().parent))
import rust_linux_candidate as linux
from rust_candidate_assets import Notices

COMMIT, PRIOR = "d" * 40, "c" * 40
EVIDENCE = "build-evidence.json"
INVENTORY, REVIEW = "component-inventory.json", "notice-review.json"
BINDINGS = {INVENTORY: "componentInventorySha256", REVIEW: "noticeReviewSha256"}
MANIFEST = "portable-release.json"
COMMON = "common-00000000.js"
BINARY = b"synthetic candidate"
CARGO, WEB = b"synthetic crate lock", b"synthetic frontend lock"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(document):
    return (json.dumps(document, sort_keys=True) + "\n").encode()


def app(revision):
    return f"app-{revision * 8}.js"


def index(revision, commit=None):
    marker = f'<meta name="codex-rc-build" content="{commit}">\n' if commit else ""
    return f'<head><script src="/assets/{app(revision)}"></script>{marker}</head>'.encode()


def origin(tag, revision):
    return {"tag": tag, "commit": revision * 40}


class Candidate:
    """The active generation is d. A backend-only c shares every active asset."""

    def __init__(self, past="cba", *, bound=True):
        prior = PRIOR if past is not None else None
        profile = "update" if prior else "package"
        prior_app = "c" if prior and past.startswith("c") else "d"
        clean_index = sha(index(prior_app))
        old_index = sha(index(prior_app, PRIOR)) if bound else clean_index
        self.files = {"index.html": index("d", COMMIT if prior else None), "sw.js": b"fixture"}
        active = {COMMON, app("d")}
        shared = sorted(active & {COMMON, app(prior_app)}) if prior else []
        groups, rows = [], []
        tags = ["current", "previous"] if prior else ["current"]
        for rev in past or "":
            group = [app(rev), COMMON] if rev == "c" else [app(rev)]
            groups.append(group)
            if rev != "c":
                tags.append(f"history{len(tags) - 1}")
            rows.append(origin(tags[-1], rev))
        retained = sorted(set().union(*groups) - active)
        for name in active.union(retained):
            self.files["assets/" + name] = name.encode()

        def record(name):
            raw = self.files["assets/" + name]
            return dict(name=name, bytes=len(raw), sha256=sha(raw))

        if prior:
            self.files[MANIFEST] = encode(
                dict(
                    format=1,
                    commit=COMMIT,
                    previousCommit=PRIOR,
                    previousIndexSha256=old_index,
                    currentIndexSha256=sha(self.files["index.html"]),
                    assetHistory=groups,
                    shared=list(map(record, shared)),
                    retained=list(map(record, retained)),
                )
            )
        self.info = dict(
            commit=COMMIT, buildProfile=profile, sqliteVersion="3.54.1", version="1", webVersion="1"
        )
        self.evidence = dict(
            sourceCommit=COMMIT,
            profile=profile,
            binarySha256=sha(BINARY),
            packageInfoSha256=sha(encode(self.info)),
        )
        if prior:
            self.evidence.update(previousCommit=prior, previousBinarySha256=sha(b"old binary"))
        identity = dict(
            commit=COMMIT, previousCommit=prior, packageSha256=sha(BINARY), requiresManualReview=True
        )
        self.inventory = dict(
            **identity,
            packageBytes=len(BINARY),
            frontend={},
            native=dict(rustc="rustc fixture", sqlite={"VERSION": "3.54.1"}, builderPackages={"libc": "1"}),
            rust=dict(
                target="x86_64-unknown-linux-gnu",
                version="1",
                lockSha256=sha(CARGO),
                packages={"sample-1": {"version": "1"}},
            ),
            previousAssets={"assets/" + n: "shared" for n in shared}
            | {"assets/" + n: "retained" for n in retained},
            fonts={},
            notices={},
        )
        texts = Notices()
        for name in ("rustc fixture", "builder/libc@1", "sqlite@3.54.1", "rust/sample@1"):
            texts.add(name, {"LICENSE": b"sample text"})
        for tag in tags:
            label = tag + "/node_modules/web@1"
            self.inventory["frontend"][tag] = dict(
                version="1",
                lockSha256=sha(WEB),
                indexSha256=sha(self.files["index.html"]) if tag == "current" else clean_index,
                packages={label: {"version": "1", "license": "MIT"}},
            )
            texts.add(label, {"LICENSE": ("synthetic " + tag + "\r\n").encode()})
        self.review = identity | texts.report()
        if bound:
            self.evidence.update(
                previousEvidenceSha256=sha(b"old evidence"), previousPackageInfoSha256=sha(b"old info")
            )
            self.inventory.update(assetHistory=groups, historySources=rows, previousIndexSha256=old_index)

    def data(self):
        """Rebind after deliberate semantic changes. Byte tampering tests edit the result."""
        hashes = {name: sha(body) for name, body in self.files.items()}
        inventory = self.inventory | dict(
            embedded=hashes, webCode={k: v for k, v in hashes.items() if k.endswith(".js")}
        )
        data = {
            INVENTORY: encode(inventory),
            REVIEW: encode(self.review),
            "package-info.json": encode(self.info),
        }
        evidence = self.evidence.copy()
        if "previousEvidenceSha256" in evidence:
            evidence.update({field: sha(data[name]) for name, field in BINDINGS.items()})
        return data | {EVIDENCE: encode(evidence)}

    def verify(self, root):
        data = self.data()
        history = linux.checked_history(data)
        origins, manifest = linux.retained(self.files, COMMIT, history=history)
        hashes = {name: sha(body) for name, body in self.files.items()}
        linux.check_reports(data, self.info, sha(BINARY), len(BINARY), hashes, origins, manifest, root)
        return history


class HistoryBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory(dir=linux.offline())))
        for name, body in (("rust/Cargo.lock", CARGO), ("frontend/package-lock.json", WEB)):
            path = cls.root / name
            path.parent.mkdir()
            path.write_bytes(body)

    def test_three_generations_and_stamped_prior_index(self):
        candidate = Candidate()
        expected = [[app("c"), COMMON], [app("b")], [app("a")]]
        inv = candidate.inventory
        self.assertEqual(
            inv["historySources"], [origin("previous", "c"), origin("history1", "b"), origin("history2", "a")]
        )
        self.assertNotEqual(inv["previousIndexSha256"], inv["frontend"]["previous"]["indexSha256"])
        data = candidate.data()
        reports = [json.loads(data[name]) for name in (EVIDENCE, INVENTORY, REVIEW)]
        self.assertEqual(linux.history_from_reports(*reports), expected)
        self.assertEqual(linux.checked_history(data), expected)
        origins, manifest = linux.retained(candidate.files, COMMIT, history=expected)
        self.assertEqual(origins, inv["previousAssets"])
        self.assertEqual(manifest["assetHistory"], expected)
        self.assertEqual(candidate.verify(self.root), expected)
        self.assertEqual(data, candidate.data())
        inv["previousIndexSha256"] = inv["frontend"]["previous"]["indexSha256"]
        with self.assertRaises(ValueError):
            candidate.verify(self.root)

    def test_backend_only_transition_may_elide_previous(self):
        for past, expected in (("ba", [[app("b")], [app("a")]]), ("", [])):
            with self.subTest(past=past):
                candidate = Candidate(past)
                self.assertEqual(candidate.verify(self.root), expected)
                self.assertNotIn("previous", [row["tag"] for row in candidate.inventory["historySources"]])

    def test_larger_previous_generation_may_share_all_current_assets(self):
        candidate = Candidate("c")
        manifest = json.loads(candidate.files[MANIFEST])
        name = app("d")
        raw = candidate.files["assets/" + name]
        manifest["shared"].insert(0, dict(name=name, bytes=len(raw), sha256=sha(raw)))
        manifest["assetHistory"][0].insert(1, name)
        candidate.files[MANIFEST] = encode(manifest)
        candidate.inventory["assetHistory"] = manifest["assetHistory"]
        candidate.inventory["previousAssets"]["assets/" + name] = "shared"
        self.assertEqual(candidate.verify(self.root), [[app("c"), app("d"), COMMON]])

    def test_legacy_fresh_and_two_source_layout(self):
        for past in (None, "c"):
            with self.subTest(past=past):
                candidate = Candidate(past, bound=False)
                self.assertIsNone(candidate.verify(self.root))
                original = candidate.data()
                candidate.evidence.update({k: sha(original[name]) for name, k in BINDINGS.items()})
                self.assertIsNone(candidate.verify(self.root))
        with self.assertRaises(ValueError):
            linux.retained(Candidate().files, COMMIT)

    def test_declared_legacy_digests_must_match_even_without_history(self):
        for past in (None, "c"):
            for field in BINDINGS.values():
                with self.subTest(past=past, field=field):
                    candidate = Candidate(past, bound=False)
                    data = candidate.data()
                    candidate.evidence.update({k: sha(data[name]) for name, k in BINDINGS.items()})
                    candidate.evidence[field] = "0" * 64
                    with self.assertRaises(ValueError):
                        candidate.verify(self.root)

    def test_binding_is_over_raw_bytes_of_both_reports(self):
        for name, field in BINDINGS.items():
            with self.subTest(name=name):
                data = Candidate().data()
                self.assertEqual(json.loads(data[EVIDENCE])[field], sha(data[name]))
                # Whitespace preserves the decoded report but changes the attested bytes.
                with self.assertRaises(ValueError):
                    linux.checked_history(data | {name: data[name] + b" "})
                changed = json.loads(data[name])
                if name == INVENTORY:
                    changed["frontend"]["history1"]["lockSha256"] = sha(b"different lock")
                else:
                    refs = changed["components"]["history1/node_modules/web@1"]
                    refs[next(iter(refs))] = "other.txt"
                with self.assertRaises(ValueError):
                    linux.checked_history(data | {name: encode(changed)})
                for wrong in ("0" * 64, "short", sha(data[REVIEW if name == INVENTORY else INVENTORY])):
                    evidence = json.loads(data[EVIDENCE]) | {field: wrong}
                    with self.assertRaises(ValueError):
                        linux.checked_history(data | {EVIDENCE: encode(evidence)})

    def test_absent_digests_or_sources_do_not_downgrade(self):
        for name, keys in (
            (EVIDENCE, (*BINDINGS.values(), "previousEvidenceSha256", "previousPackageInfoSha256")),
            (INVENTORY, ("historySources", "assetHistory", "previousIndexSha256")),
        ):
            for key in keys:
                with self.subTest(report=name, missing=key):
                    data = Candidate().data()
                    report = json.loads(data[name])
                    del report[key]
                    data[name] = encode(report)
                    if name == INVENTORY:
                        data[EVIDENCE] = encode(
                            json.loads(data[EVIDENCE]) | {BINDINGS[name]: sha(data[name])}
                        )
                    # The CLI also treats a missing required dictionary key as rejection.
                    with self.assertRaises((ValueError, KeyError)) as rejected:
                        linux.checked_history(data)
                    if isinstance(rejected.exception, KeyError):
                        self.assertEqual(rejected.exception.args, (key,))

    def test_rebound_reports_must_identify_the_same_predecessor(self):
        for field, value in (
            ("profile", "package"),
            ("previousEvidenceSha256", "bad"),
            ("previousPackageInfoSha256", "bad"),
        ):
            with self.subTest(field=field):
                candidate = Candidate()
                candidate.evidence[field] = value
                with self.assertRaises(ValueError):
                    linux.checked_history(candidate.data())
        for mutate in (
            lambda c: c.inventory.update(previousIndexSha256="bad"),
            lambda c: c.review.update(previousCommit="a" * 40),
            lambda c: c.inventory["frontend"].pop("history1"),
            lambda c: c.inventory["frontend"].update(history3={}),
            lambda c: c.inventory["historySources"].pop(),
            lambda c: c.inventory.update(historySources={}),
            lambda c: c.inventory.update(assetHistory={}),
        ):
            candidate = Candidate()
            mutate(candidate)
            with self.assertRaises(ValueError):
                linux.checked_history(candidate.data())

    def test_duplicate_foreign_or_out_of_order_sources(self):
        for index, change in (
            (0, {"commit": "a" * 40}),
            (1, {"commit": COMMIT}),
            (1, {"commit": PRIOR}),
            (1, {"commit": "bad"}),
            (2, {"commit": "b" * 40}),
            (1, {"tag": "current"}),
            (1, {"tag": "history2"}),
            (2, {"tag": "history1"}),
            (2, {"extra": "unbound"}),
        ):
            with self.subTest(index=index, change=change):
                candidate = Candidate()
                candidate.inventory["historySources"][index].update(change)
                with self.assertRaises(ValueError):
                    linux.checked_history(candidate.data())
        candidate = Candidate()
        candidate.inventory["historySources"].reverse()
        with self.assertRaises(ValueError):
            linux.checked_history(candidate.data())

    def test_shared_set_must_agree_with_immediate_source(self):
        # Both inputs pass separately. Swap only the source declarations and
        # matching notices, keeping the recipient's clean build receipt intact.
        for original, other in (("cb", "ba"), ("ba", "cb")):
            with self.subTest(generations=original):
                candidate, donor = Candidate(original), Candidate(other)
                self.assertEqual(candidate.verify(self.root), candidate.inventory["assetHistory"])
                self.assertEqual(donor.verify(self.root), donor.inventory["assetHistory"])
                candidate.inventory["historySources"] = donor.inventory["historySources"]
                candidate.inventory["frontend"] = {
                    **donor.inventory["frontend"],
                    "previous": candidate.inventory["frontend"]["previous"],
                }
                candidate.review = donor.review
                with self.assertRaises(ValueError):
                    candidate.verify(self.root)

    def test_generation_limit_applies_to_reports_and_manifest(self):
        candidate = Candidate("cba9")
        with self.assertRaises(ValueError):
            linux.checked_history(candidate.data())
        with self.assertRaises(ValueError):
            linux.retained(candidate.files, COMMIT, history=candidate.inventory["assetHistory"])

    def test_manifest_order_and_membership_match_the_bound_inventory(self):
        candidate = Candidate()
        groups = candidate.inventory["assetHistory"]
        groups[1], groups[2] = groups[2], groups[1]
        with self.assertRaises(ValueError):
            candidate.verify(self.root)
        for change in (
            lambda g: g.reverse(),
            lambda g: g[0].reverse(),
            lambda g: g[1].append(app("b")),
            lambda g: g[1].append(app("9")),
            lambda g: g.__setitem__(2, g[1]),
            lambda g: g.__setitem__(1, []),
            lambda g: g.__setitem__(2, [app("d"), COMMON]),
        ):
            candidate = Candidate()
            groups = candidate.inventory["assetHistory"]
            change(groups)
            # Mutate both copies together to reach the independent immutable-set checks.
            manifest = json.loads(candidate.files[MANIFEST])
            candidate.files[MANIFEST] = encode(manifest | {"assetHistory": groups})
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                candidate.verify(self.root)

    def test_bound_reports_still_require_manifest_and_complete_notices(self):
        unmarked = Candidate("")
        del unmarked.files[MANIFEST]
        unmarked.files["index.html"] = index("d")
        unmarked.inventory["frontend"]["current"]["indexSha256"] = sha(index("d"))
        with self.assertRaises(ValueError):
            unmarked.verify(self.root)
        for mutate in (
            lambda c: c.files.pop(MANIFEST),
            lambda c: c.inventory["previousAssets"].pop("assets/" + app("a")),
            lambda c: c.review["components"].pop("history1/node_modules/web@1"),
            lambda c: c.review["textsBySha256"].clear(),
            lambda c: c.review.update(commit="e" * 40),
            lambda c: c.evidence.update(previousCommit="e" * 40),
        ):
            candidate = Candidate()
            mutate(candidate)
            with self.assertRaises(ValueError):
                candidate.verify(self.root)


if __name__ == "__main__":
    unittest.main()
