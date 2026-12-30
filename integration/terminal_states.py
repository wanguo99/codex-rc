"""Verify isolated Python ASGI terminal status frames against the A source in 001 or 007."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins, require
from evidence import checked_group, context
from observations import inputs_for
from prepare_matrix import extract
from scripts.build.common import digest

MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
TERMINAL = "backend/codex_rc/server/terminal.py"
TERMINAL_SHA = "011731bd21119b027be609da0ee7b6bd9bb06cc905bab22ebc12a6e56958025d"
PROBE = "terminal_states_probe.py"
# Protocol table row, message or error code, ASGI peers, simulated connection attempts, releases, errors.
CASES = {
    "test_notice": (46, "idle", 1, 1, 1, 0),
    "test_capacity": (51, "capacity", 36, 33, 33, 3),
    "test_restricted": (52, "restricted", 2, 1, 1, 1),
    "test_platform": (53, "platform", 2, 1, 1, 1),
    "test_host": (56, "host", 2, 2, 1, 1),
    "test_timeout": (62, "idle", 2, 2, 2, 1),
    "test_connection": (63, "connection", 2, 2, 2, 1),
}


def expected(name):
    _, _, peers, connects, released, errors = CASES[name]
    timed = name in ("test_notice", "test_timeout")
    end = [1800] if name == "test_timeout" else []
    return dict(
        peers=peers,
        simulatedConnects=connects,
        released=released,
        errors=errors,
        warningAt=[1740] if timed else [],
        timeoutAt=end,
        ticks=[1739, 1740, 1741, 1799, *end] if timed else [],
    )


def parse(raw, code):
    """Accept only fixed observations. Never copy output, assertion messages or exception text."""
    data = json.loads(raw)
    require(
        type(data) is dict
        and data.keys() == CASES.keys()
        and raw == (json.dumps(data, sort_keys=True) + "\n").encode(),
        "Unexpected ASGI report",
    )
    cases = {}
    for name, (row, label, *_) in CASES.items():
        item = data[name]
        require(type(item) is dict and item.get("status") in ("ok", "failure", "error"), "Unknown result")
        clean = dict(status=item["status"])
        if item["status"] == "ok":
            clean["counts"] = expected(name)
        require(json.dumps(item, sort_keys=True) == json.dumps(clean, sort_keys=True), "Unexpected counts")
        cases[name] = dict(row=row, operation="T08" if row == 46 else "T07", label=label, **clean)
    counts = Counter(r["status"] for r in cases.values())
    require(code == int(counts["ok"] != len(CASES)), "ASGI exit mismatch")
    return cases, counts


def inputs(number, matrix):
    require(number in ("001", "007"), "Expected a complete A batch")
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    public, mapping = inputs_for(ROOT / "docs/acceptance" / number, pins)
    require(pins["main"] == MAIN and (mapping is None) == (number == "001"), "Review A sources")
    source = context(matrix, pins)
    require(
        source[0]["batch"] == public["batch"]
        and source[0]["branches"] == public["branches"]
        and source[1] == public["sources"]
        and source[2] == {k: public[k] for k in ("batch", "snapshot", "versions")},
        "Wrong A assembly",
    )
    _, proof = checked_group(matrix, source, "A")
    require(proof == public["groups"]["A"], "Wrong A program")
    return pins, public


def sandbox(src):
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc", src, sys.prefix):
        cmd.extend(["--ro-bind", path, path])
    cmd.extend(
        [
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            "/r",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--chdir",
            src,
            "--",
            sys.executable,
            "-sB",
            "-W",
            "error",
            PROBE,
        ]
    )
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", PYTHONPATH="backend", HOME="/r", TMPDIR="/r")
    return subprocess.run(
        cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=45
    )


def run(args):
    os.umask(0o077)
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use an unprivileged Linux lab venv",
    )
    matrix, folder = args.matrix.resolve(strict=True), args.private.absolute()
    require(
        folder == folder.resolve() and not any(folder.is_relative_to(p) for p in (ROOT, matrix, sys.prefix)),
        "Use fresh private scratch",
    )
    pins, public = inputs(args.batch, matrix)
    folder.mkdir(mode=0o700)
    tool = Path(__file__)
    probe = tool.with_name(PROBE)
    tools = {path.name: digest(path) for path in (tool, probe)}
    report = dict(
        batch=public["batch"],
        number=args.batch,
        group="A",
        pins=pins,
        run=public["groups"]["A"]["run"],
        pythonTree=public["sources"]["backend"]["tree"],
        terminalSha256=TERMINAL_SHA,
        tools=tools,
        scope="python-source-asgi",
        clock="synthetic-monotonic",
        transport="in-memory-substitute",
        realElapsedIdle=False,
        browser=False,
    )
    with TemporaryDirectory(dir=folder) as tmp:
        src = Path(tmp)
        extract(ROOT, pins["main"], src, ["backend"])
        shutil.copyfile(probe, src / PROBE)
        require(
            digest(src / TERMINAL) == TERMINAL_SHA and digest(src / PROBE) == tools[PROBE], "Source drift"
        )
        try:
            result = sandbox(src)
            code = result.returncode
            cases, counts = parse(result.stdout, code)
        except subprocess.TimeoutExpired:
            code, cases, counts = 124, {}, {"unverified": len(CASES)}
        except (ValueError, TypeError, KeyError):
            code, cases, counts = 2, {}, {"unverified": len(CASES)}
        require(tools == {path.name: digest(path) for path in (tool, probe)}, "Probe changed")
    report.update(cases=cases, counts=counts, exit=code)
    with (folder / "results.json").open("x") as out:
        print(json.dumps(report, sort_keys=True, indent=2), file=out)
    print(args.batch, "A", dict(counts), [name for name, row in cases.items() if row["status"] != "ok"])
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("batch", choices=("001", "007"))
    parser.add_argument("matrix", type=Path)
    parser.add_argument("private", type=Path)
    sys.exit(run(parser.parse_args()))
