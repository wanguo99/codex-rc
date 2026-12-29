"""Do not infer a passed W from a failed invocation, an indirect link or another batch."""

from collections import Counter
import hashlib
import unittest

from observations import (
    archived_labels,
    business_tables,
    catalogue,
    check_labels,
    history,
    interaction_state,
)

CODE = "W11-044"
MORE = "W14-049"
IDS = {CODE, MORE}
NAME = "probe-rust-chromium"


def job(status="observed", run=1, **attrs):
    row = dict(
        job=NAME, engine="chromium", line=1, run=run, rawSha256="0" * 64, logSha256="1" * 64, status=status
    )
    if status == "failed":
        row["affected"] = [CODE]
    else:
        row.update(version="158.0.0", reason=None, labels={"assertion": [CODE]})
    return {**row, **attrs}


def metadata(rows):
    retry = (NAME + "\n") if rows[-1]["status"] == "failed" else ""
    return dict(
        runs=[dict(run=i, received=1, failures=int(r["status"] == "failed")) for i, r in enumerate(rows, 1)],
        first={rows[0]["status"]: 1},
        latest={rows[-1]["status"]: 1},
        partial=True,
        present=1,
        distinctLatest={k: len(v) for k, v in rows[-1].get("labels", {}).items()},
        archiveExit=int(any(r["status"] == "failed" for r in rows)),
        retryAfterFailure=int(len(rows) > 1 and rows[-1]["status"] == "observed"),
        retrySha256=hashlib.sha256(retry.encode()).hexdigest(),
    )


class ObservationTests(unittest.TestCase):
    def test_original_failure_and_retest_are_both_queryable(self):
        entries = [job("failed"), job(run=2)]
        result = archived_labels(history(entries, metadata(entries), IDS, "C"))
        self.assertEqual(result[CODE]["first"], {1})
        self.assertEqual(result[CODE]["assertion"], {2})
        self.assertFalse(result[CODE]["affected"])
        self.assertEqual(interaction_state(catalogue()[CODE], result[CODE]), "部分验证")

    def test_rejected_jobs_have_no_positive_labels(self):
        rows = [job("failed")]
        observed = archived_labels(history(rows, metadata(rows), IDS, "D"))
        self.assertEqual(observed[CODE]["affected"], {1})
        self.assertEqual(interaction_state(catalogue()[CODE], observed[CODE]), "未测试")
        with self.assertRaises(ValueError):
            history([job("failed", labels={"native": [CODE]})], metadata(rows), IDS, "D")

    def test_unknown_ids_duplicates_and_partial_promotions_are_rejected(self):
        for rows in (
            [job(), job(run=2)],
            [job(labels={"assertion": ["W99-099"]})],
            [job(labels={"other": [CODE]})],
            [job(line=4)],
            [job(logSha256="x")],
            [job("failed"), job("failed", run=1)],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                history(rows, metadata(rows), IDS, "C")
        rows = [job()]
        with self.assertRaises(ValueError):
            history(rows, dict(metadata(rows), partial=False), IDS, "C")

    def test_controlled_and_indirect_labels_are_separate(self):
        rows = [
            job(
                labels={
                    "assertion": [CODE],
                    "controlled-text": [CODE],
                    "derived": [MORE],
                    "negative-label": [MORE],
                }
            )
        ]
        observed = archived_labels(history(rows, metadata(rows), IDS, "C"))
        self.assertEqual(observed[CODE]["conditional"], {1})
        self.assertFalse(observed[CODE]["assertion"])
        self.assertTrue(observed[MORE]["indirect"])
        self.assertEqual(interaction_state(catalogue()[MORE], observed[MORE]), "未测试")

    def test_failed_browser_row_never_creates_a_direct_reference(self):
        out = catalogue()
        r = dict(
            case="clients",
            engine="webkit",
            view="touch",
            exit=1,
            assets=True,
            passed=False,
            checks=[CODE + ".touch"],
            failure=MORE + ".start",
        )
        check_labels(r, IDS, out, 2)
        self.assertFalse(out[CODE]["browser"])
        self.assertEqual(out[MORE]["stop"], {2})
        complete = dict(r, passed=True, exit=0, failure=None)
        check_labels(complete, IDS, out, 3)
        self.assertEqual(out[CODE]["browser"], {3})
        for bad in ({"assets": False}, {"checks": [MORE + ".blocked"]}, {"checks": []}, {"exit": 1}):
            with self.assertRaises(ValueError):
                check_labels({**complete, **bad}, IDS, out, 4)

    def test_retired_rows_and_multiple_owners_are_not_added_to_denominator(self):
        b = catalogue()
        b[CODE]["browser"].add(2)
        b["W19-523"]["browser"].add(3)
        definitions = [
            {"W": CODE, "替换终点": "—"},
            {"W": MORE, "替换终点": "—"},
            {"W": "W19-523", "替换终点": "W19-522"},
        ]
        fs = [
            {"F": "F11-001", "生效W": CODE + "|" + MORE, "主责操作": "H001"},
            {"F": "F11-002", "生效W": CODE, "主责操作": "—"},
            {"F": "F11-003", "生效W": "—", "主责操作": "—"},
        ]
        w, f = business_tables(fs, definitions, [], b, catalogue())
        self.assertEqual(Counter(r[2] for r in w), {"转查后继": 1, "未测试": 1, "部分验证": 1})
        self.assertEqual([r[1:3] for r in f], [["2", "1"], ["1", "1"], ["0", "0"]])


if __name__ == "__main__":
    unittest.main()
