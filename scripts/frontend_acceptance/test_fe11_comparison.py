"""Check the exported row numbers and evidence classes independently of full service runs."""

import unittest

from fe11_comparison import compact, coverage, reduce_rows, summary
from pair_evidence import ORDER

SITE = "scripts/frontend_acceptance/sample_pair.mjs:4"


def service():
    return dict(
        status="observed",
        version="1",
        checks=[["W11-042", SITE], ["W11-093.unavailable", SITE]],
        serviceChecks=[["W11-044", SITE], ["W19-350.blocked", SITE]],
        directW=["W11-042"],
        negative=["W11-093.unavailable", "W19-350.blocked"],
        gaps=[],
    )


def past():
    return dict(
        status="pass",
        browserVersion="1",
        checks=2,
        observations=[
            dict(column="checks", id="W11-042", check=SITE),
            dict(column="checks", id="W11-093.unavailable", check=SITE),
            dict(column="serviceChecks", id="W11-044", check=SITE),
        ],
        w=["W11-042", "W11-093", "W21-159"],
        derived=["W21-159"],
        negativeSuffix=["W11-093"],
    )


def current(**changes):
    return (
        dict(name="creation-directories-default", engine="chromium")
        | dict.fromkeys("ABCD", service())
        | changes
    )


def archive(**changes):
    return (
        dict(
            name="sample-python-chromium",
            engine="chromium",
            backend="python",
            expectedW=past()["w"],
            A=past(),
            B=past(),
        )
        | changes
    )


class ComparisonTests(unittest.TestCase):
    def test_index_keeps_negative_and_service_checks_out_of_direct(self):
        rows = list(reduce_rows("supplement", [current()], {}))
        index = coverage(rows)
        self.assertEqual(rows[0]["A"]["count"], 4)
        self.assertEqual(rows[0]["A"]["negative"], service()["negative"])
        self.assertEqual(index["W11-042"]["A"], {"direct": [2]})
        self.assertEqual(index["W11-093"]["B"], {"negativeSuffix": [2]})
        self.assertEqual(set(index), {"W11-042", "W11-093"})

    def test_gap_never_becomes_a_positive_or_a_failed_peer(self):
        gap = service()
        label = "W19-356.earlyEnd.gap"
        gap["checks"].append([label, SITE])
        gap["negative"].append(label)
        gap["gaps"] = [label]
        row = dict(name="report-early-end-default", engine="chromium", A=gap)
        rows = list(reduce_rows("standard", [row], {}))
        index = coverage(rows)
        self.assertEqual(index["W11-042"]["A"], {"withGap": [2]})
        self.assertEqual(index["W19-356"]["A"], {"negativeSuffix": [2]})
        self.assertEqual(summary(rows)["standard"]["AB"], {"gap/absent": 1})
        self.assertNotIn("B", index["W19-356"])

    def test_failure_has_no_prefix_credit_or_inferred_peer_ids(self):
        failed = dict(status="failed", failure="timeout", stage="W19-349.report")
        rows = list(reduce_rows("standard", [current(A=failed)], {}))
        rows += list(reduce_rows("archived", [archive(B=failed)], {}))
        index = coverage(rows)
        self.assertNotIn("W19-349", index)
        self.assertEqual(index["W21-159"]["A"], {"derived": [3]})
        self.assertEqual(index["W21-159"]["B"], {"failed": [3]})
        self.assertEqual(index["W11-042"]["A"], {"direct": [3]})
        self.assertEqual(index["W11-093"]["B"], {"negativeSuffix": [2], "failed": [3]})
        for field in (
            "checks",
            "observations",
            "serviceChecks",
            "directW",
            "negative",
            "gaps",
            "w",
            "derived",
            "negativeSuffix",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compact(failed | {field: ["W19-349"]})

    def test_reject_changed_assignments_and_unobserved_positive(self):
        for field, values in (
            ("directW", ["W11-044"]),
            ("directW", ["W11-093"]),
            ("directW", []),
            ("negative", []),
            ("gaps", ["W11-093.unavailable"]),
        ):
            with self.subTest(field=field, values=values), self.assertRaises(ValueError):
                compact(service() | {field: values})
        for change in (dict(observations=[]), dict(derived=[]), dict(negativeSuffix=[])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                compact(past() | change)

    def test_legacy_order_probe_is_derived_only(self):
        keys = sorted([*ORDER, "W09-117"])
        entry = dict(status="pass", browserVersion="1", checks=0, observations=[], w=keys, derived=keys)
        order = archive(
            name="pair_probe-python-chromium", scenario="pair_probe-python", A=entry, B=entry, expectedW=keys
        )
        rows = list(reduce_rows("archived", [order], {}))
        self.assertEqual(rows[0]["A"]["count"], 0)
        self.assertEqual(coverage(rows)["W09-117"]["B"], {"derived": [2]})
        for changed in (
            order | dict(expectedW=[]),
            order | dict(A=entry | dict(derived=[])),
            archive(A=entry),
        ):
            with self.assertRaises(ValueError):
                list(reduce_rows("archived", [changed], {}))

    def test_incomplete_inputs_duplicate_and_changed_engine_rejected(self):
        for scope, rows in (
            ("archived", [archive(backend="rust")]),
            ("standard", [dict(name="report-early-end-other", engine="chromium", A=service())]),
            ("standard", [current(), current()]),
            ("supplement", [current(C=service() | dict(version="2"))]),
            ("retention", [current(D={"status": "pending"})]),
        ):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                list(reduce_rows(scope, rows, {}))


if __name__ == "__main__":
    unittest.main()
