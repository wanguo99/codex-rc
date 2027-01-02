"""Offline contracts only. Do not invoke package installers, services or browsers."""

from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from subprocess import CompletedProcess
import unittest

import terminal_review as review
import terminal_review_native as native
import terminal_review_scope as scope


def completed(data, code=0, stderr=b""):
    return CompletedProcess([], code, data if isinstance(data, bytes) else json.dumps(data).encode(), stderr)


def fields(condition, late=0):
    total = 1 if condition == "epoch" else 2
    return [
        {"step": label}
        | {
            "discard": dict(inspectSha256="receipt", terminalSockets=0),
            "inventory": dict(inspections=1, matchedScope=True, replacement=True),
            "settled": dict(lateInventoryFrames=late, lateMessages=0),
            "verified": dict(
                inspections=total,
                terminalSockets=total,
                opens=0,
                inputBytes=0,
                ptys=0,
                resumes=0,
                terminalPaneLoads=0,
                changedEpoch=condition == "epoch",
            ),
        }.get(label, {})
        for label in review.STEPS[condition]
    ]


def parsed(rows, condition="switch", code=0, stderr=b""):
    payload = b"\n".join(json.dumps(row).encode() for row in rows)
    return review.service_result(completed(payload, code, stderr), "receipt", condition)


