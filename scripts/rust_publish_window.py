"""F24-078. Read-only Linux Rust switch diagnostics for an authenticated service probe.

Pass report_switch the verified executable, data directory, package-info and
PID observed by the probe. No raw journal, caller, address or certificate is
returned. A simulated run callable can replace the fixed journalctl interface.
"""

from collections import Counter
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

from rust_publish_source import SHA, absent, directory, private_file, read_private, require, scratch_path

UNIT = "codex-rc-rust.service"
LIMITS = ("target", "owner", "process", "request_rate")
WARNING = re.compile(
    r"warn(?:ing)?|error|exception|critical|fatal|traceback|deprecat|failed|panic|"
    r"shutdown grace period elapsed|timeout graceful shutdown|timed out",
    re.I,
)
READY = re.compile(r"Codex RC is available at https://([0-9.]+):([0-9]{1,5})/login")


def document(raw):
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "Duplicate field")
        return data

    result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    require(isinstance(result, dict), "Expected JSON object")
    return result


def publication(root, commit, now):
    require(SHA.fullmatch(commit) and type(now) is int and now > 0, "Invalid publication identity")
    events, stamp = read_private(root / "state/publish-events.log", tail=True)
    require(events.endswith(b"\n"), "Partial publication record")
    rows = events.splitlines()
    transaction = root / "publish-transaction.json"
    tx_stamp = None
    end = None
    if absent(transaction):
        end = document(rows.pop())
        require(
            end["commit"] == commit
            and end["kind"] == "artifact"
            and end["result"] == "published"
            and type(end["time"]) is int
            and 0 <= now - end["time"] <= 600,
            "Expected recent completed artifact switch",
        )
    else:
        raw, tx_stamp = read_private(transaction)
        tx = document(raw)
        require(tx["to"] == commit and tx["phase"] == "switching", "Unexpected transaction")
    event = document(rows.pop())
    start = event["time"]
    require(
        event["commit"] == commit
        and event["kind"] == "artifact"
        and event["result"] == "started"
        and type(start) is int
        and 0 < start <= now
        and 0 <= (end["time"] if end else now) - start <= 600
        and (end is None or end.get("caller") == event.get("caller")),
        "Unexpected publication start",
    )
    return start, stamp, tx_stamp


def category(message):
    if "HTTPS shutdown grace period elapsed" in message:
        return "shutdown_timeout"
    if "timeout graceful shutdown exceeded" in message:
        return "shutdown_idle" if "Cancel 0 running task(s)" in message else "shutdown_timeout"
    if "Workspace read failed" in message:
        fields = message.split()
        if "status=409" in fields:
            return "workspace_conflict"
        if "status=429" in fields:
            for limit in LIMITS:
                if "limit=" + limit in fields:
                    return "workspace_limit_" + limit
        if "status=503" in fields:
            return "workspace_unavailable"
    if "ConnectionClosedError" in message:
        return "websocket"
    if "deprecat" in message.lower():
        return "deprecation"
    return "other"


