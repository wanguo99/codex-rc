"""015 appearance evidence. Offline only."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import unittest

from batch import FE, ROOT, git
import theme


def report():
    return json.loads((theme.BOOK / "theme.json").read_bytes())


def sample(code=0, note=None, error=""):
    body = theme.TAG + json.dumps(note) + "\n" if note else ""
    if not code:
        body += theme.PASS + "\n"
    return subprocess.CompletedProcess([], code, body.encode(), error.encode())


class Theme(unittest.TestCase):
    def test_same_engineering_failure(self):
        source = json.loads((theme.BOOK / "engineering-D-first.json").read_bytes())
        proof = report()
        failure = source["suites"]["frontend"]
        self.assertEqual(
            (source["group"], source["matrix"], source["frontendSha256"]),
            ("D", proof["matrix"], proof["webSha256"]),
        )
        first = proof["first"]
        self.assertEqual(
            (source["run"], source["batch"], failure["exit"], failure["status"]),
            (first["run"], first["batch"], first["exit"], "failed"),
        )
        self.assertEqual(failure["reports"]["browser.log"], first["browserSha256"])
        self.assertEqual(failure["logSha256"], first["logSha256"])
        self.assertEqual(
            failure["browser"],
            dict(
                actual=first["actual"],
                expected=first["expected"],
                assertion=first["assertion"],
                caller=first["call"],
                entry="tab-sessions.mjs",
                operator="strictEqual",
                field="color-scheme",
            ),
        )

    def test_separate_first_failure_and_repeats(self):
        proof = report()
        pins, matrix = theme.reviewed("015")
        self.assertEqual(
            (proof["source"], proof["matrix"], proof["webSha256"]),
            (pins[FE], matrix["batch"], matrix["groups"]["D"]["frontendSha256"]),
        )
        self.assertFalse(proof["serviceTested"])
        self.assertEqual(
            proof["first"],
            dict(
                batch=theme.BATCH,
                run=theme.RUN,
                logSha256=theme.LOG,
                browserSha256=theme.ARCHIVE,
                exit=1,
                assertion=280,
                call=330,
                actual="light",
                expected="dark",
            ),
        )
        self.assertEqual(proof["toolSha256"], sha256(Path(theme.__file__).read_bytes()).hexdigest())
        self.assertEqual(
            [(r["index"], r["observed"]) for r in proof["repeats"]], [(1, False), (2, False), (3, True)]
        )
        for i, r in enumerate(proof["repeats"], 1):
            self.assertEqual(dict(index=i, **theme.outcome(sample(note=r.get("observation")), i == 3)), r)

    def test_preserves_predicate_and_actions(self):
        raw = git(ROOT, "show", report()["source"] + ":rust-frontend/" + theme.NAME)
        code = theme.observed(raw)
        self.assertEqual(sha256(code.encode()).hexdigest(), report()["observationSha256"])
        self.assertEqual(code.replace(theme.BEFORE, "").replace(theme.AFTER, "").encode(), raw)
        self.assertIn(theme.START, code)
        with self.assertRaises(ValueError):
            theme.observed(raw + b"\n")

    def test_does_not_promote_shifted_or_missing_assertion(self):
        error = (
            "/private/"
            + theme.NAME
            + ":330:3 "
            + theme.NAME
            + ":280:12 "
            + "actual: 'light' expected: 'dark' operator: 'strictEqual'"
        )
        r = theme.outcome(sample(1, error=error), False)
        self.assertFalse(r["passed"])
        self.assertEqual((r["failure"], r["lines"]), ("scheme", [280, 330]))
        self.assertNotIn("private", json.dumps(r))
        r = theme.outcome(sample(1, error=error.replace("330:3", "337:3")), False)
        self.assertEqual(r["failure"], "other")
        with self.assertRaises(ValueError):
            theme.outcome(sample(), True)
        with self.assertRaises(ValueError):
            theme.initial(b"other", b"other")

    def test_scope_and_order(self):
        note = report()["repeats"][2]["observation"]
        for change in ("extra", "time", "request", "kind", "incomplete"):
            r = deepcopy(note)
            if change == "extra":
                r["events"][0]["other"] = "discard"
            if change == "time":
                r["events"][-1]["us"] = 0
            if change == "request":
                r["network"].append(["start", "POST"])
            if change == "kind":
                r["events"][0]["kind"] = "other"
            if change == "incomplete":
                r["events"].pop()
            with self.assertRaises(ValueError):
                theme.trace(r)
        with self.assertRaises(ValueError):
            theme.outcome(sample(note=note), False)
        with self.assertRaises(ValueError):
            theme.outcome(sample(note=note | {"complete": False}), True)
