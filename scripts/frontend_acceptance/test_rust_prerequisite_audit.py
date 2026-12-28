"""Synthetic, offline regressions for the FE10.2 Rust evidence distinction."""

from pathlib import Path
import unittest

from pair_evidence import ENGINES
from rust_prerequisite_audit import audit, previous_scenario


KEY = "W23-003"
LEGACY = "frontend-fe9.jsonl"
PAIRS = Path("frontend-fe10-2.jsonl")


def pair(service, check):
    return dict(
        record="pair",
        backend=service,
        entry="terminal_pair",
        args=[],
        id=f"terminal_pair-{service}",
        variants=[dict(engines=list(ENGINES), reports=[dict(checks=[check])])],
    )


class RustGateTests(unittest.TestCase):
    def setUp(self):
        self.check = dict(
            id="FE9-off-transport",
            scope="握手关闭",
            input="mouse",
            viewport=dict(width=1360, height=840),
            check="terminal_pair.mjs:230",
        )
        self.previous = dict(id=KEY, record="interaction", relatedPair={"rust-orig-off#1": self.check["id"]})
        self.history = {
            LEGACY: [
                self.previous,
                dict(id="rust-orig-off", record="pair", backend="rust", checks=[self.check]),
            ]
        }
        self.rust = pair("rust", dict(self.check))
        self.pairs = {
            PAIRS: [
                dict(stage="FE10.2", commit="current"),
                pair("python", dict(self.check, id=KEY)),
                self.rust,
            ]
        }
        self.evidence = dict(
            stage="FE10.2",
            previous=f"{LEGACY}:1",
            references=[f"{PAIRS.name}:2"],
            observed=dict(python=list(ENGINES)),
        )
        self.entry = dict(status="存在功能差距", commit="current", evidence=self.evidence)
        self.progress = {
            KEY: dict(updates=[self.entry, dict(status="部分验证", evidence=dict(stage="FE10.3"))])
        }

    def trace(self):
        return audit(self.progress, self.pairs, self.history)[0]

    def test_exact_gate_retains_its_sources_and_never_claims_direct_coverage(self):
        row = self.trace()
        self.assertEqual(row["kind"], "related")
        (source,) = row["observations"]
        self.assertEqual(source["reference"], f"{PAIRS.name}:3")
        self.assertEqual(source["previousPair"], f"{LEGACY}:2")
        self.assertEqual(source["previousAnchor"], "rust-orig-off#1")
        self.assertEqual(source["assertion"], self.check)
        self.assertEqual(source["engines"], list(ENGINES))
        del self.previous["relatedPair"]
        self.assertEqual(self.trace()["kind"], "unlinked")

    def test_rejects_bad_historical_row_index_or_marker(self):
        for anchor, marker in (
            ("rust-orig-off#0", self.check["id"]),
            ("rust-orig-off#2", self.check["id"]),
            ("rust-orig-off#1", "other"),
            ("missing#1", self.check["id"]),
        ):
            self.previous["relatedPair"] = {anchor: marker}
            with self.subTest(anchor=anchor, marker=marker), self.assertRaises(ValueError):
                self.trace()
        self.previous.update(relatedPair={}, id="W23-004")
        with self.assertRaises(ValueError):
            self.trace()

    def test_same_text_in_other_browser_context_or_build_is_insufficient(self):
        for field in self.check:
            self.rust["variants"][0]["reports"][0]["checks"] = [{**self.check, field: "other"}]
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.trace()
        self.rust["variants"][0]["reports"][0]["checks"] = [self.check]
        self.entry["commit"] = "different"
        with self.assertRaises(ValueError):
            self.trace()
        self.entry["commit"] = "current"
        self.rust.update(id="terminal_pair-narrow-rust", args=["--narrow"])
        with self.assertRaises(ValueError):
            self.trace()
        self.assertEqual(
            previous_scenario("rust-plan_settings_pair@connection-narrow"),
            "plan_settings_pair-case-connection-narrow-rust",
        )

    def test_explicit_gate_retains_only_exact_http_scope_engines(self):
        self.previous.pop("relatedPair")
        self.rust["variants"] = [
            dict(engines=list(ENGINES[:2]), reports=[dict(checks=[dict(self.check, scope="HTTP 422")])]),
            dict(engines=["webkit"], reports=[dict(checks=[dict(self.check, scope="XHR requestfailed")])]),
        ]
        gate = dict(reference=f"{PAIRS.name}:3", id=self.check["id"], scope="HTTP 422")
        self.evidence["rustPrerequisite"] = gate
        row = self.trace()
        self.assertEqual(row["kind"], "prerequisite")
        self.assertEqual(row["observations"][0]["engines"], list(ENGINES[:2]))
        for change in (dict(reference=f"{PAIRS.name}:2"), dict(scope="HTTP 200"), dict(id="other")):
            self.evidence["rustPrerequisite"] = dict(gate, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.trace()

    def test_service_checks_and_prefix_collisions_are_not_direct_w(self):
        self.previous.pop("relatedPair")
        report = self.rust["variants"][0]["reports"][0]
        report.update(checks=[dict(self.check, id=KEY + "0")], serviceChecks=[dict(self.check, id=KEY)])
        self.assertEqual(self.trace()["kind"], "unlinked")
        report["checks"] = [dict(self.check, id=KEY + ".blocked")]
        with self.assertRaises(ValueError):
            self.trace()
        self.evidence["observed"]["rust"] = list(ENGINES)
        self.evidence["references"].append(f"{PAIRS.name}:3")
        self.assertEqual(self.trace()["kind"], "direct")
        self.evidence["rustPrerequisite"] = {}
        with self.assertRaises(ValueError):
            self.trace()


if __name__ == "__main__":
    unittest.main()
