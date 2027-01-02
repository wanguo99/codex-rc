"""Separate 010 protocol input provenance from the revision of its current readers."""

from hashlib import sha256

from batch import ROOT, git, require

ORIGINAL = "09a0ae67bbd089f87a4fc47d510c1ab12d271d56:integration/"
READERS = {
    "integration/candidate_units.py": "d17b5a6b96c1c1fa05b3a9b081195aed95acaac7b5d872a9bfa653a6c35dc4bc",
    "integration/candidate_contract_links.py": "5921b0d2f62d621bb1492a6390712a446e41680e2174f4ac25f0299c65e31c5a",
}


def original_digest(name):
    return sha256(git(ROOT, "show", ORIGINAL + name)).hexdigest()


def protocol_input(key, expected):
    """Validate the published digest and pin today's reader separately, including the caller itself."""
    if key not in READERS:
        return expected
    require(original_digest(key.removeprefix("integration/")) == expected, "Changed 010 protocol input")
    return READERS[key]


def check_collector(observed, current):
    """Keep a published collection tied to its original toolchain as a whole."""
    if observed != current:
        frozen = {name: original_digest(name) for name in current}
        require(observed == frozen, "Changed historical collector")
