"""Separate the two historical denominators and preserve the limits of current observations."""

import unittest
from unittest.mock import patch

from backlog import (
    EXTRA,
    REGRESSION,
    VERSIONS,
    combine,
    groups,
    initial_results,
    paired_attempts,
    queue,
    service_column,
    static_note,
    version_evidence,
)
from service_results import CATALOG


def state(initial, changed=None):
    return dict(implementation=dict(status=initial), updates=[dict(status=changed)] if changed else [])


class HistoricalTests(unittest.TestCase):
    def test_original_orders_and_two_separate_ids(self):
        rows = {f"item-{n}": dict(queue=dict(order=n)) for n in range(1, 941)}
        rows.update({k: dict(queue=None) for k in EXTRA | {"other"}})
        self.assertEqual(queue(rows), rows.keys() - {"other"})
        invalid = rows | {"item-3": dict(queue=dict(order=4))}
        with self.assertRaises(ValueError):
            queue(invalid)
        del rows["F21-141"]
        with self.assertRaises(ValueError):
            queue(rows)

    def test_last_record_and_version_boundary(self):
        items = {k: state("占位实现") for k in VERSIONS}
        items[REGRESSION] = state("部分实现", "已实现")
        items["F24-017"] = state("占位实现")
        items["other"] = state("已实现", "部分实现")
        waiting, main = groups(items, set(items))
        self.assertEqual(main, {"F24-017", "other"})
        self.assertEqual(waiting, main | VERSIONS)
        items["F24-004"] = state("未实现")
        with self.assertRaises(ValueError):
            groups(items, set(items))


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.features = {"V": dict(生效W="a|b"), REGRESSION: dict(生效W="c")}
        self.front = {"a": state("部分验证", "已验证通过"), "b": state("部分验证"), "c": state("部分验证")}
        self.rows = [
            dict(W="a", 本次F="V", 证据层级="主路径"),
            dict(W="b", 本次F="V", 证据层级="缺口"),
            dict(W="c", 本次F=REGRESSION, 证据层级="局部"),
        ]
        self.summary = dict(
            features={"V": {"主路径": 1, "缺口": 1}, REGRESSION: {"局部": 1}},
            interactions={"主路径": 1, "缺口": 1, "局部": 1},
        )
        self.extra = dict(W="b", 页面证据="模拟", 仍需区分="真实服务")

    def check(self, rows, extra):
        with patch("backlog.VERSIONS", {"V"}):
            return version_evidence(self.features, self.front, rows, self.summary, extra)

    def test_page_supplement_does_not_replace_service_level(self):
        history, stats, extra = self.check(self.rows, [self.extra])
        self.assertEqual(history["V"], {"已验证通过": 1, "部分验证": 1})
        self.assertEqual(stats["V"]["缺口"], 1)
        self.assertEqual(extra, ["b"])

    def test_duplicates_wrong_owners_and_missing_supplements(self):
        for rows in (self.rows[:2], self.rows * 2, [self.rows[0] | dict(本次F="else"), *self.rows[1:]]):
            with self.assertRaises(ValueError):
                self.check(rows, [self.extra])
        for extra in ([], [self.extra] * 2, [self.extra | dict(W="c")], [self.extra | dict(仍需区分="")]):
            with self.assertRaises(ValueError):
                self.check(self.rows, extra)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            F="f",
            名称="旧",
            结论="部分验证",
            C专项="check",
            Cargo定位="x:2",
            其他证据="—",
            已核对范围="短测",
            缺口或适用限制="真实结果未确认",
        )
        self.new = self.row | dict(F="g", 名称="新")
        self.cases = {"check": ["initial=0", "0"]}
        self.tests = [
            dict(固定源码="x:2", Linux默认测试="通过"),
            dict(固定源码="x:4", Linux默认测试="默认跳过"),
        ]

    def assemble(self, extras):
        return combine(
            {"f", "g"},
            {"f": {"名称": "旧"}, "g": {"名称": "新"}},
            {"f": self.row},
            extras,
            self.cases,
            self.tests,
        )

    def test_partition_includes_existing_and_supplemental_records_once(self):
        merged = self.assemble([self.new])
        self.assertEqual(merged, {"f": self.row, "g": self.new})
        self.assertIsNot(merged["f"], self.row)
        for wrong in ([], [self.row], [self.row, self.new], [self.new] * 2):
            with self.assertRaises(ValueError):
                self.assemble(wrong)

    def test_unknown_evidence_and_unqualified_pass_are_rejected(self):
        for wrong in (
            dict(Cargo定位="x:4"),
            dict(C专项="other"),
            dict(其他证据="unknown.json"),
            dict(结论="通过"),
            dict(结论="仅参考工程"),
            dict(缺口或适用限制="—"),
        ):
            with self.assertRaises(ValueError):
                self.assemble([self.new | wrong])

    def test_zero_observations_and_failed_attempt_are_distinct(self):
        self.assemble([self.new])
        self.cases["check"] = ["initial=1", ""]
        with self.assertRaises(ValueError):
            self.assemble([self.new])

    def test_static_receipt_cannot_become_an_execution(self):
        row = self.row | dict(结论="未测试")
        report = dict(scope="static", runtime="not-run", checks={str(i): True for i in range(6)})
        static_note(row, report)
        self.assertEqual(row["结论"], "未测试")
        self.assertEqual(row["其他证据"], "local-helpers.json")
        for change in (dict(runtime="ran"), dict(checks={}), dict(scope="stub")):
            with self.assertRaises(ValueError):
                static_note(self.row | dict(结论="未测试"), report | change)


