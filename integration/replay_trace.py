"""Record transport timing, not private browser data. Reject unmatched response identities."""

import json
from pathlib import Path
import re
import shutil

from batch import require
from scripts.build.common import digest

REGISTRY = "bb8898972ea328686448a5beb3900048d01b8db3f5ed536a2c4593a9056f3fd5"
REGISTRY_019 = "db203bce17b183c9b30e6afb6c74bf25c60a2c088d1e9ff4268aa3a1d211b00b"
# 017/018 upload and receipt observers append only an export of their report.
REPORT_EXPORT = "301623d510153c8f0a3e482f48d5b427dc20cd0c421a5dabcd37c5713410f29e"
# 024 arms the session wait before login and rethrows its original rejection.
REGISTRY_024 = "f51c8f48691c3fce72f4ac4469ed352693cc804c9317b1a6f6b3615b746b84e6"
HELD_024 = "38217771236ef17e6cd335865862bede2daf803424da4d6535112ee9a5239e2f"
REVIEWED = (REGISTRY, REGISTRY_019, REPORT_EXPORT)
CHANNEL = {"framesent", "framereceived", "socketerror", "close"}


def install(src, contracts):
    folder = src / "scripts/frontend_acceptance"
    page = folder / "registry_fixture.mjs"
    # A driver binding REGISTRY to a specialized fixture requires that exact digest.
    accepted = REVIEWED if REGISTRY == REVIEWED[0] else (REGISTRY,)
    fingerprint = digest(page)
    if fingerprint == REGISTRY_024:
        require(digest(folder / "held_response.mjs") == HELD_024, "Review login response helper")
    require(fingerprint in accepted, "Unreviewed browser fixture. Cannot install transport recorder")
    routes = []
    for line in contracts.read_text().splitlines():
        entry = json.loads(line)
        if not entry["id"].startswith("H"):
            continue
        require(re.fullmatch(r"H[0-9]{3}", entry["id"]), "Unexpected HTTP identifier")
        for item in entry["transport"]:
            method, path = item.split(" ", 1)
            parts = [None if p.startswith("{") else p for p in path.split("/")]
            routes.append([entry["id"], method, parts])
    trace = folder / "replay_trace.mjs"
    require(not trace.exists(), "Trace helper collision")
    shutil.copyfile(Path(__file__).with_suffix(".mjs"), trace)
    with (folder / "replay_routes.mjs").open("x") as file:
        file.write("export const routes = " + json.dumps(routes))
    anchor = "  const page = await context.newPage()"
    original = page.read_text()
    require(original.count(anchor) == 1, "Review page setup")
    page.write_text(
        "import { watch } from './replay_trace.mjs'\n"
        + original.replace(anchor, anchor + "\n  watch(page, origin)")
    )
    return True


def check(events, *, successful=False):
    outstanding = set()
    responses = set()
    sockets = set()
    serials = set()
    last = -1
    for timestamp, device, name, *values in events:
        require(type(timestamp) is int and timestamp >= last >= -1 and timestamp >= 0, "Clock order")
        require(type(device) is int and device > 0, "Device number")
        last = timestamp
        if name in {"console", "pageerror", "crash"}:
            require(not values, "Raw error not allowed")
            continue
        require(values and type(values[0]) is int and values[0] > 0, "Sequence")
        key = device, values[0]
        if name in {"request", "socket"}:
            require(values[0] not in serials, "Duplicate serial")
            serials.add(values[0])
        if name == "request":
            require(len(values) == 2 and re.fullmatch(r"H[0-9]{3}|unclassified", values[1]), "Route label")
            outstanding.add(key)
        elif name in {"failed", "response"}:
            require(key in outstanding, "Unknown request")
            if name == "response":
                require(key not in responses, "Repeated response")
                responses.add(key)
                require(len(values) == 2 and type(values[1]) is int and 100 <= values[1] <= 599, "Status")
                # A body can still fail after response headers.
            else:
                require(len(values) == 1, "Failure data")
                outstanding.remove(key)
        elif name == "socket":
            require(len(values) == 1, "Socket data")
            sockets.add(key)
        else:
            require(len(values) == 1 and name in CHANNEL and key in sockets, "Unknown socket event")
            if name == "close":
                sockets.remove(key)
    if successful:
        require(responses, "No correlated HTTP responses")
        require(not any(x[2] == "crash" for x in events), "Browser crashed")
    return events
