"""Windows-only child of Native.initialize, in a fresh hidden console."""

import os
from pathlib import Path
import subprocess
import sys


def setup():
    import win32console
    import win32gui

    root = Path.cwd()
    source = root / "source"
    if (
        not root.name.startswith("rc-transfer-")
        or Path(os.environ["TMPDIR"]) != root / "TMPDIR"
        or os.environ.get("CODEX_RC_INITIAL_PASSWORD_POLICY") != "random"
        or os.path.lexists(source)
        or set(win32console.GetConsoleProcessList()) != {os.getpid()}
        or win32gui.IsWindowVisible(win32console.GetConsoleWindow())
    ):
        return 1
    # Never attach to a terminal or read its contents. Queue only the single
    # fixture name in this child process's own new console input buffer.
    keyboard = win32console.GetStdHandle(win32console.STD_INPUT_HANDLE)
    records = []
    for char in "transfer-admin\r":
        event = win32console.PyINPUT_RECORDType(win32console.KEY_EVENT)
        event.Char = char
        event.KeyDown = True
        event.RepeatCount = 1
        event.VirtualKeyCode = {"\r": 0x0D, "-": 0xBD}.get(char, ord(char.upper()))
        records.append(event)
    keyboard.WriteConsoleInput(records)
    with open("CONIN$", "rb") as inputs, open("CONOUT$", "wb") as outputs:
        return subprocess.run(
            [sys.argv[1], "init-admin", "--data-dir", source],
            stdin=inputs,
            stdout=outputs,
            stderr=subprocess.DEVNULL,
            timeout=40,
        ).returncode


if __name__ == "__main__":
    raise SystemExit(setup())
