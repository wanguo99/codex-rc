"""015 only. Repeat actual B/D file destinations and isolate FE13 focus checks."""

import argparse
from hashlib import sha256
from pathlib import Path

from batch import FE, ROOT, git, require
from candidate_controls import bound
from evidence import checked_group, context
from frontend_increment import RECORDS, reviewed
from rollup import tls_files
import scope_012 as lab
from scripts.build.common import digest, read

HERE = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs/acceptance/015"
PINS = "1fba63f7779f89ba52bfbce0d932e308cfa802fbee2f9b2f2c021e390c1b3040"
MATRIX = "6c51831e20c149bd520c1ecbe5506e592d7aecd5b47148febac6fd1dcb2ea13e"
BRANCH = "22caed21818dabe485eef6dd1f0e448f5f05bad8"
FIX = "e062a7796210bb4e45dba50311466cc88f5d6a91"
PRODUCT = "9190243bbc2156d780e6631e0ea3590304a80df7"
TOOLS = {
    "scope_012.py": "1266bd0a30e7a65ba8eea450e5fcbe1316c6bddc1bd3b446c490675e621fdf2b",
    "candidate_controls.py": "84a7cde18b419ff84625ae752c958f9873a1b0273e2b85f95b694b0286b3a4e1",
}
TESTS = Path("frontend/tests")
CATALOG = "fe13/upload-catalog-race.test.mjs"
COMPOSER = "commercial-ui/composer.test.mjs"
PROJECT = "workspace/project-upload.mjs"
TRANSFER = "fe13/reliability-uploads.test.mjs"
MOCK = {
    CATALOG: "0f4716ebf704add538f845aa39fce1a35b8c60cabc8112834e6a9e735bb7de40",
    COMPOSER: "9c0d1dd59dd0fabcf1cad217871fff56b001a403729ca2a56ebdcc4057f2f11c",
    PROJECT: "ca1ee8d2db458b7e383f63129457d1426d32ce30b203a122480f2d3f89ca1d4b",
    TRANSFER: "33d23318cc5426d9ff364d6da536b9c768a0db1ea5d2dc0889f943b6623bec6e",
    "fe13/upload-observer.mjs": "7b93802fd9ea9be3126400d9297825c847040952395da4da5b72153040594fb6",
    "fixture-browser.mjs": "f524321a65b33f9ff3fe986e282dd23bead12f7556b4fef6eacad2e9250de518",
    "fixture-deployment.mjs": "8f059c61ca7f1fd34798ca479a9f0c99f62820d996e15f9fa3cf24bf71da3e4e",
    "workspace/fixture.mjs": "6475abfe6d215100a034dda7e0474aa4082ab8fbb94b6ea4df5654e5c97ce8b7",
    "workspace/login.mjs": "853c859fd95f6d661eb256cc8ce8765dff304338708730dd52a8acfdda4d3a9d",
}
SUITES = {
    "catalog": (CATALOG, ""),
    "composer": (
        COMPOSER,
        "^(?:overflow offers only|project multi-select stops|configured limits reach|file paste via button keeps)",
    ),
    "project": (PROJECT, "^W16-(?:160,162,179|186,189,202|154/162/180)"),
    "transfer": (TRANSFER, ""),
}
LANES = ("directory", "mock")


def original(path):
    data = git(ROOT, "show", f"{BRANCH}:rust-{TESTS}/{path}")
    require(sha256(data).hexdigest() == MOCK[path], "Wrong mock fixture")
    return data


def fingerprints():
    meta = lab.fingerprints()
    require(
        digest(HERE / "batches/015.json") == PINS
        and all((HERE / f).resolve() == HERE / f and digest(HERE / f) == h for f, h in TOOLS.items()),
        "Review launcher and pins",
    )
    for name, value in lab.FIXTURES.items():
        require(
            sha256(git(ROOT, "show", f"{BRANCH}:{lab.SCRIPTS}/{name}")).hexdigest() == value,
            "Changed paired fixture",
        )
    for name in MOCK:
        original(name)
    require(
        all(
            git(ROOT, "rev-parse", f"{commit}:rust-frontend/src").decode().strip() == PRODUCT
            for commit in (FIX, BRANCH)
        )
        and git(ROOT, "show", f"{FIX}:rust-{TESTS}/{CATALOG}") == original(CATALOG),
        "Different FE13 fix",
    )
    meta["tools"].update(TOOLS | {Path(__file__).name: digest(Path(__file__))})
    return dict(**meta, tests=MOCK, fix=FIX, product=PRODUCT)


def public():
    pins, pub = reviewed("015")
    require(
        RECORDS["015"] == MATRIX and pins[FE] == BRANCH and digest(HERE / "batches/015.json") == PINS,
        "Changed 015 pins",
    )
    return pins, pub


def binding(matrix):
    pins, pub = public()
    frozen = read(PUBLIC / "freeze.json")
    src = context(matrix, pins)
    require(
        src[0]["branches"] == pub["branches"]
        and src[1] == pub["sources"]
        and src[2] == frozen == {k: pub[k] for k in ("batch", "versions", "snapshot")},
        "Wrong assembly",
    )
    targets, groups = {}, {}
    for group in "BD":
        target, proof = checked_group(matrix, src, group)
        require(proof == pub["groups"][group], "Wrong run")
        served = tls_files(target / "frontend/dist")
        require(
            served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"],
            "Incomplete Web",
        )
        targets[group] = target
        groups[group] = dict(
            run=proof["run"],
            web=proof["frontendSha256"],
            served=served,
            service=pins["main"] if group == "B" else proof["binarySha256"],
        )
    require(all(groups["B"][k] == groups["D"][k] for k in ("web", "served")), "Different pages")
    return targets, dict(
        number="015", matrix=RECORDS["015"], pins=pins, freeze=frozen, groups=groups, **fingerprints()
    )


def profiles(lane):
    require(lane in LANES, "Unknown focus selection")
    if lane == "directory":
        return [
            f"{g}-chromium-desktop-{case}" for g in "BD" for case in (*lab.extra.DIRECT, *lab.extra.CASES)
        ]
    return [f"B-{engine}-{suite}" for suite in SUITES for engine in lab.ENGINES]


def arguments(lane, label):
    require(label in profiles(lane), "Unknown profile")
    if lane == "directory":
        return bound(lab.arguments, profiles=profiles)(lane, label)
    _, engine, suite = label.split("-")
    path, pattern = SUITES[suite]
    command = ["node", "--test", "--test-reporter=tap", "--test-concurrency=1"]
    if pattern:
        command.append("--test-name-pattern=" + pattern)
    return engine, [*command, str(TESTS / path)]


def verify(src, meta, group):
    lab.verify(src, meta, group)
    folder = src / TESTS
    require(
        all((folder / f).resolve() == folder / f and digest(folder / f) == v for f, v in MOCK.items()),
        "Changed original",
    )


def cli(lanes, namespace):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("lane", choices=lanes)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--retry", nargs="+")
    launch = bound(
        lab.run, **{k: namespace[k] for k in ("binding", "profiles", "arguments", "verify", "fingerprints")}
    )
    return launch(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(cli(LANES, globals()))
