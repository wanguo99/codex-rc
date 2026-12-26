"""Read-only diagnostics for a recent signed artifact switch. Never print journal data."""

import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

_MARKERS = (
    "Shutting down",
    "Application shutdown complete.",
    "Started server process",
    "Application startup complete.",
)
_DIAGNOSTIC = re.compile(
    r"warn(?:ing)?|error|exception|critical|fatal|traceback|deprecat|failed|timeout graceful shutdown", re.I
)


def _start(root, commit, now):
    with (root / "state/publish-events.log").open("rb") as log:
        log.seek(max(0, os.fstat(log.fileno()).st_size - 4096))
        lines = log.read().splitlines()
    tx = root / "publish-transaction.json"
    if tx.exists():
        transition = json.loads(tx.read_bytes())
        if transition["phase"] != "switching" or transition["to"] != commit:
            raise ValueError
    else:
        end = json.loads(lines.pop())
        if (
            end["result"] != "published"
            or end["kind"] != "artifact"
            or end["commit"] != commit
            or not 0 <= now - end["time"] <= 600
        ):
            raise ValueError
        now = end["time"]
    event = json.loads(lines.pop())
    start = event["time"]
    if (
        event["result"] != "started"
        or event["kind"] != "artifact"
        or event["commit"] != commit
        or type(start) is not int
        or not 0 <= now - start <= 600
    ):
        raise ValueError
    return start


def _category(message):
    if "timeout graceful shutdown exceeded" in message:
        return "shutdown_idle" if "Cancel 0 running task(s)" in message else "shutdown_timeout"
    if "Workspace read failed" in message and "status=409" in message:
        return "workspace_conflict"
    if "Workspace read failed" in message and "status=429" in message:
        for limit in ("target", "owner", "process", "request_rate"):
            if f"limit={limit}" in message.split():
                return f"workspace_limit_{limit}"
    if "ConnectionClosedError" in message:
        return "websocket"
    if "deprecat" in message.lower():
        return "deprecation"
    return "other"


def _summarize(lines):
    markers = []
    counts = Counter()
    for line in lines:
        row = json.loads(line)
        message = row["MESSAGE"]
        priority = int(row["PRIORITY"])
        pid = int(row["_PID"])
        if not isinstance(message, str) or not 0 <= priority <= 7 or pid <= 0:
            raise ValueError
        for marker in _MARKERS:
            if marker in message:
                markers.append((marker, pid))
        if priority <= 4 or _DIAGNOSTIC.search(message):
            counts[_category(message)] += 1
    if tuple(m for m, _ in markers) != _MARKERS:
        raise ValueError
    old, stop, new, ready = (pid for _, pid in markers)
    if old != stop or new != ready or old == new:
        raise ValueError
    return dict(result="diagnostics" if counts else "clean", lines=len(lines), diagnostics=dict(counts))


def inspect_switch(root: Path, commit: str, now: int) -> dict:
    # PyInstaller adjusts the loader path. Use only system libraries for journalctl.
    stage = "publication"
    try:
        start = _start(root, commit, now)
        stage = "journal"
        result = subprocess.run(
            [
                "/usr/bin/journalctl",
                "--quiet",
                "--no-pager",
                "--boot",
                f"--since=@{start}",
                f"--until=@{now + 1}",
                "--lines=501",
                "--output=json",
                "--output-fields=MESSAGE,PRIORITY,_PID",
                f"_UID={os.geteuid()}",
                "_SYSTEMD_USER_UNIT=codex-rc.service",
            ],
            capture_output=True,
            timeout=5,
            env={"LANG": "C", "PATH": "/usr/bin:/bin"},
        )
        lines = result.stdout.splitlines()
        if result.returncode or result.stderr or not lines:
            raise ValueError
        if len(lines) > 500:
            return {"result": "unverified", "stage": "overflow"}
        stage = "records"
        return _summarize(lines)
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, KeyError, IndexError, RecursionError):
        return {"result": "unverified", "stage": stage}


def report_switch():
    if not sys.platform.startswith("linux") or not getattr(sys, "frozen", False):
        return
    root = Path.cwd()
    if Path(sys.executable) != root / "codex-rc" or os.getenv("CODEX_RC_CENTRAL_DIR") != str(
        root / "state/central"
    ):
        return
    manifest = Path(sys._MEIPASS) / "web/portable-release.json"
    commit = json.loads(manifest.read_bytes())["commit"]
    print(
        "RC_SWITCH_LOG",
        json.dumps(inspect_switch(root, commit, int(time.time())), sort_keys=True),
        flush=True,
    )
