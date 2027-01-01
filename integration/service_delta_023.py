"""Run four updated Rust service fixtures against the original 023 D program and Python source."""

import argparse
from hashlib import sha1, sha256
import json
from pathlib import Path
from uuid import uuid4

from batch import BE, ROOT, git, require
from candidate_controls import bound
import order_023_seen as original
from prepare_matrix import tracked
from scripts.build.common import digest

TESTS = "2da325d38ffebfdb13003df4c1f85576db4ff28a"
SUITES = ("models", "order", "order_revocation", "p0_routes")
UPDATED = {
    "test_rust_models.py": "ea68f06b5ae5b815ee9a45f657aa388616203f0085bdbd41a8d1d570866c90ab",
    "test_rust_order.py": "8a1af5be42142558858cf57f01281c78f984b4d52181827a69c81b580cb3b794",
    "test_rust_order_revocation.py": "9e5c2d22af5a7a1635ac0806dd5ef0ac6d2ea5f54e72b8b500323b07350bae50",
    "test_rust_p0_routes.py": "c1ac0cc4a697ac486d13884a956ba9eb4a1dc3b4af9564fc6ee6facf58c94767",
}
UNUSED = {"rust_order_seen.mjs", "rust_update_polling.mjs", "test_rust_import_recovery.py"}
TOOLS = {
    "order_023_seen.py": "115769390d4dd5a5a4ee31195a8bfa9f2cc9dc888f674882887657fa8f1c84df",
    "service_018.py": "28280cc09f1e17ea4f59fa957905d71c17793b92122d28d77808a643d3949d28",
    "service_results.py": "caf4a752d3042ddaab18ee6c4255e358e94d189bf4a886ba6d3ddc9812becde4",
}


def fixtures(pins):
    parent = git(ROOT, "show", "-s", "--format=%P", TESTS).decode().strip()
    require(parent == pins[BE], "Not the 023 D parent")
    changes = git(ROOT, "diff", "--name-only", parent, TESTS).decode().splitlines()
    require(changes == sorted("scripts/" + k for k in UPDATED.keys() | UNUSED), "Review non-fixture change")
    bodies = {name: git(ROOT, "show", TESTS + ":scripts/" + name) for name in UPDATED}
    require({k: sha256(v).hexdigest() for k, v in bodies.items()} == UPDATED, "Changed test source")
    return bodies


def reviewed(suites):
    require(tuple(suites) == SUITES, "Expected the four changed service fixtures")
    require(all(digest(Path(__file__).with_name(k)) == v for k, v in TOOLS.items()), "Changed runner")
    pins, ids = bound(
        original.service.reviewed,
        PINS=original.CONFIG,
        PIN_SHA=original.LOCK,
        INVENTORY=original.INVENTORY,
        SUITES=SUITES,
    )(suites)
    require(pins["main"] == original.INVENTORY, "Changed Python reference")
    fixtures(pins)
    return pins, ids


def verify_lab(lab, pins):
    """Compare every staged script and the complete Python package to the selected Git trees."""
    files = dict(tracked(ROOT, pins[BE], "scripts"))
    files.update(tracked(ROOT, TESTS, *("scripts/" + name for name in UPDATED)))
    files.update(tracked(ROOT, pins["main"], "backend", "tests"))
    actual = {}
    for directory in ("scripts", "backend", "tests"):
        for path in (lab / directory).rglob("*"):
            require(path.resolve() == path, "Linked file in private stage")
            if path.is_file():
                content = path.read_bytes()
                oid = sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
                actual[path.relative_to(lab).as_posix()] = (oid, bool(path.stat().st_mode & 0o100))
    require(actual == files, "Changed Python reference or test tree")


def metadata(pins, attempt):
    prior = {k: sha256(git(ROOT, "show", pins[BE] + ":scripts/" + k)).hexdigest() for k in UPDATED}
    return dict(attempt=attempt, tests=TESTS, previous=prior, staged=UPDATED, tools=TOOLS)


def stage(output, matrix, target, proof, pair, pins, env):
    lab = original.service.stage(output, matrix, target, proof, pair, pins, env)
    info = metadata(pins, uuid4().hex)
    for name, body in fixtures(pins).items():
        dest = lab / "scripts" / name
        require(
            dest.resolve() == dest and dest.stat().st_nlink == 1 and digest(dest) == info["previous"][name],
            "Expected a private copy of 023",
        )
        dest.write_bytes(body)
    verify_lab(lab, pins)
    with (output / "fixtures.json").open("x") as stream:
        print(json.dumps(info, sort_keys=True, indent=2), file=stream)
    return lab


# Reuse 023's D-only guard, immutable matrix witness and single-worker rust_regression entry.
candidate = bound(original.candidate, reviewed=reviewed, SUITES=SUITES)
run = bound(
    original.run, candidate=candidate, reviewed=reviewed, stage=stage, SUITES=SUITES, __file__=__file__
)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    # No browser is needed. The upstream runner expects an existing read-only browser directory.
    args.browsers = args.output.absolute().parent / "empty"
    require(args.browsers.is_dir() and not any(args.browsers.iterdir()), "Provide an empty private directory")
    raise SystemExit(run(args))
