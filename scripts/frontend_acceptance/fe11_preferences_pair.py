"""Independent H114 and H016 probes. The historical combined gate remains in pair_probe.py."""

import argparse
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from runtime_pair_targets import Target
from single_target import run


class ListsOnly(Target):
    def __init__(self, root):
        super().__init__(root, "alpha")
        self.loaded.clear()
        self.running = False

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.loaded
        assert self.calls("thread/list")
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert {f.get("method") for f in self.frames} <= {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/list",
            "thread/loaded/list",
            "thread/read",
            "thread/turns/list",
            "thread/items/list",
            "thread/queue/list",
            "config/read",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--section", choices=("order", "appearance"), required=True)
    parser.add_argument("--case", choices=("save", "refuse", "legacy"), default="save")
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = options.rust_binary.resolve(strict=True) if options.rust_binary else None
    with (
        TemporaryDirectory(prefix="fe11-") as directory,
        patch.dict(os.environ, {"RC_FE11_SECTION": options.section, "RC_SETTINGS_CASE": options.case}),
    ):
        asyncio.run(run(Path(directory), binary, options.narrow, ListsOnly, "fe11_preferences_pair.mjs"))
