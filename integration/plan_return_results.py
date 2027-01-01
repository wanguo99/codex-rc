"""Verify the exact Python disabled leg and keep its menu return distinct from the default gesture."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, ROOT, require
from message_states import unique
from order_023_seen_results import read
import plan_return as probe
from preflight_probe_report import exact
from receipt_023 import DOC, output
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_results import attempt, summarize

CHILD = "Python disabled"
SUCCESS = "PASS two Chromium devices, 3 synced revisions, no native writes"
FAILURE = "Chromium chat controls failed at " + probe.STAGE
FIELDS = set(
    "start move end cancel swipe plans menus header body heading control selected touches edge overflow x y button summary modeSwitch direct revision reads".split()
)
HISTORY = ROOT / "docs/acceptance/018/service-full-D.json"


def archived(root, base):
    data = read(HISTORY)
    require(all(data[k] == v for k, v in base.items()), "Wrong 018 D history")
    original, repeat = data["results"]["attempts"][probe.NAME]
    expected = []
    for phase in ("Python controls", "Rust controls", CHILD, "Rust disabled"):
        passed = SUCCESS.replace("3 synced", "9 synced") if phase.endswith("controls") else SUCCESS
        expected.extend([phase, passed, "PASS " + phase])
    for name, row, mode in [("expanded-D", original, "initial"), ("gesture-1", repeat, "repeat")]:
        folder = root / name
        path, raw, _ = probe.scripts(base["pins"], "raw")
        require(
            (folder / "lab" / path).read_bytes() == raw
            and all(
                digest(folder / "lab/scripts" / source) == expected
                for source, expected in probe.PYTHON.items()
            ),
            "Historical fixture changed",
        )
        doc = folder / "service.json"
        old = read(doc)
        require(all(old[k] == v for k, v in base.items()) and row["mode"] == mode, "Wrong source")
        [receipt] = [r for r in data["sources"] if r["source"] == digest(doc)]
        require(receipt["mode"] == mode, "Changed history")
        [entry] = old["results"]["attempts"][probe.NAME]
        exact(row, dict(entry, mode=mode), "Changed outcome")
        path = folder / "captures/chat_controls.log"
        require(digest(path) == row["log"], "Wrong phase log")
        parts = [
            s
            for s in path.read_text().splitlines()
            if s.startswith(("Python ", "Rust ", "PASS ", "Chromium "))
        ]
        if mode == "initial":
            require(
                row["exit"] == 1 and parts == expected[:7] + [FAILURE + " TimeoutError line 249 blocked []"],
                "Unexpected first failure",
            )
        else:
            require(
                row["exit"] == 0
                and parts == expected
                and digest(path.with_suffix(".json")) == row["capture"],
                "Wrong repeat",
            )
    return dict(initial=original, repeat=repeat, phase=CHILD, stage=probe.STAGE, waitLine=249)


def counters(line):
    data = json.loads(line, object_pairs_hook=unique)
    require(
        data.keys() == FIELDS and all(type(n) is int and 0 <= n <= 1000 for n in data.values()),
        "Unsafe gesture counters",
    )
    return data


def panel_line(script):
    text = script.decode()
    begin = text.index("async function readPlan(")
    location = text.index("await panel.waitFor({ state: 'detached' })", begin)
    require(location < text.index("async function backFromMenu("), "Not the plan panel")
    return text.count("\n", 0, location) + 1


def facts(text, mode, code, script):
    lines = text.splitlines()
    require(
        code in (0, 1)
        and lines
        and lines[0] == CHILD
        and lines.count(CHILD) == 1
        and not any(s.startswith(("Rust ", "PASS Rust", "Python controls")) for s in lines),
        "Unexpected side",
    )
    prefix = "INT061_TOUCH "
    touch = [counters(s[len(prefix) :]) for s in lines if s.startswith(prefix)]
    split = [s.split()[0] for s in lines if s.startswith("INT061_")]
    failure = [s for s in lines if s.startswith("Chromium chat controls failed at ")]
    passed = [s for s in lines if s.startswith(("PASS Python", "PASS two Chromium devices"))]
    require(
        len(touch) <= 1
        and len(failure) <= 1
        and (mode != "raw" or not split)
        and split == ["INT061_TOUCH", "INT061_DETACHED", "INT061_RETURNED"][: len(split)]
        and bool(touch) == bool(split),
        "Unexpected gesture markers",
    )
    complete = not code
    if complete:
        require(
            not failure
            and passed == [SUCCESS, "PASS " + CHILD]
            and split == ([] if mode == "raw" else ["INT061_TOUCH", "INT061_DETACHED", "INT061_RETURNED"]),
            "Unverified return",
        )
        state = "returned"
    else:
        require(not passed, "Passed phase with nonzero exit")
        state = "other-failure"
        if failure:
            match = re.fullmatch(
                re.escape(FAILURE) + r"(?: timing (\{[^{}]+\}))? TimeoutError line (\d+) blocked \[\]",
                failure[0],
            )
            if match and int(match[2]) == panel_line(script):
                require(split == ([] if mode == "raw" else ["INT061_TOUCH"]), "Contradictory panel failure")
                if mode != "raw":
                    require(match[1] is not None, "Missing timeout hit")
                    later = json.loads(match[1], object_pairs_hook=unique)
                    exact(
                        later,
                        {k: v for k, v in touch[0].items() if k not in ("revision", "reads")},
                        "Different gesture",
                    )
                state = "plan-timeout"
    info = dict(
        state=state,
        waitLine=panel_line(script),
        finalRevision=3 if complete else None,
        nativeWrites=0 if complete else None,
        returned="INT061_RETURNED" in split,
    )
    if not touch:
        return info
    [hit] = touch
    full = (
        hit["x"] == 75
        and hit["touches"] == hit["start"] == hit["end"] == 1
        and hit["move"] > 0
        and not hit["cancel"]
        and hit["body"] == hit["menus"] == 1
        and not any(hit[k] for k in ("selected", "header", "edge", "overflow"))
    )
    same = hit["revision"] == 2 and hit["reads"] == 1
    blocked = (
        full
        and same
        and hit["control"] == 1
        and (hit["summary"] == 1 or hit["button"] == 1)
        and hit["swipe"] == 0
        and hit["plans"] == 1
        and state == "plan-timeout"
    )
    accepted = (
        full
        and same
        and not hit["control"]
        and not hit["summary"]
        and not hit["button"]
        and hit["swipe"] > 0
        and hit["plans"] == 0
        and complete
    )
    info.update(
        hit=hit,
        classification="control-blocked" if blocked else "body-return" if accepted else "undetermined",
    )
    return info


def detail(folder, mode, base, ids):
    pins = base["pins"]
    name, raw, script = probe.scripts(pins, mode)
    lab = folder / "lab"
    require(
        (lab / name).read_bytes() == script and manifest(lab / "frontend/dist")["sha256"] == base["web"],
        "Changed browser fixture",
    )
    for k, h in probe.PYTHON.items():
        require(digest(lab / "scripts" / k) == h, "Different Python input")
    suites = [probe.NAME]
    plan = dict(base, tool=digest(Path(probe.__file__)), suites=suites)
    exact(read(folder / "plan.json"), plan, "Wrong service plan")
    captures = folder / "captures"
    log = folder / "result.log"
    rows, samples = attempt(captures, log, base["binary"], ids, suites, probe.base.INVENTORY)
    result = rows[probe.NAME]
    code = result["exit"]
    record = dict(
        plan, exit=code, log=digest(log), results=summarize(ids, suites, [("initial", rows, samples)])
    )
    exact(read(folder / "service.json"), record, "Unexpected run receipt")
    if code == 0:
        require({r[1] for r in samples[probe.NAME]} == {"python"}, "Wrong service side")
    evidence = facts((captures / "chat_controls.log").read_text(), mode, code, script)
    return dict(
        mode=mode,
        source=digest(folder / "service.json"),
        probe=sha256(script).hexdigest(),
        original=sha256(raw).hexdigest(),
        **result,
        **evidence,
    )


def gather(root, folder):
    pins, ids, target, proof = probe.candidate(root / "matrix")
    base = dict(
        batch=read(root / "matrix/versions.json")["batch"],
        pair="D",
        run=proof["run"],
        pins=pins,
        inventory=probe.base.INVENTORY,
        matrixSource=[pins[BE], pins[FE], digest(target / "backend/build-evidence.json")],
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        runner=probe.base.DRIVER,
    )
    history = archived(root, base)
    trials = [detail(folder / mode, mode, base, ids) for mode in probe.MODES]
    return dict(
        **base,
        history=history,
        phase=CHILD,
        driver=digest(Path(probe.__file__)),
        reader=digest(Path(__file__)),
        selector=sha256(probe.SELECT.encode()).hexdigest(),
        scripts=probe.PYTHON,
        attempts=trials,
    )


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("root", type=Path)
    cli.add_argument("folder", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--private", action="store_true")
    args = cli.parse_args()
    data = gather(args.root, args.folder)
    target = DOC
    if args.private:
        target = args.folder.resolve(strict=True)
        require(
            target.is_relative_to(ROOT / ".local") and not target.stat().st_mode & 0o077,
            "Private workspace required",
        )
    output(target / "plan-return.json", data, args.export or args.private)
    for item in data["attempts"]:
        print(item["mode"], item["exit"], item["state"], item.get("classification"))
    raise SystemExit(int(any(row["exit"] for row in data["attempts"])))
