"""INT-078 private control. Change only the page-level H101 matcher for this pinned fixture."""

import argparse
from hashlib import sha256
from pathlib import Path

from batch import BE, ROOT, git, require
from candidate_controls import bound
import input_023 as original

NAME = "rust_input_browser.mjs"
BEFORE = (
    b"const endpoint = (target) => target.origin === origin && target.pathname === base + '/project-files'"
)
AFTER = (
    b"const endpoint = origin + base + '/project-files?' + new URLSearchParams({ connectionEpoch: epoch })"
)


def exact(raw):
    require(
        sha256(raw).hexdigest() == original.INPUTS[NAME] and raw.count(BEFORE) == 1,
        "Review changed H101 fixture",
    )
    return raw.replace(BEFORE, AFTER)


def checksums(pins):
    raw = git(ROOT, "show", pins[BE] + ":scripts/" + NAME)
    return original.INPUTS | {NAME: sha256(exact(raw)).hexdigest()}


def stage(output, matrix, target, proof, pair, pins, env):
    lab = original.stage(output, matrix, target, proof, pair, pins, env)
    script = lab / "scripts" / NAME
    require(script.resolve() == script and script.stat().st_nlink == 1, "Use only a private staging copy")
    script.write_bytes(exact(script.read_bytes()))
    require(sha256(script.read_bytes()).hexdigest() == checksums(pins)[NAME], "Wrong fixture delta")
    return lab


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    run = bound(original.run, stage=stage, __file__=__file__)
    raise SystemExit(run(parser.parse_args()))
