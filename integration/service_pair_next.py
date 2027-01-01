"""Replay reviewed short Rust suites on one slot of a published C/D pair.

Supply an independently reviewed pins SHA-256. The matching public matrix is
read from docs/acceptance/<pins stem>/matrix.json. The offline import suite
includes backup rollback. A previous release or whole A/C or B/D handoff
requires separate inputs and is outside this entry.
"""

import argparse
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re

from batch import BE, FE, ROOT, ancestor, git, require
from candidate_controls import bound
from evidence import checked_group, context
from message_states import unique
from prepare_matrix import tracked
from scripts.build.common import digest
import service_018 as service
from verify_matrix import compare

INVENTORY = "2ab9702431b708f46ea636a9225fc4d8af698f6a"
REVIEWED = "6d3eff3dcb2590884cf36631bbeb3bfe8296fa1e"
# git ls-tree -rz <commit> -- scripts, including every helper, mode and blob ID.
SCRIPTS = "35dc8f1109548767ce62b7753e7d7c66961f924e4743891972f700236e8e2b83"
TOOLS = {
    "service_018.py": "28280cc09f1e17ea4f59fa957905d71c17793b92122d28d77808a643d3949d28",
    "service_results.py": "caf4a752d3042ddaab18ee6c4255e358e94d189bf4a886ba6d3ddc9812becde4",
    "service_lab.py": "cc58b392e31e0bb2478107f992c4b62dfd52a66bb38c7a91c013fb1ef4b5a8d4",
}
CORE = (
    "startup",
    "python_import",
    "prepare_upgrade",
    "upgrade_cli",
    "stage_restore",
    "restore_reconciliation",
    "upgrade_rehearsal",
    "vault_restart",
    "models",
    "revocation",
    "p0_routes",
    "import_recovery",
)
SUITES = CORE + (
    "package_info",
    "legacy_auth",
    "restore_cleanup",
    "recovery_proofs",
    "recovery_start",
    "catalog_pages",
    "order_revocation",
    "first_identity",
    "account_transition",
    "pending_revisions",
    "project_boundary",
    "quota_scope",
)
# quota_scope has the same binary and --dist interface as the two 018 additions.
REGISTER = service.REGISTER.replace(repr(service.EXTRA), repr((*service.EXTRA, "quota_scope")))


def review_tree(backend):
    ancestor(REVIEWED, backend)
    require(
        sha256(git(ROOT, "ls-tree", "-rz", backend, "--", "scripts")).hexdigest() == SCRIPTS,
        "Review changed Rust fixtures",
    )
    require(
        not git(ROOT, "diff", "--name-only", INVENTORY, backend, "--", *service.CHECKED),
        "Review changed Rust contract sources",
    )


def reviewed(path, checksum, suites):
    require(
        path.parent == ROOT / "integration/batches"
        and path.resolve(strict=True) == path
        and re.fullmatch(r"[0-9]{3}\.json", path.name),
        "Expected an independent batch pins file",
    )
    require(
        all(digest(Path(__file__).with_name(name)) == value for name, value in TOOLS.items()),
        "Changed service runner",
    )
    pins, ids = bound(service.reviewed, PINS=path, PIN_SHA=checksum, INVENTORY=INVENTORY, SUITES=SUITES)(
        suites
    )
    require(pins["main"] == INVENTORY and digest(path) == checksum, "Wrong reference inventory or pins")
    review_tree(pins[BE])
    return pins, ids


