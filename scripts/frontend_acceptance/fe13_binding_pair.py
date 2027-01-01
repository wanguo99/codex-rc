"""Check same-epoch terminal binding changes against a disposable Python host."""

import argparse
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from terminal_binding_pair import Binding
from terminal_probe import exercise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("account", "config"), required=True)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    args.simulation = True
    with TemporaryDirectory(prefix="binding-") as home, patch.dict(os.environ, FE9_BINDING=args.case):
        asyncio.run(exercise(Path(home), Binding, "fe13_binding_pair.mjs", args, None))


if __name__ == "__main__":
    main()
