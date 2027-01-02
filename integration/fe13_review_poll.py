"""INT-104. A same-revision H006 read after a rejected H007 on the 023 B bundle."""

from argparse import ArgumentParser
import os
from pathlib import Path

from candidate_controls import bound
import fe13_review as original

ENGINES = ("chromium",)
SUITES = {"poll": ["INT-104 " + name for name in ("cached", "empty", "wall")]}
EXTRA = Path(__file__).with_suffix(".mjs")
inputs = bound(original.inputs, EXTRA=EXTRA, __file__=__file__)
command = bound(original.command, SUITES=SUITES, EXTRA=EXTRA)


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    run = bound(original.run, inputs=inputs, command=command, EXTRA=EXTRA, SUITES=SUITES, ENGINES=ENGINES)
    raise SystemExit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            (Path.home() / ".cache/ms-playwright").resolve(strict=True),
        )
    )
