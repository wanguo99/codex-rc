"""025 C/D H108. Keep BASE-12 unmodified and isolate two observations of the switch gate."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
from uuid import uuid4

from ab024_seen import stage
from batch import BE, FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from message_states import unique
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from timing_review import change
from web_lab import run_browser


PINS = ROOT / "integration/batches/025.json"
LOCK = "2a901bc049e7b0d2366b235ed8b774507759f01904e95e278e6385631f23723c"
PUBLIC = ROOT / "docs/acceptance/025/matrix.json"
SCRIPT = "test_rust_history_prefetch.py"
ORIGINAL = {
    SCRIPT: "fe55f161a89825a3699c0599cb35537d765d7151af202fc141e54f8911ebb9b6",
    "rust_history_prefetch.mjs": "4ce6553b2b66419b7ee525399dc0ab18863e778b1ba7bf5458ba912955ef40e3",
    "test_rust_workspace_frames.py": "9b70ca7482ad9815b9b0d5edff5d021d41371c6893e9a4bf0deba3b29acd56ae",
}
CASES = ("switch", "scroll", "partial", "failed")
OBSERVERS = ("watch", "barrier")
METHODS = """
        self.clock = monotonic_ns
        self.begin = self.clock()

    def mark(self, name):
        print("H108", name, self.clock() - self.begin, flush=True)

    async def closing_reader(self, ws):
        await ws.wait_closed()
        self.mark("reader-closed")

    async def snapshot(self, name):
        response = await self.owner.get("diagnostics")
        check("x-rc-stub" not in response.headers, "placeholder diagnostics")
        view = success(response)
        (target,) = view["targets"]
        check(target["targetId"] == self.target, "wrong diagnostic target")
        value = target["inFlightReads"]
        check(type(value) is int and 0 <= value <= 4 and value == view["inFlightReads"], "target scope")
        self.mark(name + "-" + str(value))