def summarize(lines, start, now, pid):
    # Rust emits one final shutdown confirmation, a certificate fingerprint at
    # startup, and one ready line per bound listener (loopback then optional LAN).
    counts = Counter()
    seen = {}
    old = None
    initialized = False
    listeners = []
    timestamp = start * 1_000_000
    for line in lines:
        row = document(line)
        cursor = row["__CURSOR"]
        require(isinstance(cursor, str) and cursor, "Invalid journal cursor")
        if cursor in seen:
            require(seen[cursor] == row, "Conflicting journal records")
            continue
        seen[cursor] = row
        message = row["MESSAGE"]
        require(
            isinstance(message, str)
            and row["_UID"] == str(os.geteuid())
            and row["_SYSTEMD_USER_UNIT"] == UNIT
            and re.fullmatch("[0-7]", row["PRIORITY"])
            and re.fullmatch("[1-9][0-9]{0,9}", row["_PID"])
            and re.fullmatch("[0-9]{1,20}", row["__REALTIME_TIMESTAMP"]),
            "Unverified journal scope",
        )
        instant = int(row["__REALTIME_TIMESTAMP"])
        require(timestamp <= instant < (now + 1) * 1_000_000, "Unexpected journal time")
        timestamp = instant
        process = int(row["_PID"])
        if message == "Application shutdown complete.":
            require(old is None and process != pid, "Unexpected shutdown")
            old = process
        elif message.startswith("HTTPS certificate SHA-256:"):
            require(
                old
                and process == pid
                and not initialized
                and re.fullmatch("HTTPS certificate SHA-256: [0-9a-f]{64}", message),
                "Unexpected initialization",
            )
            initialized = True
        elif message.startswith("Codex RC is available"):
            marker = READY.fullmatch(message)
            require(marker and initialized and process == pid, "Unexpected startup")
            address, port = ipaddress.IPv4Address(marker[1]), int(marker[2])
            require(
                1 <= port <= 65535
                and (
                    (not listeners and str(address) == "127.0.0.1")
                    or (len(listeners) == 1 and not address.is_loopback and port == listeners[0])
                ),
                "Unexpected listener",
            )
            listeners.append(port)
        if int(row["PRIORITY"]) <= 4 or WARNING.search(message):
            counts[category(message)] += 1
    require(listeners, "Missing switch confirmation")
    return {"result": "diagnostics" if counts else "clean", "lines": len(seen), "diagnostics": dict(counts)}


def inspect_switch(root, commit, now, *, pid, run):
    stage = "publication"
    try:
        directory(root)
        require(type(pid) is int and pid > 0, "Invalid active PID")
        snapshot = publication(root, commit, now)
        start = snapshot[0]
        stage = "journal"
        scratch = scratch_path()
        env = {key: str(scratch) for key in ("HOME", "TMPDIR", "TMP", "TEMP", "XDG_CACHE_HOME")}
        result = run(
            [
                "/usr/bin/journalctl",
                "--quiet",
                "--no-pager",
                "--boot",
                f"--since=@{start}",
                f"--until=@{now + 1}",
                "--lines=501",
                "--output=json",
                "--output-fields=MESSAGE,PRIORITY,_PID,_UID,_SYSTEMD_USER_UNIT",
                f"_UID={os.geteuid()}",
                f"_SYSTEMD_USER_UNIT={UNIT}",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=5,
            env=env | {"LANG": "C", "PATH": "/usr/bin:/bin"},
        )
        require(result.returncode == 0 and not result.stderr and result.stdout, "Journal unavailable")
        lines = result.stdout.splitlines()
        if len(lines) > 500:
            return {"result": "unverified", "stage": "overflow"}
        stage = "records"
        summary = summarize(lines, start, now, pid)
        stage = "publication"
        require(snapshot == publication(root, commit, now), "Publication changed")
        return summary
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, IndexError, RecursionError):
        return {"result": "unverified", "stage": stage}


def report_switch(root, executable, state, package, pid, *, run=None, now=None):
    """Emit RC_SWITCH_LOG only from the matching private managed layout."""
    if sys.platform != "linux" or executable != root / "codex-rc" or state != root / "state/central":
        return None
    try:
        if Path.cwd() != root or not isinstance(package, dict):
            return None
        folders = (root, root / "state", state)
        layout = tuple(directory(folder) for folder in folders)
        commit = package["commit"]
        if not (
            SHA.fullmatch(commit)
            and commit == package["rustCommit"] == package["webCommit"]
            and package["os"] == "linux"
            and package["arch"] == "x86_64"
            and package["buildProfile"] in ("build", "package", "update")
        ):
            return None
        fd = os.open(executable, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = private_file(executable, fd)
            if not info.st_mode & stat.S_IXUSR:
                return None
            result = inspect_switch(
                root,
                commit,
                int(time.time()) if now is None else now,
                pid=pid,
                run=subprocess.run if run is None else run,
            )
            try:
                require(
                    private_file(executable, fd).st_ctime_ns == info.st_ctime_ns
                    and tuple(directory(folder) for folder in folders) == layout,
                    "Managed installation changed",
                )
            except (OSError, ValueError, RuntimeError):
                result = {"result": "unverified", "stage": "runtime"}
        finally:
            os.close(fd)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return None
    print("RC_SWITCH_LOG", json.dumps(result, sort_keys=True), flush=True)
    return result
