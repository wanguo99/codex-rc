"""Apply service-provided message limits and observe the public loader in a synthetic parser."""

import argparse
import asyncio
from functools import partial
from pathlib import Path
import tempfile
from unittest.mock import patch

from codex_rc.message_limits import MessageLimits
from codex_rc.server.config import ServerConfig
from runtime_pair import python_pair, rust_pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    script = "startup_limits_pair.mjs"
    with tempfile.TemporaryDirectory(prefix="fe-startup_limits-") as directory:
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True), script))
        else:
            # Use the service's normal configuration. Keep Rust's own fixed
            # limits, never rewrite deployment replies in the browser.
            limits = MessageLimits(
                message_chars=512,
                image_count=2,
                image_source_bytes=65536,
                file_count=3,
                text_file_bytes=32768,
                project_file_bytes=131072,
            )
            with patch("runtime_pair.ServerConfig", partial(ServerConfig, message_limits=limits)):
                asyncio.run(python_pair(home, script))


if __name__ == "__main__":
    main()
