"""F24-127. Validate the service's own PTY output without exposing its contents."""

import argparse
import errno
import os
from pathlib import Path
import pty
import re
import select
import signal
import subprocess
import tempfile
from time import monotonic

from rust_cli import free_port
from rust_diff import check, private_environment


def check_service_log(output):
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output)
    if re.search(
        r"(?im)\b(?:warn(?:ing)?|error|critical|fatal|panic(?:ked)?)\b(?:[:\] ]|$)|"
        r"\w+Warning:|Traceback \(most recent call last\)|HTTPS shutdown grace period elapsed",
        text,
    ):
        raise RuntimeError("Unexpected service diagnostic")
    if text.splitlines().count("Application shutdown complete.") != 1:
        raise RuntimeError("Missing or repeated shutdown confirmation")


def smoke(binary, config, first, stop):
    master, slave = pty.openpty()
    try:
        process = subprocess.Popen([binary, "-c", config], stdin=slave, stdout=slave, stderr=slave)
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(slave)
    output = bytearray()
    try:
        deadline = monotonic() + 30
        stopping = False
        while monotonic() < deadline:
            if not select.select([master], [], [], 0.2)[0]:
                continue
            try:
                piece = os.read(master, 4096)
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                break
            if not piece:
                break
            output.extend(piece)
            check(len(output) <= 65536, "excessive service output")
            if not stopping and b"is available" in output:
                process.send_signal(stop)
                stopping = True
        check(stopping, "missing startup")
        check(process.wait(timeout=5) == 0, "service did not exit cleanly")
        check(output.count(b"Initial admin password") == int(first), "one-time initialization")
        check_service_log(output.decode("utf-8", "replace"))
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(master)


def negatives():
    complete = "Application shutdown complete.\n"
    check_service_log(complete)
    prefix = "Initial admin password (shown once): fixture-private\n"
    for diagnostic in (
        "\x1b[31mERROR\x1b[0m: timeout",
        "WARNING:root: shutdown incomplete",
        "library.py:13: CryptographyDeprecationWarning: legacy",
        "Traceback (most recent call last):",
        "[PYI-123:ERROR] aborted",
        "thread 'main' panicked at example.rs",
        "fatal: shutdown",
        "HTTPS shutdown grace period elapsed",
        complete,
        "",
    ):
        try:
            check_service_log(prefix + diagnostic + ("\n" + complete if diagnostic else ""))
        except RuntimeError as error:
            check(
                "fixture-private" not in str(error) and "admin password" not in str(error),
                "console disclosed",
            )
        else:
            raise AssertionError("bad service output went undetected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    negatives()
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        config = Path(tmp) / "service.toml"
        config.write_text(f"port={free_port()}\nconfig_dir='service'\n")
        smoke(args.binary.resolve(strict=True), config, True, signal.SIGINT)
        smoke(args.binary.resolve(strict=True), config, False, signal.SIGTERM)
    print("PASS redacted diagnostics, ten rejection cases, SIGINT and SIGTERM")
