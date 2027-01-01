"""Run only the exact Firefox body case with the frozen B dist and its matching Python reference."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from uuid import uuid4

from batch import FE, ROOT, git, require
from candidate_controls import bound
from evidence import checked_group, context
import order_023
import paired
import receipt_023
from scripts.build.artifacts import manifest
from scripts.build.common import digest

VIEWS = {"desktop": [], "touch": ["--narrow"]}
PREFIX = "scripts/frontend_acceptance/fe13_quota_navigation_pair."
FIXTURES = {
    PREFIX + "py": "6deb46f9d5e70bf49d37739f9c744700530dcc64cc22767d4314fc0b82784568",
    PREFIX + "mjs": "683a53fc3f65fbcbf703cc3537ccb390e925623532070f30fe0709b1d679084b",
}


def sources(matrix):
    pins = receipt_023.fixed("023")
    frozen = context(matrix, pins)
    target, info = checked_group(matrix, frozen, "B")
    public = receipt_023.reader.load(receipt_023.DOC / "matrix.json")
    require(
        public["batch"] == frozen[0]["batch"] == receipt_023.ID
        and public["partial"] is True
        and public["groups"]["B"] == info
        and frozen[0]["sources"]["backend"]["commit"] == pins["main"],
        "Wrong B inputs",
    )
    for name, expected in FIXTURES.items():
        require(
            sha256(git(ROOT, "show", pins[FE] + ":" + name)).hexdigest() == expected, "Review new fixture"
        )
    return pins, frozen, target, info


def verify(src, info):
    for name, expected in FIXTURES.items():
        require(digest(src / name) == expected, "Changed body fixture")
    require(manifest(src / "frontend/dist")["sha256"] == info["frontendSha256"], "Wrong dist")


def run(args):
    require(
        {name for _, name in socket.if_nameindex()} == {"lo"} and args.output == Path("/r"),
        "Isolated launcher only",
    )
    pins, frozen, target, info = sources(args.matrix)
    folder = args.output / args.case
    folder.mkdir(mode=0o700)
    src, env = paired.prepare(folder, target, frozen[0], "B", args.matrix, args.browsers)
    verify(src, info)
    command = [sys.executable, "-B", "-W", "error", PREFIX + "py", "--case", "body", *VIEWS[args.case]]
    identity = uuid4().hex
    out, err = folder / "body.out", folder / "body.err"
    with out.open("xb") as stdout, err.open("xb") as stderr:
        code = subprocess.run(
            command,
            env=env | {"PLAYWRIGHT_BROWSER": "firefox"},
            cwd=src,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
        ).returncode
    verify(src, info)
    require(checked_group(args.matrix, frozen, "B") == (target, info), "Changed B during execution")
    record = dict(
        batch=receipt_023.ID,
        group="B",
        case="body",
        view=args.case,
        engine="firefox",
        pins=pins,
        attempt=identity,
        run=info["run"],
        web=info["frontendSha256"],
        fixtures=FIXTURES,
        runner=digest(Path(__file__)),
        log=digest(out),
        errors=digest(err),
        exit=code,
    )
    with (folder / "run.json").open("x") as stream:
        print(json.dumps(record, sort_keys=True), file=stream)
    return code


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--case", choices=VIEWS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.browsers = args.browsers.resolve(strict=True)
    if args.case:
        raise SystemExit(run(args))
    launch = bound(order_023.launch, __file__=__file__, JOBS=VIEWS)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers))
