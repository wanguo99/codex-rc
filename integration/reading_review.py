"""Verify the two independent ABBA samples without replacing the original timing verdict."""

import argparse
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path

from batch import FE, ROOT, git, require
from candidate_controls import NUMBER, fixed
from load_results import timeline
import reading_frames as early
import reading_late
from scripts.build.common import digest

BOOK = ROOT / "docs/acceptance" / NUMBER


def number(x):
    return type(x) in (int, float) and isfinite(x)


def geometry(frame):
    require(type(frame) is list and len(frame) == 4 and all(number(x) for x in frame), "Bad frame")
    distance, height, top, viewport = frame
    require(
        0 < viewport <= height and isclose(height - top - viewport, distance, abs_tol=0.00001),
        "Wrong distance",
    )
    return distance


def sample(observation, mode, reading):
    require(mode in {"before", "after"} and set(observation) == {"atCheck", "frames"}, "Unknown sample")
    at, frames = observation["atCheck"], observation["frames"]
    require(type(frames) is list, "No frame sequence")
    if mode == "before":
        require(
            type(at) is list and len(at) == 5 and type(at[0]) is int and 0 < at[0] <= 320, "Missing capture"
        )
        index = at[0]
        gap = geometry(at[1:])
    else:
        require(number(at), "No distance at the original threshold")
        index = 0
        gap = at
    distances = [geometry(r) for r in frames]
    require(len(distances) == index + 40 and (gap < 4) is reading["followed"], "Changed sample or threshold")
    return dict(atCheck=at, after=frames[index:], before=frames[:index], reading=reading)


def audit(folder, mode, program, matrix):
    folder = folder.absolute()
    require(folder == folder.resolve() and not folder.is_relative_to(ROOT), "Private logs only")
    module = early if mode == "before" else reading_late
    instrument = early.observe if mode == "before" else reading_late.late
    fixture = sha256(instrument(program)).hexdigest()
    recorded = (folder / "observations.jsonl").read_text().splitlines()
    out = []
    for i, (group, raw) in enumerate(zip("ABBA", recorded, strict=True), 1):
        row = json.loads(raw)
        path = folder / str(i) / (group + "-timeline-webkit.log")
        require(
            path == path.resolve()
            and number(row["seconds"])
            and row["seconds"] > 0
            and row["exit"] in (0, 1)
            and row
            == dict(
                attempt=i,
                batch=matrix["batch"],
                run=matrix["groups"][group]["run"],
                group=group,
                job="timeline",
                engine="webkit",
                fixture=fixture,
                log=digest(path),
                tool=digest(Path(module.__file__)),
                seconds=row["seconds"],
                exit=row["exit"],
            ),
            "Unrelated observation",
        )
        lines = path.read_text().splitlines()
        require(
            len(lines) == 8 and [j for j, line in enumerate(lines) if line.startswith("DISTANCE ")] == [1, 5],
            "Wrong observation order",
        )
        rows = [json.loads(line) for j, line in enumerate(lines) if j not in (1, 5)]
        result = timeline(rows, "webkit", missed_desktop=bool(row["exit"]))
        for key, offset in [("desktop", 1), ("mobile", 5)]:
            row[key] = sample(json.loads(lines[offset][9:]), mode, result[key]["reading"])
        out.append(row)
    return out


def run(before, after):
    pins, matrix = fixed(NUMBER)
    raw = git(ROOT, "show", pins[FE] + ":rust-frontend/" + early.TEST)
    path = BOOK / "load.json"
    data = json.loads(path.read_bytes())
    require(
        data["batch"] == matrix["batch"]
        and data["web"] == {g: matrix["groups"][g]["frontendSha256"] for g in "AB"},
        "Wrong reference",
    )
    original = {}
    for phase in ("first", "retest"):
        check = data[phase]["A-timeline-webkit"]
        require(
            check["exit"] == 1
            and check["fixture"] == early.DRIVER
            and check["result"]["desktop"]["reading"]["followed"] is False
            and check["result"]["mobile"]["reading"]["followed"] is True,
            "Wrong initial finding",
        )
        original[phase] = check["log"]
    return dict(
        batch=data["batch"],
        load=digest(path),
        original=original,
        fixture=early.DRIVER,
        before=audit(before, "before", raw, matrix),
        after=audit(after, "after", raw, matrix),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after", "output"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    report = run(a.before, a.after)
    with a.output.open("x") as f:
        print(json.dumps(report, sort_keys=True, separators=(",", ":")), file=f)