"""


def projection(source, mode):
    """Instrument only a disposable Python copy. Chromium keeps its original cancellation assertion."""
    require(mode in OBSERVERS, "Unexpected observation")
    source = change(source, "import sqlite3", "import sqlite3\nfrom time import monotonic_ns")
    source = change(source, "        self.visits = []", "        self.visits = []" + METHODS)
    source = change(
        source,
        '        if name == "replacement":',
        """        if name == "replacement":
            self.mark("replacement-same" if ws is self.reader else "replacement-new")""",
    )
    source = change(
        source,
        "            self.visits.append(n)",
        """            self.visits.append(n)
            self.mark("native-" + str(n))""",
    )
    source = change(
        source,
        "            self.paused.put_nowait(n)",
        """            self.reader = ws
            self.watching = asyncio.create_task(self.closing_reader(ws))
            self.paused.put_nowait(n)""",
    )
    source = change(
        source,
        "            await self.proceed.wait()",
        """            await self.proceed.wait()
            self.mark("native-resumed")""",
    )
    source = change(
        source,
        "        await browser(host, dist, url=url, password=password, target=target)",
        """        check(case == "switch", "observer is switch-only")
        host.owner = owner
        host.target = target
        await browser(host, dist, url=url, password=password, target=target)
        host.mark("browser-done")""",
    )
    ready = '                send("held")'
    release = "                host.proceed.set()"
    extra = ""
    if mode == "barrier":
        source = change(source, ready, '                await host.snapshot("busy")\n' + ready)
        extra = "                await asyncio.wait_for(asyncio.shield(host.watching), 8)\n"
        source = change(
            source,
            '        host.mark("browser-done")',
            '        host.mark("browser-done")\n        await host.snapshot("end")',
        )
    return change(
        source,
        release,
        '                host.mark("abort-signal")\n'
        + extra
        + '                host.mark("release")\n'
        + release,
    )


def validate_trace(lines, mode):
    events = {}
    for line in lines:
        match = re.fullmatch(r"H108 ([a-z0-9-]+) ([0-9]+)", line)
        require(match and match[1] not in events, "Invalid or duplicated event")
        events[match[1]] = int(match[2])
    names = {
        "native-0",
        "native-1",
        "abort-signal",
        "reader-closed",
        "release",
        "native-resumed",
        "replacement-new",
        "browser-done",
    }
    if mode == "barrier":
        (busy,) = [name for name in events if re.fullmatch("busy-[1-4]", name)]
        names.update([busy, "end-0"])
    require(
        set(events) == names and list(events.values()) == sorted(events.values()),
        "Missing or unexpected observation",
    )

    def ordered(*keys):
        return [name for name in events if name in keys] == list(keys)

    require(
        ordered("native-0", "native-1", "abort-signal", "release", "native-resumed", "browser-done")
        and ordered("native-1", "reader-closed", "browser-done")
        and ordered("native-1", "replacement-new", "browser-done"),
        "Impossible observation sequence",
    )
    if mode == "barrier":
        require(
            ordered("native-1", busy, "abort-signal", "release", "browser-done", "end-0")
            and ordered("reader-closed", "release"),
            "Failed to observe reader close before release",
        )
    return events


def observation(case, code, output):
    require(case in (*CASES, *OBSERVERS) and type(code) is int, "Unknown case or exit")
    name = case if case in CASES else "switch"
    lines = output.splitlines()
    require(
        code == 0 and lines[:1] == ["Rust " + name] and lines[-2:-1] == ["PASS Rust " + name],
        "Check original probe result",
    )
    end = re.fullmatch(
        "PASS: ([1-9][0-9]*) v2 HTTP operations validated against the reference route models", lines[-1]
    )
    require(end and int(end[1]) == (5 if case == "barrier" else 4), "Route evidence missing")
    if case in CASES:
        require(len(lines) == 3, "Review additional diagnostics")
        events = {}
    else:
        events = validate_trace(lines[1:-2], case)
    return dict(routes=int(end[1]), events=events)


def inputs(matrix, group):
    require(group in ("C", "D") and digest(PINS) == LOCK, "Wrong pins")
    pins = read_pins(PINS)
    frame = context(matrix, pins)
    public = json.loads(PUBLIC.read_bytes(), object_pairs_hook=unique)
    require(
        public["batch"] == frame[0]["batch"]
        and set(public["groups"]) == set("CD")
        and public["branches"] == frame[0]["branches"]
        and public["sources"] == frame[1]
        and public["snapshot"] == frame[2]["snapshot"]
        and public["versions"] == frame[2]["versions"],
        "Wrong pair",
    )
    target, proof = checked_group(matrix, frame, group)
    require(proof == public["groups"][group], "Unpublished program")
    return pins, target, proof


def prepare(root, group, pins, target, modules):
    tree = pins["main"] + ":frontend" if group == "C" else pins[FE] + ":rust-frontend"
    stage(root, target, modules, tree, pins["main"], pins[BE])
    candidate = root / "candidate"
    shutil.copyfile(target / "backend/codex-rc", candidate)
    candidate.chmod(0o500)
    for mode in OBSERVERS:
        with (root / "scripts" / (mode + "_025.py")).open("x") as stream:
            stream.write(projection((root / "scripts" / SCRIPT).read_text(), mode))


def check(root, pins, proof):
    require(
        manifest(root / "frontend/dist")["sha256"] == proof["frontendSha256"]
        and digest(root / "candidate") == proof["binarySha256"],
        "Changed candidate",
    )
    scripts = root / "scripts"
    require(all(digest(scripts / k) == v for k, v in ORIGINAL.items()), "Changed BASE-12 history scripts")
    for mode in OBSERVERS:
        require(
            (scripts / (mode + "_025.py")).read_text() == projection((scripts / SCRIPT).read_text(), mode),
            "Changed observer",
        )
    require(
        (scripts / SCRIPT).read_bytes() == git(ROOT, "show", pins[BE] + ":scripts/" + SCRIPT), "Wrong source"
    )


def probe(root, group, case, read):
    script = SCRIPT if case in CASES else case + "_025.py"
    name = case if case in CASES else "switch"
    cmd = [
        sys.executable,
        "-B",
        "scripts/" + script,
        "candidate",
        "--candidate-only",
        "--dist",
        "frontend/dist",
        "--case",
        name,
    ]
    file = root / (case + ".exit")
    if not read:
        result = run_browser(root / "src", Path.home() / ".cache/ms-playwright", root, "chromium", case, cmd)
        with file.open("x") as stream:
            stream.write(str(result.returncode))
    code = int(file.read_text())
    log = root / (case + ".log")
    row = dict(case=case, exit=code, sha256=digest(log))
    try:
        row.update(observation(case, code, log.read_text()), passed=True)
    except ValueError:
        row.update(passed=False)
    print(group, case, code, row["passed"], flush=True)
    return row


def run(args):
    os.umask(0o077)
    root = args.output.absolute()
    matrix = args.matrix.resolve(strict=True)
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and root == root.resolve()
        and root.is_relative_to(ROOT / ".local")
        and not root.is_relative_to(matrix)
        and root.parent.stat().st_uid == os.geteuid()
        and not root.parent.stat().st_mode & 0o077
        and Path(os.environ["TMPDIR"]).resolve(strict=True) == root.parent,
        "Use a private temporary directory and virtual environment",
    )
    group = args.group
    pins, target, proof = inputs(matrix, group)
    if not args.read:
        require(args.modules, "Need offline Web dependencies")
        root.mkdir()
        prepare(root / "src", group, pins, target, args.modules)
        (root / "attempt").write_text(uuid4().hex)
    check(root / "src", pins, proof)
    rows = [probe(root, group, k, args.read) for k in (*CASES, *OBSERVERS)]
    check(root / "src", pins, proof)
    require(inputs(matrix, group) == (pins, target, proof), "Changed matrix")
    report = dict(
        group=group,
        attempt=(root / "attempt").read_text(),
        pins=pins,
        build=proof,
        matrix=digest(PUBLIC),
        tool=digest(Path(__file__)),
        rows=rows,
    )
    path = root / "results.json"
    if args.read:
        require(json.loads(path.read_bytes(), object_pairs_hook=unique) == report, "Incorrect receipt")
    else:
        with path.open("x") as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
    print(report["attempt"], digest(path))
    return int(any(not row["passed"] for row in rows))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("group", choices=("C", "D"))
    cli.add_argument("--modules", type=Path)
    cli.add_argument("--read", action="store_true")
    raise SystemExit(run(cli.parse_args()))
