"""INT-060 / W20-057. Probe original A source and the corresponding shipped dist in isolation."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
from uuid import uuid4

from batch import ROOT, git, read_pins, require
from candidate_controls import bound
from decision_022 import ID, LOCK
from evidence import checked_group, context
import order_023
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import setup_web

CONFIG = ROOT / "integration/batches/022.json"
MATRIX = ROOT / "docs/acceptance/022/matrix.json"
CASES = {"source": "quota_original_022.mjs", "browser": "quota_original_022_browser.mjs"}
FILES = (
    "package-lock.json",
    "src/api.ts",
    "src/adapters/apiV2.ts",
    "src/workspace/readSlots.ts",
    "src/workspace/usageStore.ts",
    "src/workspace/SessionWorkspace.vue",
    "tests/workspace/fixture.mjs",
    "tests/workspace/login.mjs",
    "tests/workspace/read-recovery.mjs",
)


def sources(matrix):
    require(digest(CONFIG) == LOCK, "Wrong pins")
    pins = read_pins(CONFIG)
    frozen = context(matrix, pins)
    target, info = checked_group(matrix, frozen, "A")
    public = json.loads(MATRIX.read_bytes())
    require(
        public["batch"] == frozen[0]["batch"] == ID
        and public["groups"]["A"] == info
        and public["branches"]["main"]["commit"] == pins["main"],
        "Wrong 022 A inputs",
    )
    return pins, frozen, target, info


def verify(root, commit, web):
    hashes = {name: digest(root / name) for name in FILES}
    for name, value in hashes.items():
        require(
            sha256(git(ROOT, "show", commit + ":frontend/" + name)).hexdigest() == value,
            "Changed original fixture or product",
        )
    require(manifest(root / "dist")["sha256"] == web, "Changed A dist")
    return hashes


def run(args):
    require(
        {name for _, name in socket.if_nameindex()} == {"lo"} and args.output == Path("/r"),
        "Use isolated launcher",
    )
    pins, frozen, target, info = sources(args.matrix)
    folder = args.output / args.case
    src, _ = setup_web(folder, args.matrix, pins, target, "A")
    root = src / "frontend"
    fixture = Path(__file__).with_name(CASES[args.case])
    hashes = verify(root, pins["main"], info["frontendSha256"])
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(args.browsers), PLAYWRIGHT_BROWSER="chromium")
    out, err = folder / "events.jsonl", folder / "private.log"
    with out.open("xb") as stdout, err.open("xb") as stderr:
        response = subprocess.run(
            ["node", "--no-warnings", fixture],
            env=env,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
        )
    verify(root, pins["main"], info["frontendSha256"])
    require(checked_group(args.matrix, frozen, "A") == (target, info), "A changed during run")
    record = dict(
        batch=ID,
        group="A",
        main=pins["main"],
        source=hashes,
        web=info["frontendSha256"],
        run=info["run"],
        case=args.case,
        attempt=uuid4().hex,
        fixture=digest(fixture),
        runner=digest(Path(__file__)),
        node=subprocess.check_output(["node", "--version"], text=True).strip(),
        output=digest(out),
        errors=digest(err),
        exit=response.returncode,
    )
    with (folder / "run.json").open("x") as stream:
        print(json.dumps(record, sort_keys=True), file=stream)
    return response.returncode


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=CASES, help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.browsers = args.browsers.resolve(strict=True)
    if args.case:
        raise SystemExit(run(args))
    launch = bound(order_023.launch, __file__=__file__, JOBS=CASES, source=sources)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers))
