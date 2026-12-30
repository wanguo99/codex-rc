"""Prove both WSS service sides and the browser scenarios for a frozen Web pair."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from batch import BE, ROOT, read_pins
from candidate_series import CANDIDATES, candidate_number, joint_sources
from evidence import context, checked_group
from prepare_matrix import git
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require
from service_lab import (
    ADAPTERS,
    BASE07,
    BASE08,
    CHANNELS,
    REFRESH_DIGEST,
    REFRESH_PROOF,
    REGRESSION,
    REVIEWED,
    adapter,
    package_info,
    select_engine,
    selection,
    suite_names,
)
from service_results import attempt, routes, service_catalog, summarize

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
# The 17 native drivers, two browser launchers and regression runner were identical
# across all three revisions. Only 006 lacked matching A/B executable builds.
DRIVERS_SHA = "63cf8b3c8c893d785335abda5e09d880459d35c8bc098c290bf5850b8948eee7"
VERSIONS = {
    BASE07: "348819eb0a64d993607045ce822bea383b4489cbd2c36edfcb822b77eb6237a4",
    BASE08: "7602e70a7dd2149618a197e5f8a2790a9405abb5701885386b9ea8c0ec209e10",
}


def review(matrix, pins):
    candidate = None
    if pins[BE] == BASE08 and pins != read_pins(ROOT / "integration/batches/007.json"):
        # The same Rust commit also appears in two Web-only increments. Neither
        # can prove a complete C/D comparison. Keep 007 on its original digest.
        from observations import inputs_for

        candidate = candidate_number(pins)
        require(candidate == "010", "Review new channel sources")
        receipt, _ = inputs_for(ROOT / "docs/acceptance" / candidate, pins)
        require(
            receipt["batch"] == CANDIDATES[candidate][0]
            and set(receipt["groups"]) == set("ABCD")
            and digest(matrix / "versions.json") == receipt["versions"],
            "Different channel candidate",
        )
    elif pins[BE] != REVIEWED:
        require(digest(matrix / "versions.json") == VERSIONS.get(pins[BE]), "Review WebSocket matrix")
    files = ["test_rust_" + name + ".py" for name in CASES]
    files += ["rust_regression.py", *(file for file, _ in CHANNELS.values())]
    rows = ""
    for file in sorted(files):
        source = git(ROOT, "show", pins[BE] + ":scripts/" + file)
        rows += file + " " + sha256(source).hexdigest() + "\n"
    require(sha256(rows.encode()).hexdigest() == DRIVERS_SHA, "Review WebSocket harness")
    return candidate


def reference(matrix, src, pins, group, proof):
    if pins[BE] == BASE07:
        # 006 uses the selected build's Web on both sides. Python is main source.
        return dict(reference="python-source", referenceWeb=proof["run"], referenceWebGroup=group)
    ref = {"C": "A", "D": "B"}[group]
    _, other = checked_group(matrix, src, ref)
    require(proof["frontendSha256"] == other["frontendSha256"], "Pair used different Web assets")
    return dict(reference=ref, referenceWeb=other["run"])


def check_service(receipt, pins):
    require(
        receipt["inventory"] == service_catalog(pins)
        and receipt["attempted"] == len(receipt["attempts"]) == 234
        and receipt["attempts"].keys() == set(suite_names(pins)),
        "Need the complete service receipt and its original inventory",
    )
    for name in CASES:
        attempts = receipt["attempts"][name]
        require(
            attempts
            and attempts[0]["mode"] == "initial"
            and bool(attempts[0]["exit"]) == (name in receipt["initialFailures"])
            and bool(attempts[-1]["exit"]) == (name in receipt["remainingFailures"]),
            "Changed service failure history",
        )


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


def transcript(name, path, record):
    require(type(record["exit"]) is int and record["log"] == digest(path), "Different service transcript")
    row = dict(log=record["log"], exit=record["exit"])
    if row["exit"]:
        row.update(paired_cases(name, path.read_text(), interrupted=True))
    else:
        row["cases"] = paired_cases(name, path.read_text())
    return row


def fresh_copies(matrix, folders):
    """007 C and 010 C have identical executable bytes. Reject older captures, too."""
    freeze = (matrix / ".local/matrix/freeze.json").stat().st_mtime_ns
    require(len({p.resolve() for p in folders}) == len(folders), "Repeated candidate directory")
    for folder in folders:
        paths = [folder / "result.log", *(folder / "captures").iterdir()]
        require(
            all(
                p.resolve() == p.absolute() and p.is_file() and p.stat().st_mtime_ns >= freeze for p in paths
            ),
            "Linked or pre-freeze candidate evidence",
        )


def candidate_inputs(folder, pins, proof, names, adapted, info):
    """Verify the staged scripts, including the original two-source packaging exceptions."""
    lab = folder.parent / "lab"
    require(
        manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"]
        and digest(lab / REFRESH_PROOF) == REFRESH_DIGEST,
        "Different channel inputs",
    )
    files = {"rust_regression.py", *(file for file, _ in CHANNELS.values())}
    files.update("test_rust_" + name + ".py" for name in names)
    changes = {ADAPTERS[name][0]: name for name in set(names) & ADAPTERS.keys()}
    for file in files | changes.keys():
        expected = git(ROOT, "show", pins[BE] + ":scripts/" + file)
        if adapted and file in changes:
            expected = adapter(changes[file], expected, info)
        require((lab / "scripts" / file).read_bytes() == expected, "Different channel driver")


def candidate_logs(a, pins, proof, target, receipt):
    """Reconstruct the complete ledger, including all unadapted failures, from this run."""
    ids, suites = routes(pins), suite_names(pins)
    info = package_info(target, pins, proof, a.group)
    parts = {
        frozenset(selection(pins, k, None, False)) for k in ("first", "socket", "containers", "remaining")
    }
    records = []
    for mode, folders in (("initial", a.logs), ("repeat", a.repeat_logs), ("adapted", a.adapted_logs)):
        for folder in folders:
            require(folder.name == "captures", "Expected original capture directory")
            rows, facts = attempt(
                folder,
                folder.parent / "result.log",
                proof["binarySha256"],
                ids,
                suites,
                service_catalog(pins),
            )
            if mode == "initial":
                require(frozenset(rows) in parts, "Different first service set")
                parts.remove(frozenset(rows))
            else:
                require(len(rows) == 1, "Repeat failed services separately")
            if mode == "adapted":
                require(rows.keys() <= {"package_info", "platform_package"}, "Unexpected adapter")
            candidate_inputs(folder, pins, proof, rows, mode == "adapted", info)
            records.append((mode, rows, facts))
    rebuilt = summarize(ids, suites, records)
    require(
        not parts and receipt["excluded"] == ["soak"] and all(receipt[k] == v for k, v in rebuilt.items()),
        "Different candidate service ledger",
    )
    for name in rebuilt["initialFailures"]:
        history = rebuilt["attempts"][name]
        require(
            len(history) > 1 and history[1]["mode"] == "repeat" and all(row["exit"] for row in history[:-1]),
            "Missing native service repeat or retry after success",
        )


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
        results[name] = transcript(name, paths[0], attempts[0])
    return results


def repeats(suite, folders):
    """Match retries to their service ledger in order. Never replace the first failure."""
    results = {}
    for name in CASES:
        first, *later = suite["attempts"][name]
        paths = [d / (name + ".log") for d in folders if (d / (name + ".log")).is_file()]
        require(len(later) == len(paths), "Missing or extra WebSocket retry logs")
        if later:
            require(first["exit"] and all(r["mode"] == "repeat" for r in later), "Unexpected retry")
            results[name] = [transcript(name, path, r) for path, r in zip(paths, later, strict=True)]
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
    actual, _ = attempt(
        folder / "captures", folder / "result.log", proof["binarySha256"], ids, tests, service_catalog(pins)
    )
    require(set(actual) == set(tests), "Missing browser suite")
    dist = folder / "lab" / "frontend" / "dist"
    require(manifest(dist)["sha256"] == proof["frontendSha256"], "Web inputs changed")
    if pins[BE] in VERSIONS:
        require(digest(folder / "lab" / REFRESH_PROOF) == REFRESH_DIGEST, "Different reference inventory")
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


def check_engines(data, firefox_repeat, webkit_repeat):
    """A diagnostic with a different input cannot replace either engine's native retry."""
    for engine, repeated in (("firefox", firefox_repeat), ("webkit", webkit_repeat)):
        first = data.get(engine, {})
        require(first.keys() == CHANNELS.keys(), "Missing initial browser pair")
        require(bool(first["terminal_browser"]["exit"]) == bool(repeated), "Wrong terminal repeat")


