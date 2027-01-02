"""INT-011. Verify the original 018 Firefox timeout and exact touch/chooser boundaries."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from message_states import unique
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import supplement_018_picker_channel as channel
import supplement_018_picker_control as control
import supplement_018_picker_pair as pair
from supplement_018_picker_results import PUBLIC, exact
import supplement_018_picker_trace as trace
import supplement_018_picker_workspace as workspace

FIRST = 'page.waitForEvent: Timeout 30000ms exceeded while waiting for event "filechooser"'
SETUP = {"neighbors": (trace, 1), "control": (control, 4), "pair": (pair, pair.REPEATS)}
SCRIPTS = {
    "tests/int-domains.mjs": "70c90ed808d434c1a1017e53d7934be7fb474736443ca8e35ebd3d74061d21b1",
    "tests/workspace/int-fire.mjs": "1c87c4f8e0b000e32faebaf33f5f86bcfabe05f68767d517918ac434ee7ecc96",
}
SIGNALS = SCRIPTS | {
    "tests/workspace/int-fire.mjs": "ef6e0b7aed6e18be86dd687940a7cdf97cc6683407d9d3fbc78fe15e044b4eaf",
    channel.CORE: channel.EXPECTED,
}
CONTROLS = {
    "tests/workspace/int-dynamic.mjs": "0b6ca0bbf9dd14b65d7c7aa57497c11488118cc022eed8651d504563ef46b1a0",
    "tests/workspace/int-fixed.mjs": "6b70a210d9494715f04ad2745b76b109d1500340ce75040686a2612c96859625",
    "tests/workspace/int-reverse.mjs": "b7088b09f308973cf0d9fa2b0997662fa57a44681df8439fc039b261b5a47a30",
}
PAIRED = {
    "tests/int-dynamic.mjs": "1d1eb585e5b826c0332eb4db3331c82f005043a791d3d5448a82fefab3436a1e",
    "tests/int-fixed.mjs": "1c86720768b2941b38b04cc9c15afa981338ea73eab9a092a913e98b42de1b28",
    **{k: v for k, v in CONTROLS.items() if not k.endswith("reverse.mjs")},
}


def verified(folder, driver, names):
    run = json.loads((folder / "run.json").read_bytes(), object_pairs_hook=unique)
    rows = [
        json.loads(line, object_pairs_hook=unique)
        for line in (folder / "attempts.jsonl").read_bytes().splitlines()
    ]
    matrix = json.loads(PUBLIC.read_bytes(), object_pairs_hook=unique)
    proof = matrix["groups"]["A"]
    attempt = run["attempt"]
    require(re.fullmatch("[a-f0-9]{32}", attempt), "Wrong attempt")
    base = dict(
        batch=matrix["batch"],
        groups={"A": dict(run=proof["run"], web=proof["frontendSha256"])},
        pins=trace.picker.fixed(),
        runner=digest(Path(driver.__file__)),
        attempt=attempt,
        inputs=[["A", name, "firefox", "touch"] for name in names],
        serviceStarted=False,
    )
    src = folder / "lab/src/frontend"
    exact(manifest(src / "dist")["sha256"], proof["frontendSha256"])
    for key, value in trace.INPUTS.items():
        exact(digest(src / key), value)
    return base, run, rows


def target(raw, number):
    pattern = (
        rf"^(ok|not ok) {number} - "
        + re.escape(trace.web.TEST)
        + r"\n  ---\n  duration_ms: (\d+(?:\.\d+)?)\n(.*?)^  \.\.\.$"
    )
    ((state, duration, block),) = re.findall(pattern, raw, re.M | re.S)
    data = dict(number=number, targetMs=float(duration), targetPassed=state == "ok")
    if state == "not ok":
        require(FIRST in block and "name: 'TimeoutError'" in block, "Review other failure")
        ((filename, line, column),) = re.findall(
            r"/workspace/(interaction-delivery|int-(?:fire|dynamic|fixed|reverse))\.mjs:(\d+):(\d+)\)", block
        )
        data.update(error="filechooser-timeout", limitMs=30000, at=[filename, int(line), int(column)])
    return data


def prefix(folder):
    """Publish an immutable prefix, without treating a browser still in progress as a finished suite."""
    base, run, rows = verified(folder, workspace, ["workspace"])
    exact({k: run[k] for k in base}, base)
    exact(run["drivers"], workspace.DRIVERS)
    exact(
        rows[0],
        dict(
            group="A",
            case="workspace",
            engine="firefox",
            view="touch",
            attempt=run["attempt"],
            state="started",
            phase="browser",
        ),
    )
    raw = (folder / "lab/workspace.log").read_bytes().split(b"# Subtest: ", 99)
    require(len(raw) == 100, "Missing neighbor after timeout")
    part = b"# Subtest: ".join(raw[:99])
    text = part.decode()
    names = re.findall(r"^(ok|not ok) (\d+) - (.+)$", text, re.M)
    exact([n for _, n, _ in names], list(map(str, range(1, 99))))
    failures = [int(n) for state, n, _ in names if state != "ok"]
    exact([name for _, _, name in names[-3:]], trace.TRIO)
    data = target(text, 97)
    if not data["targetPassed"]:
        exact(data["at"], ["interaction-delivery", 59, 29])
    return base | dict(
        scope="first-98-only", prefixSha256=sha256(part).hexdigest(), failed=failures, target=data
    )


def observation(raw, name, failed):
    (line,) = re.findall("^# INT fire (.+)$", raw, re.M)
    data = json.loads(line, object_pairs_hook=unique)
    exact(sorted(data), ["events", "issues", "stages"])
    exact(data["issues"], [])
    sizes = trace.web.SIZES
    if name == "reverse":
        sizes = sizes[:2] + sizes[2:][::-1]
    rows = data["stages"]
    require(1 <= len(rows) <= 4 and (failed or len(rows) == 4), "Missing stage")
    exact([row[:3] for row in rows], sizes[: len(rows)])
    previous = 0
    for index, row in enumerate(rows):
        labels = []
        for kind, ms in row[3:]:
            require(type(ms) is int and previous <= ms, "Nonmonotonic chooser observation")
            previous = ms
            labels.append(kind)
        if failed and index == len(rows) - 1:
            exact(labels, ["armed", "tapped", "rejected"])
        else:
            require(
                labels
                in (
                    ["armed", "picked", "tapped", "visible", "removed"],
                    ["armed", "tapped", "picked", "visible", "removed"],
                ),
                "Partial or wrong selection",
            )
    events = []
    last = 0
    for ms, kind, role, x, y, trusted, disabled, active in data["events"]:
        require(
            type(ms) is int
            and last <= ms
            and type(x) is int
            and type(y) is int
            and all(type(flag) is int and flag in (0, 1) for flag in (trusted, disabled, active)),
            "Invalid event",
        )
        last = ms
        if role in ("add", "file") and kind in (
            "touchstart",
            "touchend",
            "click",
            "bubble",
            "prevented",
            "cancel",
            "change",
        ):
            events.append([ms, kind, role, x, y, trusted, disabled, active])
    expected = []
    for i in range(len(rows)):
        expected.extend([["touchstart", "add"], ["touchend", "add"], ["click", "add"], ["click", "file"]])
        if name in control.MODES:
            expected.append(["bubble", "file"])
        if not failed or i + 1 < len(rows):
            expected.append(["change", "file"])
    exact([e[1:3] for e in events if e[1] != "cancel"], expected)
    for event in events:
        if event[1] in ("touchstart", "touchend", "click"):
            exact(event[-3:], [int(event[2] == "add"), 0, 1])
    return dict(stages=rows, events=events, issues=[])


def signals(raw, stages):
    """Preserve the reached hops for a rejected chooser. A picked file needs both hops."""
    (line,) = re.findall("^# INT signals (.+)$", raw, re.M)
    entries = json.loads(line)
    position = 0
    for i, row in enumerate(stages, 1):
        phases = dict(row[3:])
        last = phases["armed"]
        for name in ("firefox", "relay"):
            if position == len(entries) and "rejected" in phases:
                break
            require(position < len(entries), "Missing Firefox signal")
            idx, hop, ms, enabled = entries[position]
            exact([idx, hop, enabled], [i, name, 1])
            require(
                type(ms) is int and last <= ms <= phases.get("picked", phases.get("rejected")),
                "Wrong chooser timing",
            )
            last = ms
            position += 1
    exact(position, len(entries))
    return entries


def series(folder, driver, repeats):
    names = [f"{job}-{i + 1}" for i in range(repeats) for job in driver.CASES]
    base, run, rows = verified(folder, driver, names)
    scripts = {trace: SCRIPTS, control: CONTROLS, pair: PAIRED, channel: SIGNALS}[driver]
    for filename, expected in scripts.items():
        exact(digest(folder / "lab/src/frontend" / filename), expected)
    results = []
    parse = bound(trace.tap, SUITES=driver.CASES)
    for name, started, finished in zip(names, rows[::2], rows[1::2], strict=True):
        fields = dict(
            group="A", case=name, engine="firefox", view="touch", attempt=base["attempt"], phase="browser"
        )
        exact(started, dict(fields, state="started"))
        job = name.split("-")[0]
        log = folder / (name + ".log")
        raw = log.read_text()
        state = finished["state"]
        require(state in ("failed", "passed"), "Missing browser result")
        code = int(state == "failed")
        counts = parse(job, raw, code)
        item = dict(fields, state=state, exit=code, logSha256=digest(log), tap=counts)
        exact(finished, item)
        number = driver.CASES[job].index(trace.web.TEST) + 1
        exact(counts.get("failedTests", []), [number] if code else [])
        detail = target(raw, number)
        exact(detail["targetPassed"], not code)
        if code:
            filename = {"neighbors": "interaction-delivery", "observed": "int-fire", "solo": "int-fire"}.get(
                job, "int-" + job
            )
            path = folder / "lab/src/frontend/tests/workspace" / (filename + ".mjs")
            marker = "        const picker = page.waitForEvent('filechooser')"
            exact(detail["at"], [filename, path.read_text().splitlines().index(marker) + 1, 29])
        mode = "dynamic" if driver == channel else job
        recorded = {} if job == "neighbors" else observation(raw, mode, bool(code))
        if driver == channel:
            recorded["signals"] = signals(raw, recorded["stages"])
        results.append(item | dict(target=detail) | recorded)
    expected = base | dict(
        scripts=scripts, state="failed" if any(r["exit"] for r in results) else "finished", phase="complete"
    )
    exact(run, expected)
    return expected | dict(
        results=results,
        journalSha256=digest(folder / "attempts.jsonl"),
        runSha256=digest(folder / "run.json"),
    )


def export(private):
    rows = [prefix(private / "order")] + [series(private / name, *args) for name, args in SETUP.items()]
    require(len({r["attempt"] for r in rows}) == len(rows), "Duplicate attempt")
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("private", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--channel", action="store_true")
    args = cli.parse_args()
    rows = (
        [series(args.private / "channel", channel, channel.REPEATS)] if args.channel else export(args.private)
    )
    with args.output.open("x") as target_file:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=target_file)
    raise SystemExit(int(any(r.get("failed") or r.get("state") == "failed" for r in rows)))
