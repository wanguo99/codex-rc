"""Exercise the first-token-only offline parser and separate parsing from operational errors."""

import argparse
from pathlib import Path
import subprocess

from test_rust_key_status import check, isolated
from test_rust_prepare_upgrade import DB, fixture


def invoke(binary, code, *args):
    result = subprocess.run([binary, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    check(
        result.returncode == code and not result.stdout and result.stderr, ("exit", code, result.returncode)
    )
    if code == 1:
        check(
            b"private-fixture" not in result.stderr and b"Usage:" not in result.stderr, "leaked private data"
        )
    return result.stderr


def exercise(binary, root):
    current = root / "private-fixture"
    new = root / "private-fixture-after"
    fixture(current, 24)
    command = "prepare-upgrade"
    arguments = ["--data-dir", current, "--restore-dir", new]
    for args in (
        [],
        arguments[:2],
        arguments[2:],
        ["--data", current, *arguments[2:]],
        [*arguments[:2], "--restore", new],
        ["--data-dir", "relative", *arguments[2:]],
        [*arguments, "--config", new],
        [*arguments, "--restore-dir", new],
    ):
        invoke(binary, 2, command, *args)
    invoke(binary, 2, *arguments[:2], command, *arguments[2:])
    invoke(binary, 1, "--data-dir", current, "--check")
    invoke(binary, 1, command, "--data-dir", new, "--restore-dir", current)
    reason = invoke(binary, 1, command, *arguments[:2], "--restore-dir", current)
    check(b"must not exist" in reason, "business error did not explain refusal")
    (current / DB).write_bytes(b"private-fixture broken sqlite")
    reason = invoke(binary, 1, command, *arguments)
    check(b"SQLite" in reason and b"file is not a database" not in reason, "unsanitized database error")
    check(not new.exists() and not (current / "backups").exists(), "failure created output")
    print("PASS strict upgrade parser, offline refusal and private diagnostics")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    with isolated() as root:
        exercise(parser.parse_args().binary.resolve(strict=True), root)
