"""Check both settings return-focus paths with one lost synthetic Python receipt."""

import argparse
import asyncio
from pathlib import Path
import tempfile

from settings_recovery_pair import RecoveryTarget
from single_target import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="fe13-focus-") as root:
        asyncio.run(run(Path(root), None, args.narrow, RecoveryTarget, "fe13_settings_focus_pair.mjs"))


if __name__ == "__main__":
    main()
