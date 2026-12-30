"""Check the A-only message receipts offline. No browser or service is launched."""

import json
import unittest

import message_states as lab


def example(engine="chromium"):
    return [
        dict(id=name, engine=engine, version=lab.VERSIONS[engine], checks=steps.copy(), passed=True)
        for name, steps in lab.STEPS.items()
    ]


def output(*rows):
    return b"private diagnostic\n" + b"".join(lab.PREFIX + json.dumps(row).encode() + b"\n" for row in rows)


class Messages(unittest.TestCase):
    def test_published_browser_receipts_retain_the_fixture_scope(self):
        for number in lab.BATCHES:
            path = lab.ROOT / f"docs/acceptance/{number}/message-states.json"
            data = json.loads(path.read_bytes())
            pins, matrix = lab.published(number)
            record = matrix["groups"]["A"]
            self.assertEqual(
                (data["number"], data["batch"], data["main"]), (number, matrix["batch"], pins["main"])
            )
            self.assertEqual(data["matrixSha256"], lab.MATRICES[matrix["batch"]])
            self.assertEqual((data["group"], data["run"]), ("A", record["run"]))
            self.assertEqual(data["frontendSha256"], record["frontendSha256"])
            self.assertEqual(data["frontendFiles"], record["frontendFiles"])
            self.assertEqual(data["runnerSha256"], lab.digest(lab.Path(lab.__file__)))
            self.assertEqual(data["probeSha256"], lab.digest(lab.PROBE))
            self.assertEqual(data["mode"], "workspace-fixture")
            self.assertFalse(data["serviceStarted"])
            self.assertEqual([r["engine"] for r in data["results"]], list(lab.ENGINES))
            for r in data["results"]:
                self.assertTrue(r["complete"] and r["passed"])
                self.assertEqual(r["exit"], 0)
                self.assertEqual(r["rows"], example(r["engine"]))

    def test_published_a_sources(self):
        runs = set()
        for number, batch in lab.BATCHES.items():
            pins, matrix = lab.published(number)
            self.assertEqual(matrix["batch"], batch)
            self.assertEqual(pins["main"], "315a1e8b986f4692015035fe19a591ed0c86f46a")
            record = matrix["groups"]["A"]
            self.assertEqual(record["profile"], "config-origin-backend-origin-frontend")
            self.assertEqual(record["frontendFiles"], 221)
            runs.add(record["run"])
        self.assertEqual(len(runs), 2)
        with self.assertRaises(ValueError):
            lab.published("006")

    def test_both_messages_on_each_engine(self):
        for engine in lab.ENGINES:
            rows = example(engine)
            received = lab.parse(output(*rows), engine, 0)
            self.assertTrue(received["passed"] and received["complete"])
            self.assertEqual(received["rows"], rows)
            self.assertNotIn("private", json.dumps(received))

    def test_failure_retains_prefix_and_independent_second_check(self):
        first, second = example()
        first["checks"] = first["checks"][:2]
        first["passed"] = False
        received = lab.parse(output(first, second), "chromium", 1)
        self.assertFalse(received["passed"])
        self.assertTrue(received["complete"])
        self.assertEqual(received["rows"], [first, second])
        with self.assertRaises(ValueError):
            lab.parse(output(first, second), "chromium", 0)

    def test_timeout_and_cleanup_failure_are_not_a_pass(self):
        first, second = example()
        timeout = lab.parse(output(first), "chromium", 124)
        self.assertEqual(timeout["rows"], [first])
        self.assertFalse(timeout["complete"])
        self.assertFalse(timeout["passed"])
        cleanup = lab.parse(output(first, second), "chromium", 1)
        self.assertTrue(cleanup["complete"])
        self.assertFalse(cleanup["passed"])
        missing = dict(first, checks=[], version=None, passed=False)
        self.assertFalse(lab.parse(output(missing), "chromium", 1)["passed"])

    def test_require_order_and_exact_fields(self):
        first, second = example()
        for raw in (
            output(),
            output(first),
            output(second, first),
            output(first, first),
            output(first, second, second),
            output(dict(first, hidden="private"), second),
            output(dict(first, version=None), second),
            output(dict(first, passed=1), second),
            output(dict(first, checks=first["checks"][:-1]), second),
            output(dict(first, checks=first["checks"][::-1]), second),
            output(dict(first, engine="webkit"), second),
            output(dict(first, version="0.1"), second),
            output(first, second).replace(b'"id":', b'"id":"other","id":', 1),
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                lab.parse(raw, "chromium", 0)


if __name__ == "__main__":
    unittest.main()