def load(path):
    require(path.resolve(strict=True) == path and path.is_file(), "Expected an unlinked file")
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def match_public(public, source, proofs):
    version, sources, freeze = source
    require(set(proofs) in (set("CD"), set("ABCD")), "Missing C/D pair")
    expected = dict(
        **freeze, branches=version["branches"], framework=version["framework"], sources=sources, groups=proofs
    )
    if len(proofs) == 4:
        compare(proofs)
    elif "kind" in public:
        expected["kind"] = "incremental"
    elif "partial" in public:
        expected["partial"] = True
    require(
        json.dumps(public, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "Different published matrix",
    )
    c, d = proofs["C"], proofs["D"]
    require(
        c["image"] == d["image"]
        and c["baseImage"] == d["baseImage"]
        and all(c[name] != d[name] for name in ("run", "binarySha256", "frontendSha256", "cacheKey")),
        "Mixed builder or reused C/D evidence",
    )


def candidate(args):
    require(args.pair in ("C", "D"), "Expected C or D")
    pins, ids = reviewed(args.pins, args.pins_sha256, args.suite)
    source = context(args.matrix, pins)
    path = ROOT / "docs/acceptance" / args.pins.stem / "matrix.json"
    public = load(path)
    groups = public.get("groups")
    require(
        isinstance(groups, dict) and set(groups) in (set("CD"), set("ABCD")), "Published C/D proofs required"
    )
    checked = {g: checked_group(args.matrix, source, g) for g in groups}
    match_public(public, source, {g: p for g, (_, p) in checked.items()})
    for group in "CD":
        target, proof = checked[group]
        service.package_info(target, pins, proof, group)
    target, proof = checked[args.pair]
    return pins, ids, proof, digest(target / "backend/build-evidence.json"), digest(path)


def verify_stage(lab, pins):
    files = dict(tracked(ROOT, pins[BE], "scripts"))
    files.update(tracked(ROOT, INVENTORY, "backend", "tests"))
    actual = {}
    for directory in ("scripts", "backend", "tests"):
        for path in (lab / directory).rglob("*"):
            require(path.resolve() == path, "Linked file in private stage")
            if path.is_file():
                content = path.read_bytes()
                oid = sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
                actual[path.relative_to(lab).as_posix()] = (oid, bool(path.stat().st_mode & 0o100))
    require(actual == files, "Changed reference or staged fixture")
    for key in service.CHECKED:
        path = lab / key
        require(
            path.resolve() == path and path.read_bytes() == git(ROOT, "show", INVENTORY + ":" + key),
            "Changed staged contract input",
        )


def replay(args, selected):
    pins, _, proof, build, _ = selected

    def review(suites):
        require(suites == args.suite, "Changed suites")
        return reviewed(args.pins, args.pins_sha256, suites)

    def stage(output, matrix, target, current, pair, fixed, env):
        require(
            current == proof
            and fixed == pins
            and pair == args.pair
            and digest(target / "backend/build-evidence.json") == build,
            "Candidate changed before dispatch",
        )
        lab = service.stage(output, matrix, target, current, pair, fixed, env)
        verify_stage(lab, fixed)
        return lab

    execute = bound(
        service.execute, stage=stage, command=bound(service.command, REGISTER=REGISTER), INVENTORY=INVENTORY
    )
    launch = bound(service.run, reviewed=review, execute=execute, INVENTORY=INVENTORY, __file__=__file__)
    code = launch(args)
    require(candidate(args) == selected, "Candidate changed during replay")
    return code


def receipt(args, selected):
    pins, ids, proof, build, public = selected
    folder = args.output
    verify_stage(folder / "lab", pins)
    plan = dict(
        batch=load(args.matrix / "versions.json")["batch"],
        pair=args.pair,
        run=proof["run"],
        pins=pins,
        inventory=INVENTORY,
        matrixSource=[pins[BE], pins["main" if args.pair == "C" else FE], build],
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        runner=service.DRIVER,
        tool=digest(Path(__file__)),
        suites=list(args.suite),
    )
    require(
        load(folder / "plan.json") == plan and not (folder / "interrupted.json").exists(),
        "Different or incomplete service attempt",
    )
    log = folder / "result.log"
    rows, facts = service.attempt(folder / "captures", log, plan["binary"], ids, args.suite, INVENTORY)
    require(list(rows) == list(args.suite), "Missing or reordered suites")
    code = int(any(row["exit"] for row in rows.values()))
    summary = service.summarize(ids, args.suite, [("initial", rows, facts)])
    report = folder / "service.json"
    expected = dict(plan, log=digest(log), exit=code, results=summary)
    require(
        json.dumps(load(report), sort_keys=True) == json.dumps(expected, sort_keys=True),
        "Changed service report",
    )
    return dict(
        pinsSha256=args.pins_sha256,
        matrixSha256=public,
        scripts=SCRIPTS,
        tools=TOOLS,
        service=digest(report),
        verification=digest(folder / "verify.log"),
        exit=code,
    )


def run(args):
    args.pins = args.pins.absolute()
    args.matrix = args.matrix.absolute()
    args.output = args.output.absolute()
    args.suite = args.suite if args.suite is not None else list(CORE)
    base = args.output.parent.stat()
    require(
        args.output.resolve() == args.output
        and args.output.is_relative_to(ROOT / ".local")
        and not args.output.is_relative_to(args.matrix)
        and base.st_uid == os.geteuid()
        and not base.st_mode & 0o077,
        "Use a private folder outside the matrix",
    )
    selected = candidate(args)
    code = None if args.read else replay(args, selected)
    result = receipt(args, selected)
    archive = args.output / "pair-source.json"
    if args.read:
        require(load(archive) == result, "Changed pair source or receipt")
    else:
        require(result["exit"] == code, "Unexpected service exit")
        with archive.open("x") as out:
            print(json.dumps(result, sort_keys=True), file=out)
    print(args.pair, selected[2]["run"], digest(archive), result["exit"])
    return result["exit"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("pins", type=Path)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--pins-sha256", required=True)
    cli.add_argument("--pair", choices=("C", "D"), required=True)
    cli.add_argument("--suite", action="append", choices=SUITES)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--read", action="store_true", help="Recompute this attempt without running a candidate")
    raise SystemExit(run(cli.parse_args()))
