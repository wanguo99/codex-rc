"""Test current account capabilities in a disposable loopback registry with public signup enabled."""

import argparse
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from runtime_pair import python_pair, rust_pair

SCENARIOS = (
    "account",
    "links",
    "invitations",
    "administration",
    "members",
    "recovery",
    "deadline",
    "invite-delivery",
    "recovery-delivery",
    "link-entry",
)
SCRIPT = "fe11_registry_pair.mjs"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=SCENARIOS, required=True)
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    with (
        TemporaryDirectory(prefix="fe11-") as directory,
        patch.dict(os.environ, {"RC_FE11_REGISTRY": args.case}),
    ):
        home = Path(directory)
        if args.rust_binary:
            binary = args.rust_binary.resolve(strict=True)
            asyncio.run(rust_pair(home, binary, SCRIPT, public_registration=True))
        else:
            asyncio.run(python_pair(home, SCRIPT, public_registration=True))
