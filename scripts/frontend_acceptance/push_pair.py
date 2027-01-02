"""Pair H038/H039 with synthetic browser permission, registration and subscription state.

Run like runtime_pair.py. No push can be delivered, including test notifications.
The browser never contacts a provider and the fixture has no registered targets.
"""

import argparse
import asyncio
from pathlib import Path
import tempfile
from unittest.mock import patch

from runtime_pair import python_pair, rust_pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    script = "push_pair.mjs"
    with tempfile.TemporaryDirectory(prefix="fe-push-") as directory:
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True), script))
            return
        with patch("codex_rc.server.notifications.post", side_effect=AssertionError()) as transport:
            asyncio.run(python_pair(home, script))
            transport.assert_not_called()


if __name__ == "__main__":
    main()
