"""Offline tests for service attribution, channel history and the 007 browser boundaries."""

from copy import deepcopy
from hashlib import sha256
import unittest

from batch import BE, read_pins
from channel_results import CASES
from protocol_review import (
    attempts_table,
    definitions,
    http_rows,
    pages,
    supplements,
    ws_rows,
    ws_state,
)
from protocol_review_inputs import (
    Inputs,
    PINS,
    SOURCE,
    check_transcript,
    verify_channels,
    verify_extras,
    verify_service,
)
from service_lab import suite_names
from service_results import routes, service_catalog, summarize
from verify_matrix import checked


def synthetic():
    """A synthetic retry with only one HTTP sample. Never published as run evidence."""
    pins = read_pins(PINS)
    matrix = checked(SOURCE / "matrix.json")
    proof = matrix["groups"]["C"]
    approved = suite_names(pins)
    hashes = {name: sha256(name.encode()).hexdigest() for name in approved}
    first = {k: dict(exit=0, log=v, capture=v, samples=0) for k, v in hashes.items()}
    first["live_scope"] = dict(exit=1, log=hashes["live_scope"])
    facts = {k: [] for k in approved}
    retry = dict(exit=0, log="a" * 64, capture="b" * 64, samples=1)
    later = {"live_scope": [("H001", "python", "checked", 200)]}
    trials = [("initial", first, facts), ("repeat", {"live_scope": retry}, later)]
    service = summarize(routes(pins), approved, trials)
    service.update(
        attempts=dict(service["attempts"]),
        group="C",
        batch=matrix["batch"],
        binarySha256=proof["binarySha256"],
        run=proof["run"],
        inventory=service_catalog(pins),
        excluded=["soak"],
    )
    original = {k: dict(log=hashes[k], exit=0, cases=sorted(cases.split())) for k, cases in CASES.items()}
    original["live_scope"] = dict(
        exit=1, log=hashes["live_scope"], beforeFailure={"Python": [], "Rust": []}, lastStarted=[]
    )
    channels = dict(
        batch=matrix["batch"],
        group="C",
        reference="A",
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        run=proof["run"],
        referenceWeb=matrix["groups"]["A"]["run"],
        python=pins["main"],
        rust=pins[BE],
        controller=matrix["framework"],
        service="f" * 64,
        original=original,
        repeats={"live_scope": [dict(exit=0, cases=sorted(CASES["live_scope"].split()), log=retry["log"])]},
        extra={},
    )
    return matrix, pins, approved, service, channels


class ProtocolReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = synthetic()

    def test_http_reconstruction_and_first_failure(self):
        matrix, pins, approved, service, channels = self.source
        verify_service(service, matrix, pins, "C", approved)
        verify_channels(channels, service, "f" * 64, matrix, pins)
        logs = [row for row in attempts_table({"C": channels}) if row[1] == "live_scope"]
        self.assertEqual([row[2:4] for row in logs], [["initial", 1], ["repeat-1", 0]])
        self.assertEqual(ws_state(4, "live_scope.scope", "C", {"C": channels}, [], {}), "部分验证")
        self.assertEqual(ws_state(4, "live_scope.scope", "D", {"C": channels}, [], {}), "待核对")
        routes_, samples = http_rows(
            [{"操作": "H001", "传输": "test", "主责F": "test"}], {"C": service}, {g: set() for g in "ABCD"}
        )
        self.assertEqual(samples[0][-1], ["initial=1", "repeat=0"])
        self.assertEqual(
            [routes_[0][i] for i in (6, 10, 14, 18)], ["部分验证", "待核对", "无成功样本", "待核对"]
        )

    def test_missing_wrong_and_cross_group_receipts(self):
        matrix, pins, approved, service, _ = self.source
        for change in (
            lambda s: s.update(initialFailures=[]),
            lambda s: s["attempts"]["live_scope"][0].update(samples=0),
            lambda s: s["attempts"]["live_scope"][1].update(samples=2),
            lambda s: s.update(inventory="0" * 40),
            lambda s: s.update(group="D"),
            lambda s: s.update(batch="other"),
            lambda s: s["attempts"].pop("startup"),
            lambda s: s["http"].pop("H114"),
            lambda s: s["http"]["H001"]["python"]["checked"].update({"200": ["live_scope", "live_scope"]}),
            lambda s: s["http"]["H001"]["python"]["checked"].update({"403": ["startup"]}),
            lambda s: s["http"]["H001"].update(mixed=s["http"]["H001"]["python"]),
            lambda s: s["attempts"]["live_scope"][1].update(mode="adapted"),
        ):
            broken = deepcopy(service)
            change(broken)
            with self.assertRaises(ValueError):
                verify_service(broken, matrix, pins, "C", approved)

    def test_no_lost_retry_or_inferred_peer_success(self):
        matrix, pins, _, service, channels = self.source
        for change in (
            lambda c: c.update(reference="B"),
            lambda c: c.update(service="a" * 64),
            lambda c: c.pop("repeats"),
            lambda c: c["original"].pop("terminal"),
            lambda c: c["original"]["live_scope"].update(exit=0),
            lambda c: c["repeats"]["live_scope"][0].update(log="c" * 64),
            lambda c: c["repeats"]["live_scope"][0].update(cases=[]),
            lambda c: c["original"]["live_scope"].update(lastStarted=["Rust", "unknown"]),
            lambda c: c["original"]["live_scope"]["beforeFailure"].update(Rust=["scope", "scope"]),
        ):
            broken = deepcopy(channels)
            change(broken)
            with self.assertRaises(ValueError):
                verify_channels(broken, service, "f" * 64, matrix, pins)
        row = deepcopy(channels["original"]["live_scope"])
        row["beforeFailure"]["Python"] = ["scope"]
        pair = {"C": {"original": {"live_scope": row}}}
        self.assertEqual(ws_state(4, "live_scope.scope", "A", pair, [], {}), "部分验证")
        self.assertEqual(ws_state(4, "live_scope.scope", "C", pair, [], {}), "阻塞")

    def test_webkit_failure_is_preserved_independently_of_rechecks(self):
        data = deepcopy(self.source[-1])
        extras = data["extra"]
        close = {"closed": True, "clean": True, "errors": 0}
        trace = dict(exit=0, closeStatus={"Python": close, "Rust": dict(close, errors=1, clean=False)})
        extras["webkit-close-1"] = {"terminal_browser": trace}
        for n in (47, 66):
            self.assertEqual(ws_state(n, "terminal.enabled", "A", {"C": data}, [], {}), "部分验证")
            self.assertEqual(ws_state(n, "terminal.enabled", "C", {"C": data}, [], {}), "未通过")
        extras.clear()
        extras["webkit"] = {"terminal_browser": dict(exit=1, lastStarted=["Rust", "replacement"])}
        extras["webkit-repeat"] = {"terminal_browser": data["original"]["terminal_browser"]}
        self.assertEqual(ws_state(47, "terminal.enabled", "C", {"C": data}, [], {}), "未通过")

    def test_007_simulated_and_paired_evidence_are_separate(self):
        inputs = Inputs(pending=True)
        http, ws = definitions(inputs)
        simulations = supplements(inputs)
        events, failures = pages(inputs)
        self.assertEqual(set(failures["A"]), {"H065", "H097"})
        self.assertEqual(set(failures["D"]), {"H020", "H060", "H065", "H097", "H109"})
        self.assertEqual(len(http), 114)
        sockets = ws_rows(ws, {}, events, simulations)
        self.assertEqual(len(sockets), 66)
        self.assertEqual(sockets[6][-4:], ["仅模拟", "仅模拟", "未测试", "未测试"])
        self.assertEqual(sockets[22][-4:], ["仅模拟", "未测试", "未测试", "未测试"])
        self.assertEqual(sockets[64][-4:], sockets[22][-4:])
        self.assertEqual(sockets[2][-2:], ["未通过", "未通过"])
        self.assertFalse(any("通过" in row[-4:] for row in sockets))

    def test_previous_public_receipts_decoded_without_assigning_to_007(self):
        # The public 006 incremental run is a parser fixture only, never an input to report().
        path = SOURCE.parent / "006"
        pins = read_pins(PINS.with_name("006.json"))
        matrix = checked(path / "increment.json")
        for pair in "CD":
            sample = checked(path / f"service-{pair}.json")
            verify_service(sample, matrix, pins, pair, suite_names(pins))
            channels = checked(path / f"channels-{pair}.json")
            for subrun in [channels["original"], *channels["extra"].values()]:
                for name, row in subrun.items():
                    check_transcript(name, row)
            with self.assertRaises(ValueError):
                verify_service(sample, self.source[0], self.source[1], pair, self.source[2])

    def test_preserve_other_engines_and_original_close_diagnostics(self):
        pins = read_pins(PINS.with_name("006.json"))
        extras = checked(SOURCE.parent / "006/channels-C.json")["extra"]
        verify_extras(extras, pins)
        for change in (
            lambda rows: rows.pop("webkit"),
            lambda rows: rows.pop("webkit-close-1"),
            lambda rows: rows["firefox"].pop("workspace_presence"),
            lambda rows: rows["firefox-synthetic-paste"]["terminal_browser"].update(script="0" * 64),
            lambda rows: rows["webkit-close-1"]["terminal_browser"].pop("closeStatus"),
            lambda rows: rows["webkit-close-2"]["terminal_browser"]["closeStatus"].pop("Rust"),
        ):
            broken = deepcopy(extras)
            change(broken)
            with self.assertRaises(ValueError):
                verify_extras(broken, pins)


if __name__ == "__main__":
    unittest.main()
