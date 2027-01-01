"""Source provenance can be tested without a Git checkout."""

import unittest
from unittest.mock import patch

from fe11_feature_sites import independent_sites
from fe11_features import Sources, changed_anchors, compare, method_match, methods, unique_lines


class FeatureTests(unittest.TestCase):
    def test_old_line_now_points_at_another_test(self):
        old = ["class Tests:", "    def test_clear(self):", "        self.assertIsNone(plan)"]
        new = ["class Tests:", "    def test_other(self):", "        report = value"]
        result = compare("case.py:2-3", old, new)
        self.assertEqual(result["match"], "changed")
        self.assertEqual(result["oldText"], "def test_clear(self):")
        self.assertEqual(result["atOldLine"], "def test_other(self):")
        proof = method_match("Tests.test_clear", "case.py:2-3", old, new, methods(old), methods(new))
        self.assertEqual(proof, {"body": "missing"})

    def test_matching_method_name_does_not_imply_same_assertions(self):
        old = ["class Tests:", "    async def test_restore(self):", "        self.assertEqual(count, 0)"]
        new = old[:2] + ["        self.assertEqual(count, 1)"]
        self.assertEqual(compare("case.py:2", old, new)["match"], "sameLines")
        proof = method_match("Tests.test_restore", "case.py:2-3", old, new, methods(old), methods(new))
        self.assertEqual(proof["body"], "changed")
        new = ["# added"] + old
        proof = method_match("Tests.test_restore", "case.py:2-3", old, new, methods(old), methods(new))
        self.assertEqual(proof, {"body": "moved", "currentTest": "case.py:3-4"})
        for name, pointer in [("Other.test_restore", "case.py:2-3"), ("Tests.test_restore", "case.py:1-3")]:
            with self.assertRaisesRegex(ValueError, "Wrong historical"):
                method_match(name, pointer, old, new, methods(old), methods(new))

    def test_no_partial_or_ambiguous_relocation(self):
        old = ["matching head", "second line"]
        self.assertEqual(compare("file:1-2", old, [""] + old)["current"], "file:2-3")
        self.assertEqual(compare("file:1-2", old, [""] + old + old)["match"], "ambiguous")
        self.assertEqual(compare("file:1-2", old, ["", old[0], "other"])["match"], "changed")
        self.assertEqual(compare("file:1-2", old, [])["match"], "outOfRange")
        self.assertEqual(compare("file:1-2", old, None)["match"], "missing")
        for invalid in ("file:0", "file:3", "file:2-1"):
            with self.assertRaisesRegex(ValueError, "Invalid old"):
                compare(invalid, old, old)

    def test_short_lines_comments_and_duplicate_declarations_are_not_code_anchors(self):
        body = "async function submit() {"
        comment = "// a descriptive historical note"
        mapping = unique_lines([("a", ["  " + body, comment]), ("b", [body, "short"])])
        self.assertEqual(mapping, {body: None})
        self.assertEqual(unique_lines([("a", ["  " + body])]), {body: "a:1"})

    def test_same_submit_name_must_be_unique_in_both_trees(self):
        path = "frontend/src/first.ts"
        body = "async function submit() {"
        sources = object.__new__(Sources)
        sources.commit = "new"
        refs = [{"commit": "old", "source": path + ":1"}]
        with (
            patch("fe11_features.tree", return_value={path: "blob"}),
            patch("fe11_features.lines", return_value=[body]),
        ):
            for old, new in [(None, "b:1"), (path + ":1", None), ("another:1", "b:1")]:
                sources.unique = {"old": {body: old}, "new": {body: new}}.__getitem__
                self.assertEqual(list(sources.candidates(refs)), [])

    def test_only_new_references_use_the_delta_commit(self):
        previous = '{"id":"F01-001","frontend":["a:1"],"backend":[],"checks":[]}'
        current = {"F01-001": {"frontend": ["a:1", "a:2"], "backend": [], "checks": []}}
        with (
            patch("fe11_features.tree", return_value={"docs/product-inventory/features/F01.jsonl": "blob"}),
            patch("fe11_features.lines", return_value=[previous]),
        ):
            delta = {"F01-001": [{"commit": "new"}]}
            self.assertEqual(changed_anchors(current, delta), {("F01-001", "a:2"): "new"})
            delta["F01-001"].append({"commit": "later"})
            with self.assertRaisesRegex(ValueError, "Review new anchor"):
                changed_anchors(current, delta)

    def test_named_site_reports_all_hits_and_rejects_stale_markers(self):
        sources = object.__new__(Sources)
        sources.current = lambda _: ["mark()", "other()", "mark()"]
        self.assertEqual(sources.locate("file#mark(")["lines"], [1, 3])
        with self.assertRaisesRegex(ValueError, "Missing current"):
            sources.locate("file#missing(")

    def test_current_independent_mapping_requires_one_reviewed_location(self):
        frontend = {"F01-001": {"frontend": ["source.ts:1"]}}
        original = {"F01-001": "a.ts#marker"}
        refined = {"F01-001": "b.ts#precise("}

        def review(rows):
            return independent_sites(frontend, frontend, lambda _: rows)

        with (
            patch.dict("fe11_feature_sites.INDEPENDENT", original, clear=True),
            patch.dict("fe11_feature_sites.REFINED", refined, clear=True),
        ):
            self.assertEqual(
                review(["marker", "other marker", "precise()"]),
                {"F01-001": {"path": "frontend/b.ts", "text": "precise(", "lines": [3]}},
            )
            for bad in (["marker"], ["marker", "precise()", "precise()"], ["precise()"]):
                with self.assertRaises(ValueError):
                    review(bad)
            with (
                patch.dict("fe11_feature_sites.REFINED", {"F99-999": "file#unused"}),
                self.assertRaisesRegex(ValueError, "Review refined F"),
            ):
                review(["marker", "precise()"])
