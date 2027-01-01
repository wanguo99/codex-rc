"""Exercise the frontend-only entry point and the scope of archive checks."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe13_lookup as lookup
from fe13_lab import source_record

COMMIT = "a" * 40


class PublishedFiles(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.data = {name: name.encode() for name in lookup.FILES}
        self.data["summary.json"] = b"{}"
        self.pin = self.write_publication()

    def write_publication(self):
        checks = []
        for name, raw in self.data.items():
            (self.folder / name).write_bytes(raw)
            checks.append(f"{sha256(raw).hexdigest()}  {name}\n")
        sums = "".join(checks).encode()
        (self.folder / "SHA256SUMS").write_bytes(sums)
        return sha256(sums).hexdigest()

    def test_repacked_files_need_the_independently_published_digest(self):
        self.assertEqual(lookup.read_bundle(self.folder, self.pin), self.data)
        self.data["python-failures.jsonl"] += b"extra"
        self.write_publication()
        with self.assertRaisesRegex(ValueError, "published checksum"):
            lookup.read_bundle(self.folder, self.pin)

    def test_missing_changed_and_duplicate_inputs(self):
        for name in lookup.FILES:
            with self.subTest(name=name):
                path = self.folder / name
                path.unlink()
                with self.assertRaises(FileNotFoundError):
                    lookup.read_bundle(self.folder, None)
                path.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "checksums"):
                    lookup.read_bundle(self.folder, self.pin)
                path.write_bytes(self.data[name])
        sums = self.folder / "SHA256SUMS"
        sums.write_bytes(sums.read_bytes() * 2)
        with self.assertRaisesRegex(ValueError, "checksums"):
            lookup.read_bundle(self.folder, None)

    def test_no_implicit_downgrade_on_missing_git(self):
        with patch.object(lookup.observations, "git_sources", side_effect=FileNotFoundError):
            with self.assertRaises(FileNotFoundError):
                lookup.lookup(self.folder, COMMIT, [])
            with self.assertRaisesRegex(ValueError, "published checksum"):
                lookup.lookup(self.folder, COMMIT, [], archive="")

    def test_selection_must_resolve_before_any_output(self):
        for keys in (["W19-346", "W00-000"], ["F01-001", "F01-001"]):
            with self.assertRaisesRegex(ValueError, "ID"):
                lookup.lookup(self.folder, COMMIT, keys)
        with self.assertRaisesRegex(ValueError, "full candidate"):
            lookup.lookup(self.folder, "HEAD", [])

    def test_archive_derives_origins_instead_of_trusting_source_fields(self):
        main = "d" * 40
        backend = "e" * 40
        a = source_record(COMMIT, "origin", main, "b" * 40, backend)
        b = source_record(COMMIT, "rust", main, "c" * 40, backend)
        groups = {"A": {"source": a}, "B": {"source": {**b, "frontend": main, "backendTree": "f" * 40}}}
        with patch.object(lookup, "inventory_commit", return_value=main):
            self.assertEqual(lookup.archive_sources(COMMIT, groups), {"A": a, "B": b})
            groups["A"]["source"]["tree"] = "bad"
            with self.assertRaisesRegex(ValueError, "declared tree"):
                lookup.archive_sources(COMMIT, groups)


class LookupLinks(unittest.TestCase):
    def test_every_entry_links_to_its_own_rows(self):
        rows = lookup.frozen_rows()
        observed = {k: {"id": k} for k, row in sorted(rows.items()) if "stage" in row}
        refs = {"W19-772": [{"field": "discardedW", "attempt": 1, "line": 7}]}
        entries = list(lookup.details(rows, rows, observed, refs))
        self.assertEqual(len(entries), 8600)
        self.assertEqual(len(observed), 7152)
        self.assertEqual(sum("scope" in row for row in entries), 500)
        self.assertEqual(sum("independent" in row for row in entries), 166)
        self.assertEqual(sum("successors" in row for row in entries), 6)
        scope = (lookup.BOOK / "mappings/independent.jsonl").read_bytes().splitlines()
        table = lookup.MAPPING.with_name("frontend-fe13-independent.tsv").read_text().splitlines()
        live = list(observed)
        for line, row in enumerate(entries, 1):
            key = row["id"]
            self.assertEqual(row["mapping"], f"{lookup.MAPPING.name}:{line}")
            if "scope" in row:
                self.assertEqual(json.loads(scope[int(row["scope"].split(":")[1]) - 1])["id"], key)
                self.assertEqual(row["interactions"], [])
            if "independent" in row:
                self.assertEqual(table[int(row["independent"].split(":")[1]) - 1].split("\t")[0], key)
            keys = row.get("activeW", row.get("successors", [key]))
            self.assertEqual(row["interactions"], [observed[k] for k in keys])
            self.assertEqual(row["attemptReferences"], {k: refs[k] for k in keys if k in refs})
            self.assertEqual([live[n - 1] for n in row["observationLines"].values()], keys)
