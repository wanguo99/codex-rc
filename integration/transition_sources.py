"""Offline checks for 007 and 010 receipts from before the A report was extended."""

import ast
from hashlib import sha256
from types import SimpleNamespace

from batch import ROOT, git, require
from candidate_controls import bound
from scripts.build.common import digest
import transition_review as review
import upload_transport_results as results

TOOLS = ROOT / "integration"
BASELINE = "b4aa2a1b99bed7721ceea9f98880293221191ea59cbcb2e9ba153bd2d52406ea"
TRANSITION_SOURCE = "559ec7737113c4e1b120a1525e551b097e1da287"


def original_baseline(engines):
    # b5713e40 extended the offline A-group report after these runs. The
    # transition driver imports only ENGINES. Bind the receipt to the actual
    # archived script, and separately verify the value used by today's reader.
    raw = git(ROOT, "show", TRANSITION_SOURCE + ":integration/baseline_profiles.py")
    values = [
        ast.literal_eval(n.value)
        for n in ast.parse(raw).body
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "ENGINES"
    ]
    require(values == [engines], "Changed transition browser versions")
    recorded = sha256(raw).hexdigest()
    require(recorded == BASELINE, "Changed recorded transition tool")
    return recorded


def original_digest(path):
    if path == TOOLS / "baseline_profiles.py":
        return original_baseline(review.ENGINES)
    return digest(path)


def sources_007():
    return bound(results.sources, digest=original_digest)()


def sources_010():
    from candidate_transport import sources

    # Preserve both original validators. Only the recorded reporting module
    # comes from historical Git, and only after comparing browser versions.
    archived = SimpleNamespace(sources=bound(results.sources, digest=original_digest))
    return bound(sources, results=archived)()


def validate(number, data):
    require(number in {"007", "010"}, "Unsupported transition batch")
    reader = sources_007 if number == "007" else sources_010
    bound(results.validate, sources=reader)(data)
