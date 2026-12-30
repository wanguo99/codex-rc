"""Offline checks for the W21-007 and W23-014 fixtures. No network, service or browser."""

import json
import unittest

from batch import ROOT, git
from receipt_guard import AFTER, COMMON, inputs, receipt, split, terminal
from receipt_guard_detail import observations
from receipt_guard_probe import DENIED, MILESTONES, REJECTED, SWITCHED, instrument
from receipt_guard_run import FILES, PREFIX, command
from receipt_guard_runtime import CLASSIFY, instrument as classify


def sample():
    return dict(
        denied=dict.fromkeys([*DENIED, "unmarked"], True),
        rejected=dict.fromkeys(REJECTED, True),
        switched=dict.fromkeys(SWITCHED, True),
        after=dict.fromkeys(AFTER, False),
        cleared=True,
        refused=True,
        original=True,
    )


class ReceiptGuard(unittest.TestCase):
    def test_short_circuit_is_distinct_from_success(self):
        data = sample()
        self.assertTrue(receipt(data, False))
        data["denied"]["unknown"] = data["cleared"] = data["original"] = False
        data["denied"].pop("unmarked")
        data["switched"] = {}
        self.assertFalse(receipt(data, False))
        data["switched"]["empty"] = True
        with self.assertRaises(ValueError):
            receipt(data, False)

    def test_reject_missing_observation_and_uncensored_fields(self):
        data = sample()
        data["after"].pop("oldText")
        with self.assertRaises(ValueError):
            receipt(data, False)
        data["after"]["oldText"] = "content"
        with self.assertRaises(ValueError):
            receipt(data, False)
        with self.assertRaises(ValueError):
            split(b'{"nativeCounts": [1,0], "extra": "value"}')

    def test_browser_error_does_not_hide_footer(self):
        raw = json.dumps(dict(engine="firefox", checks=list(COMMON))).encode()
        log = b"\n".join([raw, b'{"nativeCounts":[1,0]}', b'{"serviceVerified":true}', b"traceback"])
        self.assertEqual(split(log), (raw, {"nativeCounts": [1, 0], "serviceVerified": True}))
        with self.assertRaises(ValueError):
            split(log + b"\n" + raw)
        with self.assertRaises(ValueError):
            split(log + b'\n{"serviceVerified":false}')

    def test_no_manual_click_requires_a_detached_node(self):
        data = dict(config=True, steps=[k for k, _ in MILESTONES], automatic=True, detached=True)
        terminal(data, True)
        data["detached"] = False
        with self.assertRaises(ValueError):
            terminal(data, True)
        data["steps"] = data["steps"][1:]
        with self.assertRaises(ValueError):
            terminal(data, False)

    def test_no_real_terminal_path_and_no_implicit_variants(self):
        binding = command("binding", "desktop")
        self.assertIn("--simulation", binding)
        self.assertIn("FE9_BINDING=config", binding)
        self.assertNotIn("--rust-binary", binding)
        self.assertEqual(command("guard", "touch")[-3:], ["--case", "guard", "--narrow"])
        with self.assertRaises(ValueError):
            command("switch", "desktop")

    def test_standalone_batches_keep_prior_runs(self):
        self.assertEqual(sum(len(q) for _, _, q in inputs("001")), 15)
        self.assertEqual(sum(len(q) for _, _, q in inputs("010")), 4)
        self.assertEqual({group for _, group, _ in inputs("010")}, {"B"})

    def test_exit_observation_keeps_old_click_and_reports_only_flags(self):
        version = {k: git(ROOT, "show", "7b73c57c:" + str(PREFIX / k)) for k in FILES}
        probe = instrument(version)
        runtime = classify(probe)
        self.assertEqual(set(runtime), {"runtime_pair.py", "terminal_binding_pair.mjs"})
        self.assertTrue(runtime["terminal_binding_pair.mjs"].endswith(probe["terminal_binding_pair.mjs"]))
        self.assertIn(b"if not output:", runtime["runtime_pair.py"])
        self.assertIn(b"raise AssertionError", runtime["runtime_pair.py"])
        markers = {key for key, token in CLASSIFY.items() if token in b"route.fetch: TargetClosedError"}
        self.assertEqual(markers, {"routeFetch", "targetClosed"})
        with self.assertRaises(ValueError):
            classify({**probe, **observations(probe)})

    def test_original_assertions_survive_in_both_versions(self):
        for commit in ("05ab68e4", "7b73c57c"):
            original = {k: git(ROOT, "show", commit + ":" + str(PREFIX / k)) for k in FILES}
            plain = instrument(original)
            detail = observations(plain)
            for suite in (plain, detail):
                for name in ("receipt_publication_pair.mjs", "terminal_binding_pair.mjs"):
                    self.assertEqual(suite[name].count(b"check("), original[name].count(b"check("))
                self.assertIn(b"'W21-007'", suite["receipt_publication_pair.mjs"])
                self.assertIn(b"next.actual !== first.actual", suite["terminal_binding_pair.mjs"])
                self.assertIn(b"await confirmed(ctx)", suite["terminal_binding_pair.mjs"])
            self.assertIn(b"automatic", detail["terminal_binding_pair.mjs"])
            self.assertNotIn(b"trace.automatic", plain["terminal_binding_pair.mjs"])


if __name__ == "__main__":
    unittest.main()
