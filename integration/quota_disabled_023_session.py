"""INT-100 two H064 responses, duplicate expiration events and a replacement identity."""

from argparse import ArgumentParser
import os
from pathlib import Path

from candidate_controls import bound
import quota_disabled_023 as first

FIXTURE = Path(__file__).with_suffix(".mjs")
PATH = "rust-frontend/tests/fe13/quota_disabled_023_session.mjs"
COMMAND = [*first.COMMAND[:-1], PATH]
source = bound(first.source, FIXTURE=FIXTURE, COMMAND=COMMAND, __file__=__file__)
verify = bound(first.verify, FIXTURE=FIXTURE, PATH=PATH)
run = bound(first.run, source=source, verify=verify, FIXTURE=FIXTURE, PATH=PATH, COMMAND=COMMAND)

if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.folder.absolute()))
