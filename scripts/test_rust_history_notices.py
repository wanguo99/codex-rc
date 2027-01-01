"""Synthetic license propagation across stock, offline portable generations."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rust_candidate_assets import Notices, digest
from rust_history_notices import inherit
from rust_linux_candidate import check_notices
from rust_retained_history import plan_history
from test_rust_retained_history import COMMON, INDEX, REPORT, entry, stock, tree

PACKAGE = "node_modules/parent/node_modules/@demo/widget@1.0.0"
SHARED = "Shared notice\r\n".encode()


def label(tag):
    return tag + "/" + PACKAGE


def license_text(revision):
    return f"合成声明 {revision}\r\n".encode()


def web(tag, revision, notices):
    chunk = "assets/" + entry(revision)
    key = label(tag)
    notices.add(key, {"LICENSE.md": license_text(revision), "docs/NOTICE": SHARED})
    notices.substitutions[key] = "fixture/" + revision
    other = tag + "/node_modules/other@2"
    notices.add(other, {"COPYING": SHARED})
    return {
        "version": "1.0.0",
        "lockSha256": digest(("lock " + revision).encode()),
        "indexSha256": digest(tree(revision)[INDEX]),
        "encoded": 2,
        "packages": {
            other: {"version": "2", "license": "ISC", "renderedIn": []},
            key: {
                "version": "1.0.0",
                "license": "MIT",
                "source": "https://registry.npmjs.org/@demo/widget/-/widget-1.0.0.tgz",
                "integrity": "synthetic integrity",
                "renderedIn": [chunk],
            },
        },
        "modules": {chunk: [PACKAGE.rsplit("@", 1)[0] + "/index.js"]},
        "fonts": {"assets/font.woff2": "node_modules/fonts/font.woff2"},
    }


def native(notices, text):
    for name in ("rustc fixture", "sqlite@3", "builder/system@1", "rust/crate@1"):
        notices.add(name, {"LICENSE": text})
    return {
        "native": {"rustc": "rustc fixture", "sqlite": {"VERSION": "3"}, "builderPackages": {"system": "1"}},
        "rust": {"packages": {"crate-1": {"version": "1"}}},
    }


def row(tag, revision):
    return {"tag": tag, "commit": revision * 40}


class HistoryNotices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exports = {"a": tree("a")}
        for before, after in zip("abc", "bcd", strict=True):
            cls.exports[after] = stock(cls.exports[before], tree(after), before * 40, after * 40)

    def fixture(self, active="d", upcoming="e"):
        export = self.exports[active]
        manifest = json.loads(export[REPORT]) if REPORT in export else None
        past = "abcd".split(active)[0][::-1]
        identity = {
            "commit": active * 40,
            "previousCommit": past[0] * 40 if past else None,
            "requiresManualReview": True,
            "packageSha256": digest(b"synthetic old package"),
        }
        prior = Notices()
        old = {"current": web("current", active, prior)}
        old["current"].update(indexSha256=digest(export[INDEX]), encoded=2 + 2 * len(past))
        inventory = {**identity, **native(prior, b"old compiler"), "frontend": old}
        if past:
            inventory["previousAssets"] = {
                "assets/" + r["name"]: k for k in ("retained", "shared") for r in manifest[k]
            }
            rows = []
            for i, revision in enumerate(past):
                tag = f"history{i}" if i else "previous"
                rows.append(row(tag, revision))
                old[tag] = web(tag, revision, prior)
            if len(rows) > 1:
                inventory["historySources"] = rows
        review = {**identity, **prior.report()}
        notices = Notices()
        native(notices, b"new compiler")
        sources = {"current": web("current", upcoming, notices), "previous": web("previous", active, notices)}
        plan = plan_history(export, tree(upcoming), active * 40, "f" * 40)
        return inventory, review, manifest, plan, sources, notices

    def rejected(self, args):
        inventory, review, manifest, _, sources, notices = args
        before = deepcopy((inventory, review, manifest, sources, vars(notices)))
        with self.assertRaises(ValueError):
            inherit(*args)
        self.assertEqual((inventory, review, manifest, sources, vars(notices)), before)

    def test_plain_source_and_legacy_single_generation(self):
        self.assertEqual(inherit(*self.fixture("a")), [row("previous", "a")])
        args = self.fixture("a", "a")
        self.assertEqual(inherit(*args), [])
        self.assertEqual(set(args[4]), {"current", "previous"})
        args = self.fixture("b")
        self.assertNotIn("historySources", args[0])
        self.assertEqual(inherit(*args), [row("previous", "b"), row("history1", "a")])
        self.assertEqual(args[4]["history1"], web("history1", "a", Notices()))

    def test_stamped_active_and_eviction_keep_only_live_sources(self):
        args = self.fixture()
        inventory, review, manifest, _, sources, notices = args
        before = deepcopy((inventory, review, manifest, sources))
        self.assertNotEqual(
            inventory["frontend"]["current"]["indexSha256"], sources["previous"]["indexSha256"]
        )
        result = inherit(*args)
        self.assertEqual(result, [row("previous", "d"), row("history1", "c"), row("history2", "b")])
        self.assertEqual((inventory, review, manifest), before[:3])
        expected = Notices()
        native(expected, b"new compiler")
        expected_sources = {
            tag: web(tag, rev, expected)
            for tag, rev in zip(("current", "previous", "history1", "history2"), "edcb", strict=True)
        }
        self.assertEqual(sources, expected_sources)
        self.assertEqual(notices.report(), expected.report())
        self.assertNotIn(digest(license_text("a")), notices.texts)
        check_notices({"frontend": sources, **native(Notices(), b"new compiler")}, notices.report())
        sources["history2"]["packages"][label("history2")]["renderedIn"].clear()
        notices.components[label("history2")].clear()
        self.assertEqual((inventory, review), before[:2])

    def test_restored_group_skips_the_matching_slot(self):
        args = self.fixture(upcoming="b")
        self.assertEqual(inherit(*args), [row("previous", "d"), row("history1", "c"), row("history2", "a")])
        self.assertEqual(args[4]["history2"], web("history2", "a", Notices()))

    def test_fully_shared_subset_still_needs_its_own_licenses(self):
        inventory, review, _, _, sources, notices = self.fixture("b", "b")
        clean = tree("b", entry("a"))
        export = stock(tree("a"), clean, "a" * 40, "b" * 40)
        manifest = json.loads(export[REPORT])
        inventory["frontend"]["current"]["indexSha256"] = digest(export[INDEX])
        inventory["previousAssets"] = {"assets/" + r["name"]: "shared" for r in manifest["shared"]}
        plan = plan_history(export, clean, "b" * 40, "c" * 40)
        self.assertEqual(plan.retained, ())
        self.assertEqual(inherit(inventory, review, manifest, plan, sources, notices), [row("history1", "a")])
        self.assertEqual(sources["history1"], web("history1", "a", Notices()))
        self.assertIn(digest(license_text("a")), notices.components[label("history1")])

    def test_backend_only_then_another_release(self):
        args = self.fixture(upcoming="d")
        inventory, _, _, _, sources, notices = args
        rows = inherit(*args)
        self.assertEqual(rows, [row("history1", "c"), row("history2", "b"), row("history3", "a")])
        backend = stock(self.exports["d"], tree("d"), "d" * 40, "e" * 40)
        manifest = json.loads(backend[REPORT])
        sources["current"]["indexSha256"] = digest(backend[INDEX])
        inventory.update(commit="e" * 40, previousCommit="d" * 40, historySources=rows, frontend=sources)
        fresh = Notices()
        rebuilt = {"current": web("current", "f", fresh), "previous": web("previous", "d", fresh)}
        plan = plan_history(backend, tree("f"), "e" * 40, "f" * 40)
        self.assertEqual(
            inherit(inventory, notices.report(), manifest, plan, rebuilt, fresh),
            [row("previous", "e"), row("history1", "c"), row("history2", "b")],
        )
        self.assertEqual(rebuilt["history1"], web("history1", "c", Notices()))
        self.assertNotIn(digest(license_text("a")), fresh.texts)

    def test_whole_sets_required_even_when_every_individual_asset_is_known(self):
        args = self.fixture()
        plan = args[3]
        for group in ((COMMON,), (entry("a"), entry("b")), plan.history[0], plan.history[1] * 2):
            bad = replace(plan, history=(plan.history[0], group))
            self.rejected((*args[:3], bad, *args[4:]))

    def test_wrong_or_ambiguous_source_evidence(self):
        for mutate in (
            lambda inv: inv.pop("historySources"),
            lambda inv: inv["historySources"].pop(),
            lambda inv: inv["historySources"][0].update(commit="9" * 40),
            lambda inv: inv["historySources"][1].update(commit="c" * 40),
            lambda inv: inv["historySources"][1].update(tag="current"),
            lambda inv: inv["historySources"][2].update(commit="bogus"),
            lambda inv: inv["frontend"]["history1"]["packages"][label("history1")].pop("license"),
        ):
            args = self.fixture()
            mutate(args[0])
            self.rejected(args)
        legacy = self.fixture("b")
        legacy[0]["previousAssets"].clear()
        self.rejected(legacy)
        legacy = self.fixture("b")
        legacy[2]["previousCommit"] = "e" * 40
        self.rejected(legacy)
        repeated = self.fixture()
        repeated[2]["assetHistory"][1] = repeated[2]["assetHistory"][0]
        self.rejected(repeated)

    def test_changed_rebuild_rejected(self):
        for mutate in (
            lambda w: w.update(lockSha256="0" * 64),
            lambda w: w.update(modules={}),
            lambda w: w.update(fonts={}),
            lambda w: w["packages"][label("previous")].update(license="ISC"),
            lambda w: w["packages"][label("previous")].update(renderedIn=[]),
            lambda w: w["packages"][label("previous")].update(integrity="other"),
        ):
            args = self.fixture()
            mutate(args[4]["previous"])
            self.rejected(args)
        args = self.fixture()
        args[5].substitutions.pop(label("previous"))
        self.rejected(args)
        args = self.fixture()
        args[5].components[label("previous")][digest(SHARED)] = "wrong.txt"
        self.rejected(args)

    def test_missing_modified_and_unknown_notices_even_in_evicted_groups(self):
        for mutate in (
            lambda review: review.update(commit="9" * 40),
            lambda review: review["components"].pop(label("history2")),
            lambda review: review["textsBySha256"].update({digest(SHARED): "changed"}),
            lambda review: review["textsBySha256"].update({digest(b"orphan"): "orphan"}),
            lambda review: review["standardLicenseSources"].update({label("history2"): ""}),
            lambda review: review["components"].update(unknown={digest(SHARED): "LICENSE"}),
            lambda review: review["standardLicenseSources"].update(unknown="synthetic"),
            lambda review: review["components"][label("history1")].update({digest(SHARED): "LICENSE.md"}),
        ):
            args = self.fixture()
            mutate(args[1])
            self.rejected(args)
        args = self.fixture()
        args[4]["history1"] = {}
        self.rejected(args)
        args = self.fixture()
        args[5].add(label("history1"), {"LICENSE": b"unrelated"})
        self.rejected(args)

    def test_self_consistent_wrong_notice_must_not_match_the_rebuild(self):
        args = self.fixture()
        review = args[1]
        old, wrong = digest(license_text("d")), digest(b"different notice")
        refs = review["components"][label("current")]
        refs[wrong] = refs.pop(old)
        del review["textsBySha256"][old]
        review["textsBySha256"][wrong] = "different notice"
        check_notices(args[0], review)
        self.rejected(args)


if __name__ == "__main__":
    unittest.main()
