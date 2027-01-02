"""Compare 013 and 014 D package identity, checked inputs and file-backed ELF sections, offline."""

import argparse
from collections import Counter
from functools import cache
from hashlib import sha256
import json
from operator import ne
from pathlib import Path
import re
import sys

from batch import BE, FE, INT, ROOT, git, require
from evidence import checked_group, context
from prepare_matrix import inputs
from scripts.build.common import digest, key, read
from scripts.build.snapshot import verify_frozen

SOURCE = "da235a10144bd40ccabfc11fbe54a12708e661c3"
BATCHES = ("013", "014")
DEFAULT = ROOT / "docs/acceptance/014/binaries.json"
RECORDS = {
    "inputs": "build/check/inputs.json",
    "manifest": "target/frontend/assets-manifest.json",
    "web": "target/frontend/build-evidence.json",
    "backend": "target/backend/build-evidence.json",
    "package": "target/backend/package-info.json",
    "inventory": "target/backend/component-inventory.json",
    "notices": "target/backend/notice-review.json",
}
PROOF = "run profile image baseImage cacheKey cacheHit binarySha256 binaryBytes frontendSha256 frontendFiles".split()


def changed(a, b):
    return sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k])


@cache
def public(n):
    def raw(path):
        return git(ROOT, "show", f"{SOURCE}:{path}")

    folder = f"docs/acceptance/{n}/"
    matrix = json.loads(raw(folder + "increment.json"))
    freeze = json.loads(raw(folder + "freeze.json"))
    versions = raw(folder + "versions.json")
    pins = json.loads(raw(f"integration/batches/{n}.json"))
    require(
        {k: v["commit"] for k, v in matrix["branches"].items()} == pins
        and set(matrix["groups"]) == {"B", "D"},
        "Wrong increment",
    )
    require(
        sha256(versions).hexdigest() == matrix["versions"] and freeze == {k: matrix[k] for k in freeze},
        "Wrong freeze",
    )
    return matrix, json.loads(versions), pins


def difference(a, b):
    require(len(a) == len(b), "Different lengths")
    return sum(map(ne, a, b))


def identity_bytes(a, b, left, right):
    # Match known build inputs only, following the inventory's Web identity
    # check. Compare every byte in the section. No binary is rewritten.
    def positions(data, rev):
        require(re.fullmatch("[0-9a-f]{40}", rev), "Invalid Web version")
        return [m.start() for m in re.finditer(rev.encode(), data)]

    pos = positions(a, left)
    require(
        pos
        and left != right
        and pos == positions(b, right)
        and not positions(a, right)
        and not positions(b, left),
        "Different embedded Web version positions",
    )
    delta = difference(left, right)
    require(len(pos) * delta == difference(a, b), "Unaccounted read-only data changes")
    return dict(copies=len(pos), bytesEach=delta)


def sections(raw):
    # Use the pinned build framework's ELF reader. Only section metadata and
    # aggregate byte counts are needed. Do not load or execute the service.
    sys.path.insert(0, str(ROOT / "scripts/build"))
    try:
        from rust_candidate_inventory import sections as parse

        return parse(raw)
    finally:
        sys.path.pop(0)


def compare_elf(a, b, web):
    left, right = sections(a), sections(b)
    require(
        left.keys() == right.keys() and all(left[k][0] == right[k][0] for k in left), "Different ELF layout"
    )
    delta = {k: difference(v[1], right[k][1]) for k, v in left.items() if v[1] != right[k][1]}
    total = difference(a, b)
    require(total == sum(delta.values()), "Differences outside recorded sections")
    identity = identity_bytes(left[".rodata"][1], right[".rodata"][1], *web)
    return dict(sections=len(left), changedBytes=total, bySection=delta, webCommit=identity)


def capture(root, n, role):
    matrix, versions, pins = public(n)
    selected = context(root, pins)
    version, sources, freeze = selected
    require(sources == matrix["sources"], "Wrong source provenance")
    if role == "matrix":
        require(version == versions and freeze["snapshot"] == matrix["snapshot"], "Not the published matrix")
    else:
        require(changed(versions, version) == ["batch", "preparedAt"], "Engineering versions drift")
    target, proof = checked_group(root, selected, "D")
    if role == "matrix":
        require(proof == matrix["groups"]["D"], "Different matrix run")
    build = target.parent
    verify_frozen(build / "build/check/src", pins[INT], freeze["snapshot"])
    records = {k: read(build / file) for k, file in RECORDS.items()}
    hashes = {k: digest(build / file) for k, file in RECORDS.items()}
    be = records["backend"]
    require(
        be["packageInfoSha256"] == hashes["package"]
        and be["sourceCommit"] == pins[BE]
        and be["webCommit"] == pins[FE],
        "Unbound package",
    )
    files = inputs(root)
    require(key(files) == freeze["snapshot"], "Snapshot changed")
    record = dict(
        batch=version["batch"],
        snapshot=freeze["snapshot"],
        versions=freeze["versions"],
        files=len(files),
        digests=hashes,
        **{k: proof[k] for k in PROOF},
    )
    binary = (target / "backend/codex-rc").read_bytes()
    require(sha256(binary).hexdigest() == record["binarySha256"], "Binary changed")
    return record, files, records, binary