class GroupTests(unittest.TestCase):
    def setUp(self):
        proofs = {"C": dict(run="c", binarySha256="a" * 64), "D": dict(run="d", binarySha256="b" * 64)}
        self.matrix = dict(batch="one", groups=proofs)
        shared = dict(batch="one", attempted=2, excluded=["soak"], inventory=CATALOG, remainingFailures=[])
        failed = dict(mode="initial", exit=1, log="1" * 64)
        ok = dict(mode="initial", exit=0, log="2" * 64, capture="3" * 64, samples=7)
        self.reports = {
            "C": dict(
                **proofs["C"],
                **shared,
                group="C",
                initialFailures=[],
                adaptedPasses=[],
                noHttpSamples=[],
                attempts={"http": [ok], "late": [ok]},
            ),
            "D": dict(
                **proofs["D"],
                **shared,
                group="D",
                initialFailures=["http", "late"],
                adaptedPasses=["http"],
                noHttpSamples=["http"],
                attempts={
                    "http": [failed, ok | dict(mode="adapted", samples=0)],
                    "late": [failed, ok | dict(mode="repeat")],
                },
            ),
        }
        self.approved = {"http", "late"}

    def test_named_columns_preserve_original_attempts_and_separate_samples(self):
        sides = paired_attempts(self.reports, self.matrix, self.approved)
        self.assertEqual(service_column(["http"], sides["C"]), ["http [initial=0] HTTP=7"])
        self.assertEqual(service_column(["http"], sides["D"]), ["http [initial=1 adapted=0] HTTP=0"])
        self.assertEqual(service_column(["late"], sides["D"]), ["late [initial=1 repeat=0] HTTP=7"])
        self.assertEqual(service_column(["open"], {"open": ["initial=1", ""]}), ["open [initial=1] HTTP=—"])
        with self.assertRaises(ValueError):
            service_column(["missing"], sides["D"])

    def test_unlinked_failure_is_reported_without_assigning_an_unrelated_feature(self):
        notes = {"F2": {"C专项": "http"}, "F1": {"C专项": "http"}, "F3": {"C专项": "—"}}
        result = initial_results(self.reports["D"], notes)
        self.assertEqual(result["initialSuccesses"], 0)
        self.assertEqual(result["firstFailures"]["late"]["features"], [])
        self.assertEqual(
            result["firstFailures"]["http"],
            {
                "features": ["F1", "F2"],
                "history": [dict(mode="initial", exit=1), dict(mode="adapted", exit=0, samples=0)],
            },
        )

    def test_cannot_substitute_c_or_drop_a_d_failure(self):
        c, d = self.reports["C"], self.reports["D"]
        for reports in (
            {"C": c},
            {"C": c, "D": c},
            {"C": c, "D": d | dict(initialFailures=["http"])},
            {"C": c, "D": d | dict(attempts={"http": d["attempts"]["http"]})},
        ):
            with self.assertRaises(ValueError):
                paired_attempts(reports, self.matrix, self.approved)
        for key in ("run", "binarySha256"):
            wrong = self.matrix["groups"]["D"] | {key: c[key]}
            matrix = dict(batch="one", groups=self.matrix["groups"] | {"D": wrong})
            with self.assertRaises(ValueError):
                paired_attempts({"C": c, "D": d | wrong}, matrix, self.approved)


if __name__ == "__main__":
    unittest.main()
