"""Offline TAP classification and published epoch evidence. Starts no browser."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import unittest

import pane_epoch as lab
from scripts.build.common import digest


def sample():
    lines = [lab.HEAD.decode().rstrip(), "TAP version 13"]
    for n in range(1, 366):
        name = lab.SUBJECT if n == 26 else f"other-{n}"
        if n == 26:
            lines.extend(
                [
                    f"# Subtest: {name}",
                    f"not ok 26 - {name}",
                    f"  location: private/{lab.TEST}:68:3",
                    lab.RESPONSE,
                    f"    private/{lab.TEST}:91:47",
                    "    private/tests/workspace/fixture.mjs:1806:5",
                ]
            )
        else:
            lines.extend([f"# Subtest: {name}", f"ok {n} - {name}"])
    lines.extend(
        [
            "1..365",
            "# tests 365",
            "# pass 364",
            "# fail 1",
            "# cancelled 0",
            "# skipped 0",
            "# todo 0",
            "test-frontend/browser 9s",
            "test-frontend: exit 1",
        ]
    )
    return ("\n".join(lines) + "\n").encode()


def single(status):
    name = lab.SUBJECT
    text = ["TAP version 13", f"# Subtest: {name}", f"{'not ok' if status else 'ok'} 1 - {name}"]
    if status:
        text.extend([lab.RESPONSE, "    private/access-terminal.test.mjs:91:47"])
    text.extend(
        [
            "1..1",
            "# tests 1",
            f"# pass {1 - status}",
            f"# fail {status}",
            "# cancelled 0",
            "# skipped 0",
            "# todo 0",
        ]
    )
    return ("\n".join(text) + "\n").encode()


class Epoch(unittest.TestCase):
    def test_only_one_matching_initial_error(self):
        body = sample()
        row = lab.first(body)
        self.assertEqual(row["logSha256"], sha256(body).hexdigest())
        self.assertEqual(row["counts"]["failedTests"], [26])
        self.assertEqual(row["error"], "Network.getResponseBody")
        self.assertNotIn("private", json.dumps(row))
        for bad in (
            body.replace(b"91:47", b"95:3"),
            body.replace(b"on epoch", b"on logout"),
            body.replace(b"# tests 365", b"# tests 367"),
            body.replace(b"not ok 26", b"ok 26"),
            body.replace(b"Network.getResponseBody", b"AssertionError"),
            body + body,
        ):
            with self.assertRaises(ValueError):
                lab.first(bad)

    def test_replay_never_inherits_a_pass_or_the_previous_error(self):
        def parse(raw, status, stderr=b""):
            return lab.result(subprocess.CompletedProcess([], status, raw, stderr))

        self.assertTrue(parse(single(0), 0)["passed"])
        failure = parse(single(1), 1)
        self.assertEqual(failure["reason"], "response-body")
        self.assertEqual(failure["lines"], [91])
        self.assertNotIn("private", json.dumps(failure))
        self.assertEqual(parse(single(1).replace(b"91:47", b"92:7"), 1)["reason"], "test")
        self.assertEqual(parse(single(1).replace(b"response.json", b"other"), 1)["reason"], "test")
        for raw, code, err in (
            (single(0).replace(b"epoch", b"revoked"), 0, b""),
            (single(0), 0, b"private"),
            (single(0) + single(0), 0, b""),
            (b"", 124, b""),
        ):
            self.assertFalse(parse(raw, code, err)["passed"])

    def test_published_evidence_and_previous_record_are_separate(self):
        folder = lab.ROOT / "docs/acceptance/009"
        matrix = lab.checked(folder / "increment.json")
        record = lab.checked(folder / "pane-epoch.json")
        old = lab.earlier()
        self.assertEqual(record["earlier"], old)
        self.assertNotEqual(record["batch"], old["batch"])
        self.assertNotEqual(record["webSha256"], old["webSha256"])
        self.assertEqual(record["batch"], matrix["batch"])
        self.assertEqual(record["run"], matrix["groups"]["B"]["run"])
        self.assertEqual(record["webSha256"], matrix["groups"]["B"]["frontendSha256"])
        self.assertEqual(record["evidenceSha256"], digest(folder / "increment.json"))
        self.assertEqual(record["pins"], lab.read_pins(lab.ROOT / "integration/batches/009.json"))
        self.assertEqual(
            record["tools"], lab.selected_tools("mock") | {"pane_epoch.py": digest(Path(lab.__file__))}
        )
        self.assertIs(record["serviceTested"], False)
        self.assertEqual(record["case"], "68-epoch")
        self.assertEqual(record["initial"]["logSha256"], lab.LOG)
        self.assertEqual(record["initial"]["counts"]["failedTests"], [26])
        self.assertEqual(record["initial"]["exit"], 1)
        self.assertEqual(record["playwright"], old["playwright"])
        for path, field in ((lab.TEST, "scriptSha256"), ("tests/workspace/fixture.mjs", "workspaceSha256")):
            for number in ("008", "009"):
                sha = lab.read_pins(lab.ROOT / f"integration/batches/{number}.json")[lab.FE]
                self.assertEqual(
                    record[field],
                    sha256(lab.git(lab.ROOT, "show", f"{sha}:rust-frontend/{path}")).hexdigest(),
                )
        self.assertEqual(
            [(r["round"], r["engine"]) for r in record["cases"]],
            [(n, e) for n in range(1, lab.ROUNDS + 1) for e in lab.ENGINES],
        )
        for row in record["cases"]:
            self.assertRegex(row["stdout"], "^[a-f0-9]{64}$")
            self.assertIs(row["passed"], row["exit"] == 0 and "reason" not in row)


if __name__ == "__main__":
    unittest.main()
