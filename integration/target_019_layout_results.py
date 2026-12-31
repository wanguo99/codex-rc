"""Verify immutable first and diagnostic layout observations against the B packages."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re

import target_019_layout as probe
from batch import FE, ROOT, require
from evidence import checked_group, context
from scripts.build.common import digest

FIRST = (
    "4d343f74f80fad71e1fab55e084bff373734d84487aa9122907a4f4543c332c9",
    "74864fe3d323cd50c6f113834f0e6cbd352ea2ad8e8741bb157ef40b592a26d6",
)
CONTROL = (
    "c54760d2d1e2cde20d5382084e5a32973cd8a6a978ec0912c6168bf61bbd9665",
    "23f52bc03543e1b1412ab520cfd2771bd1586dda2a8e39b215436f7866992548",
)
CASES = {
    "first-018-motion": (FIRST, probe.ENGINES),
    "first-019-pilot": (FIRST, ("chromium",)),
    "first-019-motion": (FIRST, probe.ENGINES),
    "first-019-timing": (FIRST, probe.ENGINES),
    "first-019-immediate": (FIRST, ("chromium",)),
    "first-019-boundary": (CONTROL, probe.ENGINES),
    "first-019-tab": (CONTROL, ("firefox",)),
    "first-019-late": (CONTROL, probe.ENGINES),
    "events-019-immediate": (CONTROL, ("chromium",)),
}
OUTPUT = ROOT / "docs/acceptance/019/layout.jsonl"


def exact(left, right):
    require(
        json.dumps(left, sort_keys=True, allow_nan=False)
        == json.dumps(right, sort_keys=True, allow_nan=False),
        "Changed layout evidence",
    )


def plain(obj, names):
    require(isinstance(obj, dict) and obj.keys() == set(names.split()), "Unexpected metric fields")
    require(all(type(n) in (float, int) and math.isfinite(n) for n in obj.values()), "Invalid metric")


def navigation(row):
    """Check positions independently from the probe verdicts, including first failures."""
    phase, mode = row["phase"], row["mode"]
    require(phase in ("complete", "keyboard", "noOverlap", "usableTrack", "height90"), "Review new failure")
    exact(row["passed"], phase == "complete")
    exact(row["writes"], [0] * 4)
    exact(row["errors"], 0)
    for name in ("start", "latest", "slider", "banner"):
        box = dict(row[name])
        hits = box.pop("hit")
        plain(box, "x y w h")
        require(len(hits) == 3 and all(type(v) is bool for v in hits), "Invalid hit samples")
    require(type(row["pane"]) is int and row["pane"] >= 90, "Unexpected initial reading pane")
    if not row["passed"]:
        exact(row["reason"], "criterion")
    if phase in ("noOverlap", "usableTrack"):
        require(mode == "motion" and row["candidate"] == "018", "Unexpected layout failure")
        exact(row["checks"], [] if phase == "noOverlap" else ["noOverlap"])
        exact(all(row["latest"]["hit"]), phase != "noOverlap")
        require(phase != "usableTrack" or row["slider"]["h"] == 0, "Wrong collapse")
    else:
        for target in ("start", "latest", "slider"):
            require(row[target]["w"] > 0 and row[target]["h"] >= 40, "Unusable control")
            exact(row[target]["hit"], [True] * 3)
    jumping = row["passed"] and mode in ("tab", "late", "motion", "immediate")
    exact(row["replies"], [[False, 200]] * (1 + jumping))
    if jumping:
        exact([row["preReads"], row["postReads"]], [0, 1])
    if mode in ("limits", "boundary"):
        boundary = mode == "boundary"
        exact(len(row["limits"]), 2 + boundary)
        if phase == "height90":
            exact(row["checks"], ["noOverlap", "usableTrack", "height89"])
        for index, sample in enumerate(row["limits"], 89):
            height = sample.get("cssHeight", index)
            require(type(height) in (float, int) and abs(height - index) <= 0.5, "Rounded height mismatch")
            shown = height >= 90 and phase != "height90"
            expected = dict(pane=index, display=shown, shown=[shown] * 3)
            if boundary:
                expected["cssHeight"] = height
            exact(sample, expected)
    elif mode == "idle":
        require(type(row["idleMs"]) is int and row["idleMs"] >= 2000, "Premature idle")
    elif mode == "late":
        for first, last in [("beforeUnseen", "afterUnseen"), ("away", "afterReply")]:
            require(abs(row[first] - row[last]) <= 1, "Reader moved")
        require(abs(row["beforeResponse"]) <= 1, "Did not follow before latest reply")
    elif phase not in ("noOverlap", "usableTrack"):
        plain(row["drag"], "value measured")
        require(all(abs(v - 50) < 2 for v in row["drag"].values()), "Wrong drag percentage")
        exact([row["capture"], row["loss"]], [1, 1])
        if mode != "immediate":
            point, slider = row["point"], row["slider"]
            plain(point, "value measured expected")
            y = math.floor(slider["y"] + 7 + (slider["h"] - 14) / 4 + 0.5)
            target = (y - slider["y"] - 7) * 100 / (slider["h"] - 14)
            require(
                abs(point["expected"] - target) < 0.006 and all(abs(v - target) < 2 for v in point.values()),
                "Point outside expected range",
            )
            plain(row["arrow"], "value measured")
            require(row["arrow"]["measured"] < row["drag"]["measured"], "Arrow did not seek")
        if phase == "keyboard":
            require(row["engine"] == "firefox" and mode == "motion", "Unexpected focus failure")
            point_checks = ["tap"] if row["touch"] else ["secondaryIgnored", "point"]
            exact(row["checks"], ["noOverlap", "usableTrack", *point_checks, "mouseDrag", "released"])
        if mode == "tab":
            plain(row["second"], "value measured")
            require(all(row["second"][k] < row["arrow"][k] for k in row["second"]), "Tab arrow did not seek")
            exact(row["direct"], dict(active=True, visible=False, output=False))
            exact(row["tab"], dict(active=True, visible=True, output=True))
        if "startEvents" in row:
            names = ["pointerdown", "touchstart", "pointerup", "touchend", "click"]
            exact(row["startEvents"], [[name, True, True, True] for name in names])


def series(label):
    _, number, mode = label.split("-")
    (runner, script), engines = CASES[label]
    matrix = json.loads((ROOT / f"docs/acceptance/{number}/matrix.json").read_bytes())
    proof = matrix["groups"]["B"]
    metadata = dict(
        group="B",
        candidate=number,
        frontend=probe.selected(number)[FE],
        fixture=probe.selected("019")[FE],
        batch=probe.PINS[number][1],
        run=proof["run"],
        web=proof["frontendSha256"],
        runner=runner,
        probe=script,
    )
    exact(matrix["batch"], metadata["batch"])
    suite = [[engine, list(key)] for engine in engines for key in probe.inputs(engine, mode)]
    return metadata, suite


def verify(row, metadata, engine, key):
    for field, value in metadata.items():
        exact(row[field], value)
    require(
        type(row["elapsedMs"]) is int and row["elapsedMs"] > 0 and re.fullmatch("[0-9a-f]{64}", row["log"]),
        "Missing runtime record",
    )
    exact(row["exit"], 0 if row["passed"] else 1)
    raw = {k: v for k, v in row.items() if k not in {*metadata, "elapsedMs", "exit", "log", "series"}}
    fields = set(
        "engine mode width height touch finger passed phase checks errors browser pane start latest slider banner writes replies".split()
    )
    if not row["passed"]:
        fields.add("reason")
    if key[0] in ("boundary", "limits"):
        fields.add("limits")
    elif key[0] == "idle":
        fields.add("idleMs")
    elif key[0] == "late":
        fields.update(
            ["beforeUnseen", "afterUnseen", "beforeResponse", "away", "afterReply", "preReads", "postReads"]
        )
    elif row["phase"] not in ("noOverlap", "usableTrack"):
        fields.update(["drag", "capture", "loss"])
        if key[0] != "immediate":
            fields.update(["point", "arrow"])
        if key[0] == "tab":
            fields.update(["direct", "tab", "second"])
        if row["series"] == "events-019-immediate":
            fields.add("startEvents")
        if row["passed"]:
            fields.update(["preReads", "postReads"])
    require(raw.keys() == fields, "Undeclared measurement")
    # The browser emits exactly one line. Keep its order and reconstruct the digest offline.
    payload = (json.dumps(raw, separators=(",", ":"), allow_nan=False) + "\n").encode()
    exact(sha256(payload).hexdigest(), row["log"])
    exact(probe.read(None, engine, key, [payload], row["exit"]), raw)
    navigation(row)
    return raw


def inspect(records, source=None):
    attempts = set()
    for label in CASES:
        metadata, suite = series(label)
        rows = records[: len(suite)]
        records = records[len(suite) :]
        require(len(rows) == len(suite), "Missing input")
        attempt = rows[0]["attempt"]
        require(
            attempt not in attempts and re.fullmatch("[0-9a-f]{32}", attempt), "Invalid or reused attempt"
        )
        attempts.add(attempt)
        metadata.update(attempt=attempt)
        if source:
            folder = source / label
            exact(json.loads((folder / "inputs.json").read_bytes()), dict(metadata, inputs=suite))
            exact(int((source / (label + ".code")).read_text()), int(any(not row["passed"] for row in rows)))
        for row, (engine, key) in zip(rows, suite, strict=True):
            exact(row["series"], label)
            raw = verify(row, metadata, engine, key)
            if source:
                log = folder / ("-".join(map(str, [engine, *key])) + ".log")
                exact(row["log"], digest(log))
                exact(raw, probe.read(None, engine, key, log.read_bytes().splitlines(), row["exit"]))
    require(not records, "Unaccounted attempt")


def export(source, matrix18, matrix19, destination):
    for number, path in [("018", matrix18), ("019", matrix19)]:
        ctx = context(path.resolve(), probe.selected(number))
        _, proof = checked_group(path.resolve(), ctx, "B")
        public = json.loads((ROOT / f"docs/acceptance/{number}/matrix.json").read_bytes())
        exact(ctx[0]["batch"], public["batch"])
        exact(proof, public["groups"]["B"])
    rows = []
    for label in CASES:
        for line in (source / label / "results.jsonl").read_bytes().splitlines():
            rows.append(dict(series=label, **json.loads(line)))
    inspect(rows, source)
    with destination.open("x") as output:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("source", "matrix18", "matrix19", "destination"):
        cli.add_argument(name, type=Path)
    export(**vars(cli.parse_args()))
