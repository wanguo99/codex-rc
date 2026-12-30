"""Pin new engineering and service measurements to the 010 cohort; import no historical verdicts."""

import json

from batch import ROOT, require
from browser_matrix import verdict
from candidate_methods import BATCH, BOOK, COMPARISON, PIN_FILE, PINS, TOOLS, reviewed
from candidate_method_receipts import verify as verify_methods
from candidate_units import ledger, separate
from joint_repeat import review as check_retests
from scripts.build.common import digest
from verify_matrix import expect

# Scope the fixed implementation to new immutable inputs. Other tools in the same process
# retain the 007 selectors. Every invocation checks the complete source set and matrix.
frozen = separate("protocol_review_inputs")
frozen.SOURCE = BOOK
frozen.PINS = PIN_FILE
frozen.INDEX = COMPARISON
frozen.JOINT = BATCH


class Inputs(frozen.Inputs):
    def __init__(self, pending=False):
        public = reviewed()
        expected = ledger()
        super().__init__(pending)
        require(
            self.pins == PINS and self.matrix == public and self.ledger == expected,
            "Expected a complete 010 comparison",
        )
        for path in ("changes.tsv", "remaining.tsv"):
            self.bind(COMPARISON / "ledger" / path)
        self.bind(COMPARISON / "upload-delta.json")
        self.bind(COMPARISON / "upload-delta-changes.tsv")
        self.bind(COMPARISON.parent / "007/ledger/changes.tsv")
        for script in (
            "candidate_method_receipts",
            "candidate_methods",
            "candidate_review_inputs",
            "candidate_units",
            "protocol_review_inputs",
        ):
            self.bind(TOOLS / (script + ".py"))
        verify_methods(self)
        self.extra_tables = {}

    def optional(self, name, *, required=False):
        if required and not self.pending:
            require((BOOK / (name + ".json")).is_file(), "Await 010 receipt: " + name)
        return super().optional(name, required=required)

    def add(self, name, header, rows):
        require(name not in self.extra_tables and rows, "Duplicate or empty table")
        self.extra_tables[name] = (header, rows)

    def retests(self, name, first, prior=None):
        """Link every unsuccessful primary row to its same-input repeat, keeping clients separate."""
        docs = {name + ".jsonl": digest(self.bind(BOOK / (name + ".jsonl")))}
        if prior is not None:
            docs[prior + ".jsonl"] = digest(self.bind(BOOK / (prior + ".jsonl")))
        old = self.lines(prior) if prior else []
        data = expect(
            self.read("retests/" + name),
            suite=name,
            sources=docs,
            tool=digest(self.bind(TOOLS / "joint_repeat.py")),
        )
        fresh = data["repeat"]
        for r in old + fresh:
            verdict(r, self.matrix)
        bound = json.loads(json.dumps(check_retests(first, old, fresh)))
        expect(data, **bound)
        return data

    def publish(self, dest, tables, counts):
        require(not self.extra_tables.keys() & tables.keys(), "Table collision")
        require(self.pending or not self.missing, "No partial publication")
        if self.pending:
            require(not dest.resolve().is_relative_to(ROOT), "Keep drafts outside the repository")
        return super().publish(dest, tables | self.extra_tables, counts)


def approved(inputs, name, sha):
    """Tie a manual observation to the reviewed public receipt, never to a similar file name."""
    path = inputs.bind(BOOK / name)
    require(digest(path) == sha, "Review the new 010 outcome of " + name)
    return path
