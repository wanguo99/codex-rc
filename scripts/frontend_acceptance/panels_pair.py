"""Pair navigation, tutorial and policy changes against private, jobless HTTPS instances.

Run like runtime_pair.py. Synthetic update metadata lives only in this temporary
directory. The fixture has no updater or notice worker. Reject any enqueue or wake.
"""

import argparse
import asyncio
from contextlib import nullcontext
from pathlib import Path
import tempfile
from unittest.mock import patch

from codex_rc.server import update_state, updates
from runtime_pair import python_pair, rust_pair


def cache(directory, channel):
    state = dict(channel=channel, currentCommit="0123456789abcdef" * 2 + "01234567")
    if channel == "stable":
        state["checkedAt"] = 1700000000
    update_state.write(directory, "cache.json", state)


def prepare(home, admin):
    directory = home / "updates"
    directory.mkdir(mode=0o700)
    update_state.write(
        directory, "policy.json", dict(channel="stable", admins=[admin["id"]], policyVersion=2)
    )
    cache(directory, "stable")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    script = "panels_pair.mjs"
    with tempfile.TemporaryDirectory(prefix="fe-panels-") as directory:
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True), script))
            return
        path = home / "updates"
        attempts = []
        save = update_state.save_preferences

        def compete(root, managed, actor, settings, operation):
            if root != path or not managed:
                raise AssertionError("Only the synthetic policy may be changed")
            attempts.append(settings["strategy"])
            # Real nonblocking file lock contention on each repeat submission.
            with update_state.locked(root) if len(attempts) in (2, 5) else nullcontext():
                save(root, managed, actor, settings, operation)
            cache(root, settings["channel"])

        with (
            patch.object(update_state, "save_preferences", compete),
            patch.object(update_state, "enqueue", side_effect=AssertionError()) as enqueue,
            patch.object(updates, "wake_updater", side_effect=AssertionError()) as wake,
        ):
            asyncio.run(python_pair(home, script, prepare))
            enqueue.assert_not_called()
            wake.assert_not_called()
        if attempts != ["auto", "auto", "notify"] * 2 or (path / "job.json").exists():
            raise AssertionError("Expected only the six isolated configure attempts")
        settings = update_state.read(path, "managed-settings.json")
        if settings["channel"] != "stable" or settings["strategy"] != "notify":
            raise AssertionError("Expected the last notification-only preference")


if __name__ == "__main__":
    main()
