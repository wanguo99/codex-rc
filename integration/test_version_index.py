"""Negative checks for the offline 001 version-management evidence join."""

from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from version_index import (
    ACCEPTANCE,
    CASES,
    PUBLIC,
    RECEIPTS_SHA,
    counts,
    encode,
    first_attempts,
    parse_log,
    review,
)


def public(name):
    return json.loads((PUBLIC / name).read_bytes())


class VersionIndexTests(unittest.TestCase):
    def setUp(self):
        self.receipts = public("receipts.json")

    def test_public_counters_and_first_failures(self):
        self.assertEqual(sha256(encode(self.receipts)).hexdigest(), RECEIPTS_SHA)
        totals = counts(self.receipts)
        self.assertEqual(sum(t["passes"] for t in totals.values()), 22)
        self.assertEqual(sum(t["browserPosts"] for t in totals.values()), 35)
        self.assertEqual(sum(t["jobs"] for t in totals.values()), 17)
        matrix = json.loads((ACCEPTANCE / "matrix.json").read_bytes())
        service = json.loads((ACCEPTANCE / "service-C.json").read_bytes())
        self.assertEqual(
            first_attempts(matrix, service, self.receipts), public("summary.json")["failedInitialLogsC"]
        )
        service["attempts"]["update_flows"][0]["exit"] = 0
        with self.assertRaises(ValueError):
            first_attempts(matrix, service, self.receipts)

    def test_relabelled_counter_and_offer_changes_are_rejected(self):
        for suite, case, field, value in (
            ("binding", "portable", "portableOffer", False),
            ("polling", "manual", "mockWakes", 2),
            ("polling", "manual", "periods", [500]),
            ("flows", "replaced", "peerChecks", 0),
        ):
            with self.subTest(case=case, field=field), self.assertRaises(ValueError):
                receipts = public("receipts.json")
                receipts[suite]["cases"][case]["Python"][field] = value
                counts(receipts)
        del self.receipts["flows"]["cases"]["loss"]
        with self.assertRaises(ValueError):
            counts(self.receipts)

    def test_exact_service_headers_and_pass_rows(self):
        group = {"frontendSha256": "web", "binarySha256": "program"}
        cases = self.receipts["flows"]["cases"]
        lines = []
        for service in ("Rust", "Python"):
            lines.append(
                f"{service} dist.sha256=web" + (" binary.sha256=program" if service == "Rust" else "")
            )
            for name in CASES["flows"]:
                row = cases[name]
                values = " ".join(f"{k}={row[service][k]}" for k in ("browserPosts", "jobs", "peerChecks"))
                lines.append(f"PASS {service} {name} {row['scriptTag']} H006/H007 {values}")
        raw = "\n".join(lines).encode()
        headers, parsed = parse_log("flows", raw, group)
        self.assertEqual(headers, {"Rust": 1, "Python": 10})
        self.assertEqual(parsed, cases)
        for bad in (
            raw.replace(b"program", b"other"),
            raw.replace(b"Python dist.sha256=web", b"Python dist.sha256=different"),
            raw.replace(b"PASS Python", b"PASS Rust"),
            raw.replace(b"jobs=1", b"jobs=2"),
            raw.replace(b"F24-010", b"F24-011"),
            raw.replace(b"PASS", b"FAIL", 1),
            raw + b"\n" + lines[1].encode(),
            raw + b"\nFAIL",
        ):
            with self.assertRaises(ValueError):
                parse_log("flows", bad, group)

    def test_unknown_misplaced_and_duplicate_citations(self):
        files = public("summary.json")["scripts"]
        original = (PUBLIC / "interactions.tsv").read_text(encoding="utf-8")
        expected = {
            w: (title, owner)
            for w, title, owner, *_ in (line.split("\t") for line in original.splitlines()[1:])
        }
        self.assertEqual(len(expected), 120)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.tsv"
            path.write_text(original, encoding="utf-8")
            self.assertEqual(
                review(path, expected, files)["interactions"], public("summary.json")["interactions"]
            )
            for text in (
                original.replace("planned:", "other:", 1),
                original.replace("planned:", "planned:9999,", 1),
                original.replace("planned:", "planned:p20-1,", 1),
                original.replace("F24-021", "F24-020", 1),
                original + original.splitlines()[1] + "\n",
                original.rsplit("\n", 2)[0] + "\n",
            ):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    review(path, expected, files)


if __name__ == "__main__":
    unittest.main()
