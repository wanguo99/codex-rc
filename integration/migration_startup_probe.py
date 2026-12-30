"""F24-050. Isolated ordinary boot of one synthetic Python copy, with no operator input."""

import json
import os
from pathlib import Path
import pty
import select
import shutil
import socket
import subprocess
import sys

PROGRAM = Path("/rc/service")
CASES = ("pipe24", "tty24", "pipe25", "tty25")
ERRORS = {
    False: (b"Error: First setup requires an interactive terminal", "requires-terminal"),
    True: (b"Error: Refusing to open an unmarked data directory", "unmarked-directory"),
}


def launch(path, tty):
    """Check both stdio configurations without inheriting the user's terminal or logging any output."""
    master, slave = pty.openpty() if tty else (None, None)
    try:
        proc = subprocess.run(
            [PROGRAM, "--data-dir", path],
            stdin=slave if tty else subprocess.DEVNULL,
            stdout=slave if tty else subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ, CODEX_RC_UPDATE_CHECKS="0"),
            timeout=8,
            umask=0o077,
        )
        # Keep the slave open so EOF cannot be mistaken for buffered terminal output.
        silent = not select.select([master], [], [], 0)[0] if tty else proc.stdout == b""
    finally:
        if tty:
            os.close(slave)
            os.close(master)
    error, category = ERRORS[tty]
    if not silent or proc.returncode != 1 or proc.stderr.strip() != error:
        raise ValueError("Unexpected ordinary boot outcome")
    return dict(refusalExit=proc.returncode, reason=category, stdoutBytes=0)


def probe(name):
    if not (
        __debug__
        and os.geteuid()
        and name in CASES
        and Path.cwd() == Path("/lab")
        and Path(__file__).resolve() == Path("/lab/migration_startup_probe.py")
        and os.environ["HOME"] == os.environ["TMPDIR"] == "/r"
        and os.environ["CODEX_RC_UPDATE_CHECKS"] == "0"
        and {n for _, n in socket.if_nameindex()} == {"lo"}
    ):
        raise ValueError("Use only the isolated synthetic startup runner")
    sys.path[:0] = ["/lab/backend", "/lab/tests", "/lab/scripts"]
    from codex_rc.server.backup import inspect_database
    from fixture_tls import certificate
    from test_rust_key_status import isolated
    from test_rust_python_import import DB, MARKER, PERSONAL, populate, untouched

    version = int(name[-2:])
    tty = name.startswith("tty")
    with isolated() as root:
        original = root / "frozen"
        populate(original, version, personal=True, vault=True)
        certificate(original)
        assert {p.name for p in original.iterdir()} == {
            DB,
            PERSONAL,
            "session-key",
            "vault-key",
            "tls.crt",
            "tls.key",
        }
        with untouched(original):
            source = shutil.copytree(original, root / "working")
            with untouched(source):
                assert inspect_database(source / DB) == (version, True)
                assert not (source / MARKER).exists()
                result = launch(source, tty)
                assert not (source / MARKER).exists()
                assert inspect_database(source / DB) == (version, True)
    print(
        json.dumps(
            dict(
                result,
                case=name,
                sourceSchema=version,
                tty=tty,
                frozenUnchanged=True,
                copyUnchanged=True,
                markerCreated=False,
            ),
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    os.umask(0o077)
    probe(sys.argv[1])
