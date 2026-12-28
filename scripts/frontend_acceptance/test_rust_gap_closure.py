"""No repository writes, service startup, browser or git required."""

from copy import deepcopy
import unittest

from matrix import INVENTORY
from pair_evidence import ENGINES
from rust_gap_closure import DIRECT, ENTRY, GATES, MODES, SCOPES, supplement, verify_gates


def case(backend):
    checks = []

    def add(marker, mode="mouse"):
        source = "registry_fixture" if marker == "FE3.account.scope" else ENTRY
        checks.append(
            dict(
                id=marker,
                scope=SCOPES[marker],
                input=mode,
                viewport=MODES[mode],
                check=f"scripts/frontend_acceptance/{source}.mjs:12",
            )
        )

    for key in sorted(DIRECT):
        add(key + (".blocked" if backend == "rust" else ""))
        add("FE3.account.scope")
    if backend == "rust":
        for gate in GATES:
            add("FE107." + gate + ".blocked")
        for gate in ("bark", "notice-test", "policy"):
            add("FE107." + gate + ".blocked", "touch")
        add("FE3.account.scope")
        add("FE3.account.scope", "touch")
    return dict(
        record="pair",
        id=ENTRY + "-" + backend,
        backend=backend,
        entry=ENTRY,
        args=[],
        variants=[dict(engines=list(ENGINES), reports=[dict(checks=checks)])],
    )


class FinalAuditTests(unittest.TestCase):
    def test_withheld_actions_use_the_correct_gate_even_in_one_report(self):
        progress = {}
        for row in supplement(self.rows, self.archive):
            extra = row["supplement"]
            if "rustPrerequisite" in extra:
                evidence = dict(stage="FE10.7", rustPrerequisite=extra["rustPrerequisite"])
                progress[row["id"]] = dict(updates=[dict(evidence=evidence)])
        verify_gates(self.archive, progress)
        progress["W03-015"] = progress["W03-033"]
        with self.assertRaisesRegex(ValueError, "W03-015"):
            verify_gates(self.archive, progress)

    def setUp(self):
        self.rows = [dict(id=key, kind="unlinked") for key in sorted(DIRECT.union(*GATES.values()))]
        self.archive = [
            dict(
                record="snapshot",
                stage="FE10.7",
                inventoryCommit=INVENTORY,
                engines=dict.fromkeys(ENGINES, "1"),
                commit="1" * 40,
                testCommit="2" * 40,
            ),
            case("python"),
            dict(entry="unrelated_pair"),
            case("rust"),
        ]

    def test_join_preserves_history_and_distinguishes_only_three_direct_refusals(self):
        history = deepcopy(self.rows)
        items = {r["id"]: r["supplement"] for r in supplement(self.rows, self.archive)}
        self.assertEqual(self.rows, history)
        self.assertEqual({k for k, v in items.items() if "python" in v}, DIRECT)
        self.assertEqual(len([v for v in items.values() if "rustPrerequisite" in v]), 13)
        for key, mode in (
            ("W24-269", "mouse"),
            ("W24-270", "touch"),
            ("W24-273", "mouse"),
            ("W24-274", "touch"),
        ):
            row = items[key]
            self.assertEqual(row["rustPrerequisite"]["reference"], "frontend-fe10-7.jsonl:4")
            self.assertEqual([c["engine"] for c in row["rust"]], list(ENGINES))
            self.assertEqual({c["assertion"]["input"] for c in row["rust"]}, {mode})

    def test_wrong_scope_marker_browser_or_viewport_fails(self):
        for field, bad in (
            ("scope", "success"),
            ("id", "W24-269"),
            ("input", "mouse"),
            ("viewport", MODES["mouse"]),
        ):
            archive = deepcopy(self.archive)
            checks = archive[-1]["variants"][0]["reports"][0]["checks"]
            next(c for c in checks if c["id"] == "FE107.bark.blocked" and c["input"] == "touch")[field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                supplement(self.rows, archive)
        self.archive[-1]["variants"][0]["engines"].pop()
        with self.assertRaises(ValueError):
            supplement(self.rows, self.archive)

    def test_no_fallback_to_other_stages_missing_or_duplicate_backend(self):
        for archive in (
            self.archive[:-1],
            self.archive + self.archive[-1:],
            self.archive[:1] + self.archive[2:],
        ):
            with self.assertRaises(ValueError):
                supplement(self.rows, archive)
        with self.assertRaises(ValueError):
            supplement(self.rows[:-1], self.archive)
        self.archive[0]["stage"] = "FE10.3"
        with self.assertRaises(ValueError):
            supplement(self.rows, self.archive)


if __name__ == "__main__":
    unittest.main()
