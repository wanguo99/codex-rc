"""Pair both real services with an isolated browser-only missing settings module."""

from single_target import run_single
from transcript_pair import ReaderTarget


class SettingsTarget(ReaderTarget):
    preview = False


if __name__ == "__main__":
    run_single(SettingsTarget, "settings_chunk_pair.mjs", __doc__)
