"""Distinguish dropped requests, committed logouts and replacement devices on temporary HTTPS."""

import argparse
import asyncio
from pathlib import Path
import tempfile

from runtime_pair import python_pair, rust_pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    script = "logout_recovery_pair.mjs"
    with tempfile.TemporaryDirectory(prefix="fe-logout_recovery-") as directory:
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True), script))
        else:
            asyncio.run(python_pair(home, script))


if __name__ == "__main__":
    main()
