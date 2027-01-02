"""Historical-test control only. Exercise the 013 fixture against the identical 014 Web."""

import argparse
from hashlib import sha256
from pathlib import Path

from batch import ROOT, git, require
from candidate_controls import bound
import check_014 as now
from scripts.build.common import digest

OLD = "08d9a192712721522633c3819523bdc7b32a429f70b0687428fc6dee7e9659ab"
NAME = "check-014-prior.test.mjs"
LANE = "prior"


def original():
    content = git(ROOT, "show", f"{now.BEFORE}:rust-{now.PATH}/{now.SUITE}")
    require(sha256(content).hexdigest() == OLD, "Unknown historical fixture")
    return content


def fingerprints():
    effects = (
        git(ROOT, "diff", "--name-only", now.BEFORE, now.BRANCH, "--", "rust-frontend").decode().splitlines()
    )
    require(set(effects) == {f"rust-{now.PATH}/{f}" for f in now.MOCK}, "Different dependencies or Web")
    original()
    return dict(
        prior=dict(commit=now.BEFORE, source=OLD, driver=digest(Path(__file__))), **now.fingerprints()
    )


def binding(matrix):
    targets, meta = now.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Historical fixture control only")
    return [f"B-{e}-prior{n}" for e in now.lab.ENGINES for n in (1, 2, 3)]


def arguments(lane, label):
    require(label in profiles(lane), "Unexpected profile")
    return label.split("-")[1], [
        "node",
        "--test",
        "--test-reporter=tap",
        "--test-concurrency=1",
        "--test-name-pattern=^W16-162/179/186/191 verify",
        str(now.PATH / NAME),
    ]


def verify(src, meta, group):
    require(group == "B", "Not a mock control")
    now.lab.verify(src, meta, group)
    target = src / now.PATH / NAME
    require(target.resolve() == target, "Linked fixture")
    if not target.exists():
        with target.open("xb") as output:
            output.write(original())
    require(
        digest(target) == OLD and digest(target.with_name(now.SUITE)) == now.MOCK[now.SUITE],
        "Wrong control",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--retry", nargs="+")
    p.set_defaults(lane=LANE)
    run = bound(
        now.lab.run,
        profiles=profiles,
        arguments=arguments,
        verify=verify,
        binding=binding,
        fingerprints=fingerprints,
    )
    raise SystemExit(run(p.parse_args()))