class TerminalEvidence(unittest.TestCase):
    def test_product_source_group_and_batch_cannot_be_substituted(self):
        pins = review.read_pins(review.HERE / "batches/008.json")
        record = review.checked(review.ROOT / "docs/acceptance/008/increment.json")
        review.frozen("008", pins, record)
        for branch in pins:
            other = deepcopy(record)
            other["branches"][branch]["commit"] = "0" * 40
            with self.assertRaises(ValueError):
                review.frozen("008", pins | {branch: "0" * 40}, other)
        for number, item in (
            ("007", record),
            ("010", record),
            ("008", record | {"batch": "0" * 32}),
            ("008", record | {"groups": {"B": {}}}),
        ):
            with self.assertRaises(ValueError):
                review.frozen(number, pins, item)
        full = record | {"batch": "9" * 32, "groups": dict.fromkeys("ABCD")}
        full.pop("kind")
        review.frozen("010", pins, full)
        with self.assertRaises(ValueError):
            review.frozen("010", pins, full | {"batch": record["batch"]})

    def test_three_engines_and_same_thread_per_target_are_mandatory(self):
        self.assertEqual(review.ENGINES, ("chromium", "firefox", "webkit"))
        self.assertEqual(sum(map(len, review.MOCK_CASES.values())), 26)
        self.assertEqual(list(scope.NAMES.values()), ["W23-038", "W23-031", "W23-014", "W23-015"])
        with self.assertRaises(ValueError):
            review.mock_names(Path(__file__))

    def test_tap_no_skip_reorder_or_private_stack_text(self):
        names = {"case1": "one", "case2": "two"}
        data = (
            b"TAP version 13\n# Subtest: case1\nok 1 - case1\n# Subtest: case2\nnot ok 2 - case2\n"
            b"  at /private/access-terminal.test.mjs:376:6\n1..2\n# tests 2\n# pass 1\n# fail 1\n"
            b"# cancelled 0\n# skipped 0\n# todo 0\n"
        )
        result = review.mock_result(completed(data, 1), names)
        self.assertFalse(result["passed"])
        self.assertEqual(result["cases"], {"one": True, "two": False})
        self.assertEqual(result["failedLines"], {"two": [376]})
        self.assertNotIn("private", json.dumps(result))
        for bad in (
            data.replace(b"case1", b"case2"),
            data.replace(b"1..2", b"1..1"),
            data.replace(b"skipped 0", b"skipped 1"),
            data.replace(b"not ok 2", b"ok 2"),
        ):
            with self.assertRaises(ValueError):
                review.mock_result(completed(bad, 1), names)

    def test_require_exact_sequence_and_denied_actions(self):
        for condition in ("epoch", "switch"):
            rows = fields(condition)
            self.assertTrue(parsed(rows, condition)["passed"])
            with self.assertRaises(ValueError):
                parsed(rows[:-1], condition)
            with self.assertRaises(ValueError):
                parsed(rows, condition, stderr=b"private")
            for i in range(len(rows) - 1):
                with self.assertRaises(ValueError):
                    parsed(rows[:i] + rows[i + 1 :], condition)
            for i, row in enumerate(rows):
                for key in row.keys() - {"step"}:
                    bad = deepcopy(rows)
                    bad[i][key] = "wrong"
                    with self.assertRaises(ValueError):
                        parsed(bad, condition)
            rows[-1]["ptys"] = False
            with self.assertRaises(ValueError):
                parsed(rows, condition)

    def test_partial_failure_keeps_last_verified_stage_without_paths(self):
        failure = dict(failure="browser", nodeLine=27, stack="private")
        report = parsed([*fields("epoch")[:7], failure], "epoch", 1)
        self.assertFalse(report["passed"])
        self.assertEqual((report["stage"], report["nodeLine"]), ("discard", 27))
        self.assertNotIn("private", json.dumps(report))
        with self.assertRaises(ValueError):
            parsed([*fields("epoch")[:7], failure | {"nodeLine": "private"}], "epoch", 1)

    def test_late_wire_inventory_never_counts_as_a_clean_transport(self):
        late = fields("switch", 1)
        row = parsed(late, code=1)
        self.assertFalse(row["passed"])
        self.assertTrue(row["pageVerified"])
        self.assertIs(row["wireQuiet"], False)
        self.assertEqual(row["reason"], "late-inventory")
        with self.assertRaises(ValueError):
            parsed(late, code=0)
        with self.assertRaises(ValueError):
            parsed(fields("switch", 2), code=1)
        late[-2]["lateMessages"] = 1
        with self.assertRaises(ValueError):
            parsed(late, code=1)

    def test_native_guard_probe_and_exact_tls(self):
        tls = {"publicFiles": 98, "compressedFiles": {"gzip": 79, "br": 79}}
        for pair in native.SUITES:
            for view in review.VIEWS:
                touch = view == "touch"
                checks = [
                    dict(
                        id=f"W23-{n:03}" if n else "FE3.account.scope",
                        check=f"{native.PAIR}{pair}_pair.mjs:{line}"
                        if n
                        else "scripts/frontend_acceptance/registry_fixture.mjs:75",
                        input="touch" if touch else "mouse",
                        viewport={"width": 390, "height": 844} if touch else {"width": 1360, "height": 840},
                        scope="private",
                    )
                    for n, line in [*native.labels(pair, view), (None, 75)]
                ]
                data = dict(checks=checks, engine="chromium", backend="python", **tls)

                def receipt(body, code=0):
                    return native.summarize(completed(body, code), pair, "chromium", view, tls)

                self.assertTrue(receipt(data)["passed"])
                self.assertNotIn("private", json.dumps(receipt(data)))
                for wrong in (
                    dict(backend="rust"),
                    dict(engine="webkit"),
                    dict(publicFiles=83),
                    dict(checks=checks[:-1]),
                    dict(checks=checks[::-1]),
                ):
                    with self.assertRaises(ValueError):
                        receipt(data | wrong)
                partial = receipt(data | dict(checks=[], kind="exception", line=73), 1)
                self.assertFalse(partial["passed"])
                self.assertEqual(partial["checks"], [])
                self.assertEqual(partial["line"], 73)


