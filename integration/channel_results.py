"""Prove both WSS service sides and the browser scenarios for a frozen Web pair."""

import argparse
import json
from pathlib import Path

from batch import BE, ROOT, read_pins
from evidence import context, checked_group
from prepare_matrix import git
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require
from service_lab import CHANNELS, REVIEWED, select_engine
from service_results import attempt, routes

CASES = {
    "workspace_frames": "capacity churn invalid lifetime limits restore valid",
    "workspace_presence": "browser layouts mutes visibility",
    "workspace_events": "feed lifecycle",
    "live_scope": "scope pending abrupt",
    "live_projection": "activity bounds collaboration detach isolated redaction retry",
    "live_delta": "append burst metadata rewrite snapshots",
    "live_negotiation": "cleared renewed simultaneous",
    "live_predecessors": "devices missing pressure progress reattach windows",
    "live_reconnect": "reconnect",
    "live_shutdown": "shutdown",
    "terminal": "disabled enabled",
    "terminal_slots": "eof multi replacement",
    "terminal_input": "input_frames managed retire stable transient",
    "terminal_observations": "overlapping",
    "terminal_poll": "observe one_shot",
    "terminal_transport": "transport",
    "terminal_browser": "inspect mobile panes paste replacement",
}
SHORT = {"live_scope", "live_projection", "live_delta", "live_negotiation", "live_predecessors"}


def paired_cases(name, raw, *, interrupted=False):
    expected = set(CASES[name].split())
    sides = {label: set() for label in ("Python", "Rust")}
    action = None
    for line in raw.splitlines():
        if name == "live_shutdown" and line.startswith("PASS "):
            _, label, summary = line.split(" ", 2)
            require(summary == "two live devices, shared history, clean exit", "Unknown shutdown")
            action = (label, "shutdown")
            line = "PASS " + label + " shutdown"
        if line.startswith(("Python ", "Rust ")):
            label, case = line.split(" ", 1)
            require(action is None and case in expected, "Mismatched service case")
            action = label, case
        elif line.startswith("PASS "):
            require(action is not None, "Unbound result")
            label, case = action
            require(
                label in sides and case in expected and case not in sides[label],
                "Duplicate or unknown result",
            )
            want = case if name in SHORT else label + " " + case
            require(line == "PASS " + want, "Different service or case")
            sides[label].add(case)
            action = None
    if interrupted:
        return dict(
            beforeFailure={side: sorted(values) for side, values in sides.items()},
            lastStarted=list(action) if action else [],
        )
    require(action is None and all(s == expected for s in sides.values()), "Incomplete service comparison")
    return sorted(expected)


def base(suite, folders, proof, group, batch):
    require(
        suite["group"] == group
        and suite["run"] == proof["run"]
        and suite["batch"] == batch
        and suite["binarySha256"] == proof["binarySha256"],
        "Different candidate receipt",
    )
    results = {}
    for name in CASES:
        attempts = suite["attempts"][name]
        paths = [d / (name + ".log") for d in folders if (d / (name + ".log")).is_file()]
        require(len(paths) == 1, "Choose original suite logs")
        path = paths[0]
        first = attempts[0]
        require(first["log"] == digest(path), "Different service transcript")
        row = dict(log=first["log"], exit=first["exit"])
        if not first["exit"]:
            row["cases"] = paired_cases(name, path.read_text())
        results[name] = row
    return results


def close_status(raw):
    """Retain the original clean close result, even when all postconditions held."""
    side = None
    results = {}
    for line in raw.splitlines():
        if line in {"Python replacement", "Rust replacement"}:
            side = line.split()[0]
        elif line.startswith("INT replacement "):
            _, _, clean, errors, observed = line.split()
            require(
                side
                and side not in results
                and errors.isdecimal()
                and observed == "1"
                and clean == ("0" if int(errors) else "1"),
                "Unexpected close result",
            )
            results[side] = dict(clean=bool(int(clean)), errors=int(errors), closed=True)
        elif line.startswith("PASS "):
            side = None
    require(set(results) == {"Python", "Rust"}, "Missing terminal closure")
    return results


