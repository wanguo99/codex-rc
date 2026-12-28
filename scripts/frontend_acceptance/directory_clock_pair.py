"""Keep a failed directory until the next list read and retain the first timer."""

from epoch_locator_pair import run_reader
from version_shift_pair import Changed


class Directory(Changed):
    expected = ("offline", "online")


if __name__ == "__main__":
    run_reader(Directory, "directory_clock_pair.mjs")
