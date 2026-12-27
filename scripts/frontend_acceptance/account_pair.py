"""Exercise the account UI with random secrets and a fresh loopback registry only."""

import argparse
import asyncio
import tempfile
from pathlib import Path

from runtime_pair import python_pair, rust_pair


def main(script="account_pair.mjs"):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fe-accounts-") as directory:
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True), script))
        else:
            asyncio.run(python_pair(home, script, public_registration=True))


if __name__ == "__main__":
    main()
