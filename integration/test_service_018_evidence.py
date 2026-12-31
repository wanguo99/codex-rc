"""Rebuild every successful HTTP observation file from the published 018 evidence."""

from hashlib import sha256
import json
import unittest

from batch import BE, FE, ROOT, read_pins
from message_states import unique
import service_018 as probe
import service_018_contrast as direct
import service_018_ui as ui

BOOK = ROOT / "docs/acceptance/018"


def load(name):
    return json.loads((BOOK / name).read_bytes(), object_pairs_hook=unique)


def rows(name):
    return [json.loads(line, object_pairs_hook=unique) for line in (BOOK / name).read_bytes().splitlines()]


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.matrix = load("matrix.json")
        self.pins = read_pins(probe.PINS)

    def binding(self, data, pair):
        issued = self.matrix["groups"][pair]
        self.assertEqual(data["batch"], self.matrix["batch"])
        self.assertEqual(data["run"], issued["run"])
        self.assertEqual(data["web"], issued["frontendSha256"])
        if "binary" in data:
            self.assertEqual(data["binary"], issued["binarySha256"])
            self.assertEqual(data["pins"], self.pins)
        if "matrixSource" in data:
            self.assertEqual(data["pair"], pair)
            self.assertEqual(data["inventory"], probe.INVENTORY)
            self.assertEqual(
                data["matrixSource"][:2], [self.pins[BE], self.pins["main" if pair == "C" else FE]]
            )
            self.assertRegex(data["matrixSource"][2], r"^[a-f0-9]{64}$")

    def test_reconstruct_018_captures_from_http_evidence(self):
        ids = {f"H{i:03d}" for i in range(1, 115)}
        for pair in "CD":
            data = load(f"service-{pair}.json")
            self.binding(data, pair)
            report = data["results"]
            self.assertEqual(report["http"].keys(), ids)
            self.assertEqual(data["suites"], list(probe.SUITES))
            self.assertEqual(report["attempts"].keys(), set(data["suites"]))
            self.assertEqual(data["exit"], int(bool(report["initialFailures"])))
            attempts = {}
            observations = {}
            for name, history in report["attempts"].items():
                (first,) = history
                first = dict(first)
                self.assertEqual(first.pop("mode"), "initial")
                attempts[name] = first
                if not first["exit"]:
                    observations[name] = []
            for op, sides in report["http"].items():
                for side, kinds in sides.items():
                    for kind, codes in kinds.items():
                        for code, names in codes.items():
                            for name in names:
                                observations[name].append([op, side, kind, int(code)])
            for name, values in observations.items():
                raw = dict(
                    format="rust-contract-v1",
                    script=f"test_rust_{name}.py",
                    inventory=data["inventory"],
                    binarySha256=data["binary"],
                    observations=sorted(values),
                )
                text = json.dumps(raw, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
                self.assertEqual(sha256(text.encode()).hexdigest(), attempts[name]["capture"])
                self.assertEqual(len(values), attempts[name]["samples"])
            self.assertEqual(
                probe.summarize(ids, probe.SUITES, [("initial", attempts, observations)]), report
            )

    def test_independent_api_verdicts(self):
        entries = rows("service-contrast.jsonl")
        variants = (*direct.VARIANTS, "archive")
        self.assertEqual(
            [(r["group"], r["case"]) for r in entries], [(g, v) for g in "ABCD" for v in variants]
        )
        for row in entries:
            group, case = row["group"], row["case"]
            self.binding(row, group)
            data = row["result"]
            if case == "archive":
                for sample in data["cases"]:
                    observed = {key: sample[key] for key in direct.integrity.FIELDS}
                    self.assertEqual(
                        direct.integrity.validate(group, sample["case"], observed),
                        sample["matchesExpectedRead"],
                    )
                self.assertEqual(row["passed"], direct.archive_ok(data))
            else:
                metrics = {key: data[key] for key in ("group", "variant", "models")}
                self.assertEqual(row["passed"], direct.catalog_ok(metrics, group, case))

    def test_separate_web_driver_and_import_proof(self):
        records = rows("service-ui.jsonl")
        self.assertEqual([(r["group"], r["case"]) for r in records], [(g, v) for g in "AB" for v in ui.CASES])
        for item in records:
            self.binding(item, item["group"])
            peer = self.matrix["groups"][{"A": "C", "B": "D"}[item["group"]]]
            self.assertEqual(item["peer"], peer["run"])
            self.assertEqual(item["web"], peer["frontendSha256"])
            self.assertEqual(
                item["accepted"], not item["exit"] and ui.check(item["case"], item["observation"])
            )
        for pair in "CD":
            data = load(f"service-import-{pair}.json")
            self.binding(data, pair)
            expected = dict(step=6, code=1, expected=1, fallback=0, reconnect=1, blocked=0, errors=0)
            self.assertEqual(data["accepted"], not data["exit"] and data["observation"] == expected)

    def test_report_failures_and_input_mismatches_remain_distinct(self):
        first = load("service-ui-interrupted.json")
        self.binding(first, "A")
        self.assertIsNone(first["exit"])
        self.assertEqual(first["skipped"], 9)
        self.assertFalse(first["accepted"])
        for suffix, failure in (("2", ("A", "create-invalid")), ("3", ("B", "invalid"))):
            records = rows("service-ui-attempt" + suffix + ".jsonl")
            self.assertEqual(len(records), 10)
            self.assertEqual([(r["group"], r["case"]) for r in records if r["exit"]], [failure])
            for row in records:
                self.binding(row, row["group"])
                self.assertFalse(row["exit"] and row["accepted"])

    def test_old_key_rejected_on_both_sides(self):
        for pair in "CD":
            data = load(f"service-held-{pair}.json")
            self.binding(data, pair)
            seen = data["observations"]
            self.assertEqual(seen.keys(), {"Python", "Rust"})
            self.assertEqual(data["matched"], not data["exit"] and seen["Python"] == seen["Rust"])
            for side, sample in seen.items():
                self.assertEqual(sample["nativeReplies"], 0)
                self.assertEqual(sample["H092"], 200)
                self.assertEqual(sample["H091"], {"Python": 404, "Rust": 503}[side])

    def test_socket_errors_remain_visible(self):
        for pair in "CD":
            seen = set()
            for r in rows(f"service-terminal-{pair}.jsonl"):
                self.binding(r, pair)
                key = (r["engine"], r["observe"], r["candidateOnly"])
                self.assertNotIn(key, seen)
                seen.add(key)
                sides = r["steps"]
                self.assertEqual(
                    not r["exit"],
                    sides["Rust"]["completed"] and (r["candidateOnly"] or sides["Python"]["completed"]),
                )
                self.assertEqual(
                    r["accepted"],
                    not r["exit"]
                    and all(not x["sockets"] or x["sockets"] == [1, 0, 1] for x in sides.values()),
                )
            self.assertTrue(
                {(engine, flag, False) for engine in ("webkit", "firefox") for flag in (False, True)} <= seen
            )
            close = load(f"service-close-{pair}.json")
            self.binding(close, pair)
            self.assertEqual(close["errors"].keys(), {"Python", "Rust"})
            self.assertEqual(
                close["accepted"],
                not close["exit"]
                and all(
                    close["steps"][name]["sockets"] == [1, 0, 1]
                    and errors == dict(page=0, console=0, terminal=0)
                    for name, errors in close["errors"].items()
                ),
            )


if __name__ == "__main__":
    unittest.main()
