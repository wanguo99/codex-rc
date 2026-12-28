"""Read the update monitor and test configuration conflicts. No job, install or check."""

import argparse
import asyncio
from pathlib import Path
import tempfile
from unittest.mock import patch

from codex_rc.server import update_state, updates
from runtime_pair import python_pair, rust_pair
from settings_pair import prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Use Python assertions")
    with tempfile.TemporaryDirectory(prefix="fe102-state-") as root:
        home = Path(root)
        name = "update_reads_pair.mjs"
        if args.rust_binary:
            asyncio.run(rust_pair(home, args.rust_binary.resolve(strict=True), name))
            return
        # This fixture can only save a notify-only draft in this temporary directory.
        with patch.object(updates, "wake_updater", side_effect=AssertionError("Unexpected updater")) as wake:
            asyncio.run(python_pair(home, name, prepare))
        wake.assert_not_called()
        directory = home / "updates"
        result = update_state.read(directory, "managed-settings.json")
        assert result["period"] == "weekly" and result["strategy"] == "notify"
        assert not (directory / "job.json").exists()


if __name__ == "__main__":
    main()
