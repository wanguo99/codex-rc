"""INT-100. Observe the three H064 replies recorded in the 023 service checks."""

from argparse import ArgumentParser
import os
from pathlib import Path

from batch import require
from candidate_controls import bound
import quota_retry_023 as base
from scripts.build.common import digest

FIXTURE = Path(__file__).with_suffix(".mjs")
PATH = "rust-frontend/tests/fe13/quota_disabled_023.mjs"
COMMAND = [*base.COMMAND[:-1], PATH]
HELPER = "11935b44aa2ea01fda38000b459c0306762c237620c490f3337aff24504b117e"


def source(matrix, folder):
    require(digest(Path(base.__file__)) == HELPER, "Check changed source stage")
    pins, target, identity = bound(base.source, FIXTURE=FIXTURE, COMMAND=COMMAND, __file__=__file__)(
        matrix, folder
    )
    return pins, target, dict(identity, helper=HELPER)


verify = bound(base.verify, FIXTURE=FIXTURE, PATH=PATH)
run = bound(base.run, source=source, verify=verify, FIXTURE=FIXTURE, PATH=PATH, COMMAND=COMMAND)


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.folder.absolute()))
