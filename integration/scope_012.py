"""012 only. Two original FE13 Python pairs and the existing B/D file destination controls."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, require
from evidence import checked_group, context
from frontend_increment import RECORDS, reviewed
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read
import upload_destination as base
import upload_destination_extra as extra
from web_lab import run_browser

HERE = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs/acceptance/012"
SCRIPTS = Path("scripts/frontend_acceptance")
BRANCH = "661cc2c35f9254f238f192d783f79c7619d3e144"
PINS = "f7941a9836b373557b0590869e2e4fd3048a98c8a7c75e013dd387a4eaee10e9"
TOOLS = {
    "upload_destination_extra.py": "b324a05b7983f6232c8412ffd1aaaa88ce7cc75bb3a7449db90004078535c4d2",
    "web_lab.py": "91d6c06280442dbf0e9a5dee1adaa2f03663eb402dacc13f26547cb2214646f9",
    "paired.py": "967eb7b86073328301f3bdb4101f3b7864374176bb88db7a77ac92252b094b21",
    "completion_groups.py": "be36e8ab8147dab781e39e10034ab99049c4e082485369fb112466afac800a59",
    **extra.SOURCES,
}
# Only an escapeURL export was appended to registry_fixture.mjs since 011.
FIXTURES = {
    "registry_fixture.mjs": "b3a3df6de7a3ed8633bc6b8dd6f7600859a5ab073303bc2ec98c4529ab5e166c",
    "runtime_pair.py": "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e",
    "runtime_pair_targets.py": "bf5bdd8874e75ddc9a7bd53fbdcf721e6615cebb873802c084697ff33a36a8dc",
    "single_target.py": "a7d729c5667c775b34cb26fbdde7370e6e38133052b3e1d1437d0883ee5f1cca",
    "status_controls_pair.mjs": "5deba1c0262e70d29d21fd779fc6c8b3fad0270fdebddae3120242e8a479ea8e",
    "goal_limits_pair.py": "0532200c665f9fe666ea2aa653674e73ee60a6213fb3f2fa6c74065a52e4b3d0",
    "fe13_upload_catalog_pair.mjs": "8bc5f80c24d189a9c906ba98d8776f5cc0cdb5bffc2eb7b01b40fcfdca5c857e",
    "fe13_upload_catalog_pair.py": "e3a006bbead2caf817ed9e03140244fec3345e2ca40e2acc1d88ff99a1358a8d",
    "fe13_goal_scope_pair.mjs": "05bf17e89480027f6f39e278ca121994b44896496c0b0c72fe5ce38feaea015d",
    "fe13_goal_scope_pair.py": "b84cd34d7fc3524a41108f6e75b318751bc2ce679f6dc330f5bb78f637aa54d0",
}
ENGINES = ("chromium", "firefox", "webkit")
VIEWS = ("desktop", "touch")
UPLOAD = (
    "late",
    "transit",
    "native",
    "silent",
    "changed",
    "stable",
    "late-same",
    "transit-same",
    "same",
    "batch",
)
LANES = ("directory", "scope", "select", "offer")


def profiles(lane):
    """Enumerate CLI-accepted branches, including the three narrow-only list cases."""
    require(lane in LANES, "Unknown suite")
    if lane == "directory":
        return extra.labels("011")
    cases = {
        "scope": list(product(("preview", "details"), ("flag", "summary"))),
        "select": [("picker", c) for c in (*UPLOAD, "late-batch")]
        + [("confirmed", c) for c in ("changed", "stable")],
        "offer": [("overflow", c) for c in UPLOAD] + [("list", c) for c in ("late", "late-same", "silent")],
    }[lane]
    return [
        f"B-{engine}-{view}-{action}-{case}"
        for (action, case), engine, view in product(cases, ENGINES, VIEWS)
        if action != "list" or view == "touch"
    ]


def fingerprints():
    require(digest(HERE / "batches/012.json") == PINS, "Unexpected pins")
    require(
        all((HERE / f).resolve() == HERE / f and digest(HERE / f) == v for f, v in TOOLS.items()),
        "Changed driver",
    )
    for name, expected in FIXTURES.items():
        original = git(ROOT, "show", f"{BRANCH}:{SCRIPTS}/{name}")
        require(sha256(original).hexdigest() == expected, "Review FE13 fixture change")
    return dict(
        tools=TOOLS | {Path(__file__).name: digest(Path(__file__))},
        fixtures=FIXTURES,
        projected={k: sha256(v).hexdigest() for k, v in extra.projected().items()},
    )


def binding(matrix):
    pins, pub = reviewed("012")
    require(pins[FE] == BRANCH, "Wrong frontend")
    frozen = read(PUBLIC / "freeze.json")
    src = context(matrix, pins)
    require(
        src[0]["branches"] == pub["branches"]
        and src[1] == pub["sources"]
        and src[2] == frozen == {k: pub[k] for k in ("batch", "versions", "snapshot")},
        "Wrong private assembly",
    )
    targets, groups = {}, {}
    for group in "BD":
        target, proof = checked_group(matrix, src, group)
        require(proof == pub["groups"][group], "Unknown combination")
        served = tls_files(target / "frontend/dist")
        require(
            served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"],
            "Incomplete Web evidence",
        )
        targets[group] = target
        groups[group] = dict(
            run=proof["run"],
            web=proof["frontendSha256"],
            served=served,
            service=pins["main"] if group == "B" else proof["binarySha256"],
        )
    require(all(groups["B"][k] == groups["D"][k] for k in ("served", "web")), "B/D Web mismatch")
    return targets, dict(
        number="012", matrix=RECORDS["012"], pins=pins, freeze=frozen, groups=groups, **fingerprints()
    )


def arguments(lane, label):
    require(label in profiles(lane), "Unexpected label")
    group, engine, view, rest = label.split("-", 3)
    if lane == "directory":
        path = base.FIXTURES[0] if rest in extra.DIRECT else extra.PYTHON
        args = [group, rest]
    else:
        action, case = rest.split("-", 1)
        if lane == "scope":
            path = "fe13_goal_scope_pair.py"
            args = ["--case", action] + (["--summary"] if case == "summary" else [])
        else:
            path = "fe13_upload_catalog_pair.py"
            args = ["--case", case, "--action", action]
    return engine, [sys.executable, "-B", "-W", "error", str(SCRIPTS / path), *args] + (
        ["--narrow"] if view == "touch" else []
    )


def verify(src, meta, group):
    proof = meta["groups"][group]
    files = FIXTURES | {k: TOOLS[k] for k in base.FIXTURES} | meta["projected"]
    require(
        all(
            (src / SCRIPTS / k).resolve() == src / SCRIPTS / k and digest(src / SCRIPTS / k) == v
            for k, v in files.items()
        ),
        "Changed fixture",
    )
    require(manifest(src / "frontend/dist")["sha256"] == proof["web"], "Changed Web")
    binary = src / "candidate"
    require(
        (group == "B" and not binary.exists())
        or (group == "D" and binary.resolve() == binary and digest(binary) == proof["service"]),
        "Wrong backend",
    )


def run(args):
    os.umask(0o077)
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use the unprivileged venv")
    matrix, browsers, folder = (
        args.matrix.absolute(),
        Path.home() / ".cache/ms-playwright",
        args.folder.absolute(),
    )
    require(
        all(p == p.resolve() for p in (folder, matrix, browsers))
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use new private storage outside the inputs",
    )
    labels = profiles(args.lane)
    if args.retry:
        labels = [k for k in labels if k in args.retry]
        require(labels == args.retry, "Original order and unique retries required")
    targets, meta = binding(matrix)
    folder.mkdir(mode=0o700)
    with (folder / "source.json").open("x") as out:
        print(json.dumps(dict(**meta, lane=args.lane, retry=bool(args.retry)), sort_keys=True), file=out)
    failed = False
    with (folder / "outcomes.jsonl").open("x") as out:
        for group, target in targets.items():
            selected = [k for k in labels if k[0] == group]
            if not selected:
                continue
            with TemporaryDirectory(dir=folder) as tmp:
                src = base.stage(Path(tmp), target, matrix, browsers, group)
                for name, body in extra.projected().items():
                    with (src / SCRIPTS / name).open("xb") as stream:
                        stream.write(body)
                for label in selected:
                    verify(src, meta, group)
                    engine, command = arguments(args.lane, label)
                    start = datetime.now(timezone.utc).isoformat()
                    code = run_browser(src, browsers, folder, engine, label, command).returncode
                    finish = datetime.now(timezone.utc).isoformat()
                    row = dict(
                        label=label,
                        start=start,
                        finish=finish,
                        exit=code,
                        log=digest(folder / (label + ".log")),
                    )
                    print(json.dumps(row, sort_keys=True), file=out, flush=True)
                    print(label, "observer", code, flush=True)
                    failed |= code != 0
                verify(src, meta, group)
    require(all(meta[k] == v for k, v in fingerprints().items()), "Changed launcher")
    return int(failed)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("lane", choices=LANES)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--retry", nargs="+")
    raise SystemExit(run(p.parse_args()))
