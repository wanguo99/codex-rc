"""Replay the completion rules of the two HTTPS drivers and the timeline benchmark."""

from functools import cache
from io import BytesIO
import json
import math
import re
import subprocess
import tarfile

from fe11_snapshot import digest
from matrix import ROOT, require

# The HTTPS children run sequentially. Each must reach its own recorded result.
LOGIN = {
    "shared-login-https": "assert.deepEqual([...codes].sort(), [200, 409])",
    "terminal-https": "assert.deepEqual(errors, [])",
}
RECEIPTS = {
    "test_goal_usage_and_idle_edit_between_mobile_and_desktop": "assert.ok(await button(wide, '确认替换目标').isDisabled())",
    "test_peer_finishes_turn_after_preflight_before_dispatch": "assert.deepEqual(posts, [stale, peer, retry])",
    "test_plan_mode_between_mobile_and_desktop": "assert.deepEqual(writes, ['plan', 'default'])",
    "test_session_menu_between_mobile_and_desktop": "assert.deepEqual(writes[1].settings.sessionMenuOrder, writes[2].settings.sessionMenuOrder)",
    "test_session_order_between_mobile_and_desktop": "assert.ok(writes[0] === mobile && writes[1] === desktop)",
    "test_two_devices_and_lost_creation_receipt": (
        "assert.equal(creates, 1)",
        "assert.equal(answered, 2)",
        "assert.equal(dismissed, 2)",
    ),
}


@cache
def archive(commit, *paths):
    require(re.fullmatch("[a-f0-9]{40}", commit), "Expected full frontend commit")
    repo = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True, cwd=ROOT).strip()
    data = subprocess.check_output(["git", "archive", commit, *paths], cwd=repo)
    with tarfile.open(fileobj=BytesIO(data)) as files:
        return {e.name: files.extractfile(e).read() for e in files if e.isfile()}


def driver_source(lab, commit, suite):
    """run.json covers frontend, tools and archive tests. Bind the Python driver and fixtures too."""
    scripts = (
        ("test-shared-login.py",) if suite == "login" else ("probe-browser-receipts.py", "fixture_tls.py")
    )
    files = archive(commit, "backend", "tests", *("scripts/" + name for name in scripts))
    run = lab / "run"
    actual = {
        p.relative_to(run).as_posix(): p.read_bytes()
        for name in ("backend", "tests", "scripts")
        for p in (run / name).rglob("*")
        if p.is_file()
    }
    require(files == actual, "Changed HTTPS driver or backend")
    return digest(sorted(files.items()))


def child_checks(lab, suite):
    children = list(map(json.loads, (lab / "assertions.jsonl").read_bytes().splitlines()))
    expected = LOGIN if suite == "login" else RECEIPTS
    require(len(children) == len(expected), "Missing HTTPS child")
    for (name, call), counts in zip(expected.items(), children, strict=True):
        path = "frontend/tests/" + (name if suite == "login" else "browser-receipts") + ".mjs"
        lines = [s.strip() for s in (lab / "run" / path).read_text().splitlines()]
        block = [call] if isinstance(call, str) else list(call)
        starts = [i for i in range(len(lines)) if lines[i : i + len(block)] == block]
        require(
            len(starts) == 1
            and all(counts.get(f"{path}:{starts[0] + i + 1}", 0) > 0 for i in range(len(block))),
            "Missing HTTPS assertion " + name,
        )


def login(text, engine):
    tag = re.escape(engine)
    pattern = (
        rf"{tag} PASS HTTPS simultaneous login, reload and logout \[ (?:200, 409|409, 200) \]\n"
        rf"{tag} terminal click to ready \(ms\) [0-9]+\n"
        rf"{tag} PASS HTTPS WSS SSH PTY echo, reopen and server logout\n"
    )
    require(re.fullmatch(pattern, text), "Incomplete HTTPS login or terminal")


def receipts(text):
    # IsolatedAsyncioTestCase may report a slow setup while a method's result is still pending.
    text = re.sub(r"Executing <Task [^\n]*> took [0-9]+\.[0-9]+ seconds\n", "", text)
    expected = "".join(f"{name} (__main__.BrowserProbe.{name}) ... ok\n" for name in RECEIPTS)
    require(
        re.fullmatch(re.escape(expected) + r"\n-{70}\nRan 6 tests in [0-9]+\.[0-9]+s\n\nOK\n", text),
        "Incomplete receipt tests",
    )


def timeline(text, engine):
    """The standard runner clears RC_TIMELINE_* and uses 100 messages per viewport."""
    head, sep, data = text.partition("> node tests/timeline-performance.mjs\n\n")
    require(sep and re.fullmatch(r"\n> [^\n]+ test:timeline\n", head), "Unexpected timeline command")
    rows = list(map(json.loads, data.splitlines()))
    require(len(rows) == 6, "Incomplete timeline")
    for start, device in ((0, "desktop"), (3, "mobile")):
        part = rows[start : start + 3]
        require(
            all(r["engine"] == engine and r["device"] == device for r in part), "Wrong browser or viewport"
        )
        switch, read, send = part[0]["switching"], part[1]["reading"], part[2]
        numbers = [
            switch["switches"],
            switch["subscribed"],
            switch["sockets"],
            switch["growth"],
            read["drift"],
            read["beforeJump"],
            read["getCount"],
            read["gaps"],
            read["duplicates"],
            send["count"],
            send["writes"],
            send["paintP95"],
            send["echoP95"],
            *(send[k] for k in ("missing", "blank", "unread", "replaced", "duplicates")),
            send["gets"]["transcript"],
            send["gets"]["catalog"],
        ]
        require(all(type(n) in (float, int) and math.isfinite(n) for n in numbers), "Invalid timeline values")
        require(
            switch["switches"] == switch["subscribed"] == 20
            and 0 <= switch["sockets"] <= 1
            and switch["growth"] <= 0
            and switch["reopened"] is (None if device == "desktop" else False),
            "Timeline subscription",
        )
        require(
            0 <= read["drift"] <= 3
            and read["jumped"] is False
            and read["followed"] is read["ordered"] is read["cursor"] is True
            and read["beforeJump"] == 2
            and 0 <= read["getCount"] <= 3
            and read["gaps"] == read["duplicates"] == 0,
            "Timeline reading",
        )
        require(
            send["count"] == 100
            and send["writes"] == 101
            and 0 <= send["paintP95"] <= 100
            and 0 <= send["echoP95"]
            and all(send[k] == 0 for k in ("missing", "blank", "unread", "replaced", "duplicates"))
            and send["gets"]["transcript"] == send["gets"]["catalog"] == 0,
            "Timeline delivery",
        )


def completion(meta, lab, text):
    suite, engine = meta["suite"], meta["engine"]
    if suite == "timeline":
        timeline(text, engine)
        return {"viewports": 2, "sendsPerViewport": 100}
    if suite == "receipts":
        receipts(text)
    else:
        require(suite == "login", "Unknown HTTPS suite")
        login(text, engine)
    child_checks(lab, suite)
    return {"children": len(LOGIN if suite == "login" else RECEIPTS)}
