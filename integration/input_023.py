"""INT-078. Single-slot unmodified 023 D input_browser suite, including the Python reference."""

import argparse
from pathlib import Path

from candidate_controls import bound
import order_023_seen as locked

SUITES = ("input_browser",)
INPUTS = {
    "rust_regression.py": locked.service.DRIVER,
    "test_rust_input_browser.py": "e1d24da90c05dd33589d5ca12efa6cbfa8ef687dd1bd93676e3ecd06a04b81e4",
    "rust_input_browser.mjs": "97521c9e9e470c79c5c41f143875a3174db732f88538e40756853415f852d108",
}

# Both tests use the same pinned Rust driver, Web package, matrix verifier and private network.
reviewed = bound(locked.reviewed, SUITES=SUITES, INPUTS=INPUTS)
candidate = bound(locked.candidate, reviewed=reviewed, SUITES=SUITES)
stage = bound(locked.stage, INPUTS=INPUTS)
run = bound(locked.run, SUITES=SUITES, reviewed=reviewed, stage=stage, candidate=candidate, __file__=__file__)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