def generate(roots):
    require(len(set(roots)) == 4, "Use four independent build directories")
    out = {}
    primary = []
    for n, base, extra in zip(BATCHES, roots[::2], roots[1::2], strict=True):
        run, files, records, binary = capture(base, n, "matrix")
        second, other, _, control = capture(extra, n, "engineering")
        require(changed(files, other) == ["versions.json"] and binary == control, "Independent builds differ")
        out[n] = dict(matrix=run, engineering=second)
        primary.append((files, records, binary))
    (lf, l, a), (rf, r, b) = primary
    changes = changed(lf, rf)
    keys = {k: changed(l[k], r[k]) for k in RECORDS}
    labels = [r["package"]["webCommit"] for _, r, _ in primary]
    return dict(
        source=SOURCE,
        runs=out,
        snapshotChanges=dict(
            counts=Counter(k.split("/")[0] for k in changes),
            frontend=[p for p in changes if p.startswith("rust-frontend/")],
        ),
        differentFields=keys,
        packageCommon={k: v for k, v in l["package"].items() if k != "webCommit"},
        elf=compare_elf(a, b, labels),
    )


def check(report):
    require(report["source"] == SOURCE and set(report["runs"]) == set(BATCHES), "Wrong scope")
    runs = []
    for n in BATCHES:
        matrix, _, _ = public(n)
        pair = report["runs"][n]
        first, other = pair["matrix"], pair["engineering"]
        runs.extend((first, other))
        require(
            all(first[k] == matrix[k] for k in ("batch", "snapshot", "versions"))
            and all(first[k] == matrix["groups"]["D"][k] for k in PROOF),
            "Published run mismatch",
        )
        require(
            changed(first, other) == sorted(["run", "batch", "snapshot", "versions", "cacheHit", "digests"])
            and changed(first["digests"], other["digests"]) == ["backend", "inputs", "web"],
            "Different package metadata within batch",
        )
    for key_name in ("run", "batch", "snapshot", "versions"):
        require(len({v[key_name] for v in runs}) == 4, "Reused source or run")
    require(len({v["digests"]["manifest"] for v in runs}) == 1, "Different manifest")
    require(
        changed(public("013")[0]["sources"], public("014")[0]["sources"]) == ["rust-frontend"],
        "Backend or baseline inputs changed",
    )
    require(
        report["snapshotChanges"]["counts"]
        == {"docs": 48, "integration": 21, "rust-frontend": 3, "versions.json": 1},
        "Unexpected snapshot changes",
    )
    left, right = runs[0], runs[2]
    require(
        left["binarySha256"] != right["binarySha256"] and left["binaryBytes"] == right["binaryBytes"],
        "Unexpected binary identity",
    )
    require(
        not report["differentFields"]["manifest"]
        and report["differentFields"]["package"] == ["webCommit"]
        and all(
            report["differentFields"][name] == ["packageSha256", "webCommit"]
            for name in ("inventory", "notices")
        ),
        "Unexpected manifest change",
    )
    pkg = report["packageCommon"]
    versions = [public(n)[2][FE] for n in BATCHES]
    for n in BATCHES:
        matrix, _, pins = public(n)
        group = matrix["groups"]["D"]
        package = (
            json.dumps(dict(pkg, webCommit=pins[FE]), sort_keys=True, separators=(",", ":")) + "\n"
        ).encode()
        require(
            pkg["commit"] == pkg["rustCommit"] == pins[BE]
            and report["runs"][n]["matrix"]["digests"]["package"] == sha256(package).hexdigest()
            and pkg["frontendSha256"] == group["frontendSha256"]
            and pkg["frontendFiles"] == group["frontendFiles"],
            "Unexpected service source",
        )
    elf = report["elf"]
    require(
        elf["sections"] == 29
        and elf["changedBytes"] == sum(elf["bySection"].values()) == 839
        and elf["bySection"] == {".note.gnu.build-id": 20, ".rodata": 114, ".text": 705}
        and elf["webCommit"] == {"copies": 3, "bytesEach": difference(*versions)},
        "Different ELF observation",
    )


def check_engineering(receipt, n, report):
    actual = report["runs"][n]
    engine = actual["engineering"]
    require(
        receipt["group"] == "D"
        and receipt["matrix"] == actual["matrix"]["batch"]
        and receipt["sameBinary"]
        and all(receipt[k] == engine[k] for k in ("batch", "snapshot", *PROOF)),
        "Not the original engineering build",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--roots", nargs=4, type=Path, metavar=("M013", "E013", "M014", "E014"))
    p.add_argument("--engineering", nargs=2, type=Path, metavar=("E013", "E014"))
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--write", type=Path)
    choice.add_argument("--check", type=Path, default=DEFAULT)
    args = p.parse_args()
    require(not args.write or args.roots, "Originals required to create a report")
    report = generate([v.absolute() for v in args.roots]) if args.roots else read(args.check)
    check(report)
    if args.engineering:
        for n, file in zip(BATCHES, args.engineering, strict=True):
            check_engineering(read(file), n, report)
    raw = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    if args.write:
        with args.write.open("xb") as out:
            out.write(raw)
    else:
        require(args.check.read_bytes() == raw, "Report mismatch")
    print("original builds" if args.roots else "published metadata", sha256(raw).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