def extra(folder, engine, synthetic, pins, proof, ids, repeat=False, trace=False):
    tests = ["terminal_browser"] if synthetic or repeat or trace else list(CHANNELS)
    actual, _ = attempt(folder / "captures", folder / "result.log", proof["binarySha256"], ids, tests)
    require(set(actual) == set(tests), "Missing browser suite")
    dist = folder / "lab" / "frontend" / "dist"
    require(manifest(dist)["sha256"] == proof["frontendSha256"], "Web inputs changed")
    for name, row in actual.items():
        js = CHANNELS[name][0]
        launcher = folder / "lab" / "scripts" / js
        script = "scripts/test_rust_" + name + ".py"
        source = git(ROOT, "show", pins[BE] + ":scripts/" + js)
        require(
            launcher.read_bytes() == select_engine(name, source, engine, synthetic, trace)
            and (folder / "lab" / script).read_bytes() == git(ROOT, "show", pins[BE] + ":" + script),
            "Test inputs changed",
        )
        row["script"] = digest(launcher)
        raw = (folder / "captures" / (name + ".log")).read_text()
        if not row["exit"]:
            row["cases"] = paired_cases(name, raw)
            if trace:
                row["closeStatus"] = close_status(raw)
        else:
            row.update(paired_cases(name, raw, interrupted=True))
    return actual


def report(a):
    pins = read_pins(a.pins)
    require(pins[BE] == REVIEWED, "Review WebSocket harness")
    matrix = a.matrix.resolve(strict=True)
    src = context(matrix, pins)
    ref = {"C": "A", "D": "B"}[a.group]
    _, p = checked_group(matrix, src, a.group)
    _, q = checked_group(matrix, src, ref)
    require(p["frontendSha256"] == q["frontendSha256"], "Pair used different Web assets")
    receipt = json.loads(a.service.read_bytes())
    original = base(receipt, a.logs, p, a.group, src[0]["batch"])
    data = dict(
        batch=src[0]["batch"],
        group=a.group,
        reference=ref,
        python=pins["main"],
        rust=pins[BE],
        controller=src[0]["framework"],
        run=p["run"],
        referenceWeb=q["run"],
        service=digest(a.service),
        web=p["frontendSha256"],
        binary=p["binarySha256"],
        original=original,
        extra={},
    )
    ids = routes(pins)
    for key, folder in (
        ("firefox", a.firefox),
        ("webkit", a.webkit),
        ("firefox-synthetic-paste", a.paste),
        ("webkit-repeat", a.webkit_repeat),
    ):
        if folder:
            data["extra"][key] = extra(
                folder,
                key.split("-")[0],
                key.endswith("paste"),
                pins,
                p,
                ids,
                key.endswith("repeat"),
            )
    require(len({p.resolve() for p in a.webkit_close}) == len(a.webkit_close), "Repeated close log")
    for index, folder in enumerate(a.webkit_close, 1):
        data["extra"][f"webkit-close-{index}"] = extra(folder, "webkit", False, pins, p, ids, trace=True)
    if a.paste:
        require(
            a.firefox and data["extra"]["firefox"]["terminal_browser"]["exit"],
            "Paste needs the original failure",
        )
    if a.webkit_repeat or a.webkit_close:
        require(
            a.webkit and data["extra"]["webkit"]["terminal_browser"]["exit"],
            "Repeat needs the original failure",
        )
    with a.output.open("x") as f:
        print(json.dumps(data, indent=2, sort_keys=True), file=f)
    print(
        a.group,
        ref,
        len(original),
        "suites",
        sum(len(r.get("cases", [])) for r in original.values()),
        "paired cases",
    )
    for key, items in data["extra"].items():
        print(key, {k: row["exit"] for k, row in items.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("pins", "matrix", "service", "output"):
        parser.add_argument(k, type=Path)
    parser.add_argument("--group", choices=("C", "D"), required=True)
    parser.add_argument("--logs", type=Path, nargs="+", required=True)
    parser.add_argument("--webkit-close", type=Path, action="append", default=[])
    for k in ("firefox", "webkit", "paste", "webkit-repeat"):
        parser.add_argument("--" + k, type=Path)
    report(parser.parse_args())