class RecordedRuns(unittest.TestCase):
    def verify_source(self, number, record):
        folder = review.ROOT / "docs/acceptance" / number
        matrix = review.checked(folder / "increment.json")
        review.frozen(number, record["pins"], matrix)
        self.assertEqual(record["number"], number)
        self.assertEqual(record["batch"], matrix["batch"])
        self.assertEqual(record["evidenceSha256"], review.digest(folder / "increment.json"))
        for group in "BD":
            proof = matrix["groups"][group]
            self.assertEqual(record["webSha256"], proof["frontendSha256"])
            if "groups" in record:
                self.assertEqual(
                    record["groups"][group], dict(run=proof["run"], binary=proof["binarySha256"])
                )
            elif record.get("group") == group:
                self.assertEqual(record["run"], proof["run"])
        for row in record["cases"]:
            for key in ("stdout", "stderr"):
                self.assertRegex(row[key], "^[0-9a-f]{64}$")

    def series(self, scope):
        values = review.checked(review.ROOT / f"docs/acceptance/008/terminal-{scope}.json")
        for record in values.values():
            self.verify_source("008", record)
        return values

    def test_full_service_cross_product_and_limited_followup(self):
        first = self.series("service")["service-05"]
        second = review.checked(review.ROOT / "docs/acceptance/009/terminal-service.json")
        self.verify_source("009", second)
        self.assertNotEqual(first["webSha256"], second["webSha256"])
        self.assertNotEqual(first["inspectSha256"], second["inspectSha256"])
        for record, engines, views, conditions in (
            (first, review.ENGINES, review.VIEWS, review.STEPS),
            (second, ("firefox",), ("desktop",), ("switch",)),
        ):
            self.assertEqual(record["tools"], review.selected_tools("service"))
            cases = record["cases"]
            self.assertEqual(
                [(r["engine"], r["view"], r["group"], r["condition"]) for r in cases],
                list(product(engines, views, "BD", conditions)),
            )
            for row in cases:
                late = (row["group"], row["engine"], row["condition"]) == ("D", "firefox", "switch")
                self.assertIs(row["pageVerified"], True)
                self.assertIs(row["passed"], not late)
                self.assertEqual(row["exit"], int(late))
                data = b"\n".join(json.dumps(v).encode() for v in row["events"])
                projected = review.service_result(
                    completed(data, row["exit"]), record["inspectSha256"], row["condition"]
                )
                self.assertEqual(projected, {k: row[k] for k in projected})

    def test_browser_mocks_exclude_both_services(self):
        records = self.series("browser")
        for name, count in (("mocks-02", 26), ("scope-05", 4)):
            record = records[name]
            self.assertIs(record["serviceTested"], False)
            self.assertEqual([r["engine"] for r in record["cases"]], list(review.ENGINES))
            for row in record["cases"]:
                self.assertTrue(row["passed"] and all(row["cases"].values()))
                self.assertEqual(row["counts"]["pass"], count)
                self.assertEqual(len(row["cases"]), count)
        self.assertEqual(records["mocks-02"]["scriptSha256"], review.SCRIPT_SHA)
        self.assertEqual(records["mocks-02"]["tools"], review.selected_tools("mock"))
        self.assertEqual(
            records["scope-05"]["script"], review.digest(Path(scope.__file__).with_suffix(".mjs"))
        )
        self.assertEqual(records["scope-05"]["runner"], review.digest(Path(scope.__file__)))

    def test_pilots_do_not_hide_initial_failures_and_native_reruns(self):
        early = self.series("first")
        self.assertEqual(
            [
                sum(not r["passed"] for r in early[name]["cases"])
                for name in ("service-01", "service-02", "service-03", "service-04")
            ],
            [4, 0, 8, 0],
        )
        self.assertEqual(early["scope-03"]["cases"][0]["counts"]["failedTests"], [3, 4])
        self.assertTrue(all(not r["passed"] and r["exit"] == 0 for r in early["native-01"]["cases"]))
        runs = self.series("native")
        first = runs["native-03"]["cases"]

        def names(rows):
            return [(r["engine"], r["view"], r["pair"]) for r in rows]

        self.assertEqual(names(first), list(product(review.ENGINES, review.VIEWS, native.SUITES)))
        failed = [r for r in first if not r["passed"]]
        self.assertEqual(
            names(failed), [("chromium", "desktop", "inspect"), ("chromium", "touch", "authority")]
        )
        repeats = [*runs["native-04"]["cases"], *runs["native-05"]["cases"]]
        self.assertEqual(names(failed), names(repeats))
        self.assertTrue(all(r["passed"] for r in repeats))
        for record in runs.values():
            self.assertEqual(record["runner"], review.digest(Path(native.__file__)))
            self.assertFalse(record["serviceBinaryTested"])
            for row in record["cases"]:
                self.assertTrue(row["verifiedHttps"])
                labels = [
                    dict(id=f"W23-{i:03d}", line=ln) for i, ln in native.labels(row["pair"], row["view"])
                ]
                labels.append(dict(id="FE3.account.scope", line=75))
                self.assertEqual(row["checks"], labels if row["passed"] else [])


if __name__ == "__main__":
    unittest.main()