def report(a):
    pins = read_pins(a.pins)
    matrix = a.matrix.resolve(strict=True)
    candidate = review(matrix, pins)
    src = joint_sources(candidate, matrix)[2] if candidate else context(matrix, pins)
    target, p = checked_group(matrix, src, a.group)
    ref = reference(matrix, src, pins, a.group, p)
    receipt = json.loads(a.service.read_bytes())
    check_service(receipt, pins)
    paths = [*a.logs, *a.repeat_logs]
    require(len({d.resolve() for d in paths}) == len(paths), "Repeated service log directory")
    if candidate:
        browsers = [a.firefox, a.webkit, a.firefox_repeat, a.paste, a.webkit_repeat, *a.webkit_close]
        require(
            all(digest(d / "lab/scripts/rust_regression.py") == REGRESSION for d in browsers if d),
            "Different browser regression runner",
        )
        fresh_copies(
            matrix,
            [d.parent for d in paths + a.adapted_logs] + [d for d in browsers if d],
        )
        candidate_logs(a, pins, p, target, receipt)
    else:
        require(not a.adapted_logs and not a.firefox_repeat, "Candidate options need an approved batch")
    original = base(receipt, a.logs, p, a.group, src[0]["batch"])
    later = repeats(receipt, a.repeat_logs)
    data = dict(
        batch=src[0]["batch"],
        group=a.group,
        **ref,
        python=pins["main"],
        rust=pins[BE],
        controller=src[0]["framework"],
        run=p["run"],
        service=digest(a.service),
        web=p["frontendSha256"],
        binary=p["binarySha256"],
        original=original,
        extra={},
    )
    if later:
        data["repeats"] = later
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
    if candidate:
        check_engines(data["extra"], a.firefox_repeat, a.webkit_repeat)
        if a.firefox_repeat:
            data["extraRepeats"] = {
                "firefox": extra(a.firefox_repeat, "firefox", False, pins, p, ids, repeat=True)
            }
    with a.output.open("x") as f:
        print(json.dumps(data, indent=2, sort_keys=True), file=f)
    print(
        a.group,
        ref["reference"],
        len(original),
        "suites",
        sum(len(r.get("cases", [])) for r in original.values()),
        "paired cases",
    )
    for key, items in data["extra"].items():
        print(key, {k: row["exit"] for k, row in items.items()})
    for key, items in data.get("extraRepeats", {}).items():
        print(key + "-repeat", {k: row["exit"] for k, row in items.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("pins", "matrix", "service", "output"):
        parser.add_argument(k, type=Path)
    parser.add_argument("--group", choices=("C", "D"), required=True)
    parser.add_argument("--logs", type=Path, nargs="+", required=True)
    parser.add_argument(
        "--repeat-logs", type=Path, nargs="+", default=[], help="Retry captures in ledger order"
    )
    parser.add_argument(
        "--adapted-logs", type=Path, nargs="+", default=[], help="Candidate packaging checks only"
    )
    parser.add_argument("--webkit-close", type=Path, action="append", default=[])
    for k in ("firefox", "webkit", "paste", "webkit-repeat", "firefox-repeat"):
        parser.add_argument("--" + k, type=Path)
    report(parser.parse_args())
