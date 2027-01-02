"""Inside restart_018.launch only. Serve the pinned C or D using the original Rust fixture entry."""

import atexit
import json
import os
from pathlib import Path
import runpy
import socket
import sys


def observation():
    for label, path in [("SCROLL", "/r/probe.scroll"), ("CLOSE", "/r/close.jsonl")]:
        if Path(path).is_file():
            for line in Path(path).read_text().splitlines():
                print(label, line, flush=True)


if __name__ == "__main__":
    group, case, view = sys.argv[1:]
    assert __debug__ and group in {"C", "D"} and Path.cwd() == Path("/lab")
    assert {name for _, name in socket.if_nameindex()} == {"lo"} and Path.home() == Path("/r/home")
    binary = Path("/rc") / group
    assert binary.is_file()
    atexit.register(observation)
    os.environ["RC_TRACE_PATH"] = "/r/probe"
    os.umask(0o077)
    forms = case == "forms"
    assert (case, view) in {("forms", "both"), ("history", "touch")}
    module = "ssh_forms_pair" if forms else "fe13_paging_pair"
    sys.argv = [module, "--rust-binary", str(binary)]
    if not forms:
        sys.argv.append("--narrow")
    runpy.run_module(module, run_name="__main__")
    print("NATIVE", json.dumps(dict(verified=1, targets=3) if forms else dict(verified=1)), flush=True)
