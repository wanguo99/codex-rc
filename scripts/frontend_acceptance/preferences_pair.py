"""Exercise H015, H016 and E08 on disposable HTTPS instances and two isolated browsers.

Run like runtime_pair.py. Only the empty Python fixture exposes the terminal preference.
No target is registered, and no terminal request or other side effect is permitted.
"""

import argparse
import asyncio
from dataclasses import replace
from pathlib import Path
import tempfile
from unittest.mock import patch

from codex_rc.server.web import create_app
from runtime_pair import python_pair, rust_pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    script = "preferences_pair.mjs"
    with tempfile.TemporaryDirectory(prefix="fe-preferences-") as directory:
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True), script))
            return

        def create_fixture(config):
            return create_app(replace(config, ssh_terminal_enabled=True))

        with patch("runtime_pair.create_app", create_fixture):
            asyncio.run(python_pair(home, script))


if __name__ == "__main__":
    main()
