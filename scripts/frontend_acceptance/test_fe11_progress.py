"""FE11.10 must not inherit historical verdicts or conflate service scopes."""

import unittest

from fe11_progress import classify, ENGINES, PARTIAL, GAP, STATIC, VERIFIED


class EvidenceRules(unittest.TestCase):
    def test_no_runtime_is_static_only(self):
        self.assertEqual(classify("W01-001", False, False, {}, None, False)[0], STATIC)
        self.assertEqual(classify("W01-001", False, True, {}, None, False)[0], PARTIAL)
        self.assertEqual(classify("W01-001", True, True, {}, None, False)[0], VERIFIED)

    def test_each_service_must_have_three_engines(self):
        direct = dict(direct=[4, 5, 6], engines=list(ENGINES))

        def result(d):
            return classify("W01-001", True, True, dict(B=direct, D=d), None, True)[0]

        for incomplete in (
            {},
            dict(negativeSuffix=[3]),
            dict(withGap=[5]),
            dict(direct=[2, 3, 4], engines=list(ENGINES[:2])),
        ):
            self.assertEqual(result(incomplete), PARTIAL)
        self.assertEqual(result(direct), VERIFIED)
        self.assertEqual(result(dict(direct, negativeSuffix=[7])), PARTIAL)

    def test_current_design_does_not_certify_legacy_movement(self):
        for key in ("W19-491", "W19-495", "W19-499", "W19-503", "W19-700"):
            self.assertEqual(classify(key, True, True, {}, None, False)[0], PARTIAL)

    def test_delta_requires_current_observations(self):
        ui = dict.fromkeys(ENGINES, 3)

        def result(delta):
            return classify("W19-356", True, True, {}, delta, True)[0]

        self.assertEqual(result(dict(ui=ui)), PARTIAL)
        positive = dict(ui=ui, B={"observed": 6}, D={"observed": 6})
        self.assertEqual(result(positive), VERIFIED)
        self.assertEqual(result(dict(positive, ui={})), PARTIAL)
        self.assertEqual(result(dict(positive, ui=dict(ui, webkit=0))), PARTIAL)
        self.assertEqual(result(dict(positive, D={"gap": 1, "observed": 5})), GAP)
        self.assertEqual(result(dict(positive, D={"failed": 1, "observed": 5})), PARTIAL)

    def test_recheck_exceptions_survive_other_green_checks(self):
        ui = dict(ui=dict.fromkeys(ENGINES, 3), B={"observed": 6}, D={"observed": 6})
        for key in ("W18-471", "W18-567", "W18-654", "W09-104", "W22-094"):
            self.assertEqual(classify(key, True, True, {}, ui, True)[0], PARTIAL)
        for key in (
            "W11-044",
            "W18-297",
            "W14-004",
            "W14-008",
            "W24-098",
            "W24-789",
            "W24-790",
            "W24-792",
            "W14-049",
        ):
            self.assertEqual(classify(key, True, True, {}, ui, True)[0], GAP)

    def test_ninth_candidate_cannot_substitute_a_partial_batch(self):
        from fe11_tail_services import TEN, subset

        for group in ("B", "D"):
            for extra, size in ((False, 54), (True, 42)):
                self.assertEqual(len(subset(group, extra, TEN)), 12 if extra else 36)
                selected = subset(group, extra)
                self.assertEqual(len(selected), size)
                self.assertEqual({e for _, e in selected}, set(ENGINES))
                self.assertEqual(set(p.narrow for p in selected.values()), {True, False})
