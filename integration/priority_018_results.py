"""Recheck P1 product evidence for one 018 attempt. Keep historical controls and retries separate."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import re

from batch import require, read_pins
from evidence import checked_group, context
from message_states import unique
import priority_018 as main
import priority_018_controls as controls
import priority_018_order as order
import replay_evidence
import replay_trace
import rollup
from scripts.build.common import digest

WRITES = {"H069", "H092", "H096"}
FOCUS = WRITES | {"H042", "H068", "H070", "H074", "H086", "H088", "H091"}
LEGACY = "early-end"
EARLY_IDS = (
    "W19-772.proposal",
    "W19-773.revision",
    "W19-349.report",
    "W19-356.earlyEnd.gap",
    "FE3.account.scope",
)
SCOPE = {"delivery-scope-binding": "W15-110", "delivery-scope-epoch": "W17-123"}
ISSUES = {**main.ISSUES, LEGACY: "INT-001", "clients": None, **dict.fromkeys(SCOPE, "INT-004")}


def transport(events):
    """Join on the browser's serial and device, including failures after headers."""
    active = {}
    by_route = {}
    frames = Counter()
    signals = []
    affected = {(e[1], e[3]) for e in events if e[2] == "failed" or (e[2] == "response" and e[4] >= 400)}
    for t, device, event, *fields in events:
        if event in {"framesent", "framereceived"}:
            frames[event] += 1
        if event in {"console", "pageerror", "socketerror", "crash"} or (
            event in {"request", "response", "failed"} and (device, fields[0]) in affected
        ):
            signals.append([t, device, event, *fields])
        if event not in {"request", "failed", "response"}:
            continue
        key = (device, fields[0])
        if event == "request" and fields[1] in FOCUS:
            active[key] = [t, device, fields[0], fields[1], None, None]
        elif key in active:
            if event == "response":
                active[key][4] = fields[1]
            else:
                active[key][5] = t
    for _, _, _, route, status, failed in active.values():
        outcome = str(status) if status is not None else "pending"
        if failed is not None:
            outcome = outcome + "-failed" if status else "failed"
        by_route.setdefault(route, Counter())[outcome] += 1
    return dict(
        http=by_route, writes=[x for x in active.values() if x[3] in WRITES], frames=frames, signals=signals
    )


def automatic(checks, reverse):
    """Only export the count and cancellation flag from the reviewed synthetic assertion."""
    probe = [x["scope"] for x in checks if x["id"] == "FE6.parallel.probe"]
    if not probe:
        return {}
    first, second = ("beta", "alpha") if reverse else ("alpha", "beta")
    pattern = (
        rf"{second} 自动 H068 次数 ([0-9]{{1,4}})，H069 后 {first} 取消 (true|false)，"
        rf"保留 {first} 未决与 {second} 新草稿，两端各发一条合成消息"
    )
    match = re.fullmatch(pattern, probe[0])
    require(len(probe) == 1 and match, "Unexpected receipt diagnostic")
    return dict(held=first, secondAuto=int(match[1]), heldAborted=match[2] == "true")


def timing(base, events, diagnostic):
    """Keep the request and socket order needed to review the first failures."""
    if base == "timeout":
        writes = [e[0] for e in events if e[2] == "request" and e[4] == "H096"]
        details = [e[0] for e in events if e[2] == "request" and e[4] == "H088"]
        if len(writes) == 7 and details and details[-1] >= writes[-1]:
            return {"lastMessageToDetailMs": details[-1] - writes[-1]}
    if not diagnostic:
        return {}
    routes = {
        "clients": {"H015", "H091", "H092"},
        "coalesced": {"H070", "H091", "H092"},
        "report": {"H020", "H027", "H028", "H086", "H088", "H096"},
    }.get(base)
    if not routes:
        return {}
    ids = {(e[1], e[3]) for e in events if e[2] == "request" and e[4] in routes}
    return {
        "sequence": [
            e
            for e in events
            if e[2] in {"socket", "close"}
            or e[2] in {"request", "response", "failed"}
            and (e[1], e[3]) in ids
        ]
    }


def additional(case, view, raw, result):
    """A summary remains incomplete if the operation counts or device evidence are wrong."""
    base = controls.ORIGINAL.get(case, case)
    actual = {(x["input"], x["viewport"]["width"], x["viewport"]["height"]) for x in raw["checks"]}
    expected = {("touch", 390, 844)} if view == "touch" else {("mouse", 1360, 840)}
    if base in {"clients", "pending-dismissal", "coalesced"}:
        expected.add(("mouse", 1360, 840))
    if actual != expected:
        return False
    writes = result["writes"]
    if any(code is None or failed is not None for _, _, _, _, code, failed in writes):
        return False
    responses = [x[4] for x in writes]
    paths = [x[3] for x in writes]
    if base in {"clients", "pending-dismissal", "coalesced"}:
        codes = {
            "clients": [200, 200, 409, 200],
            "pending-dismissal": [409, 200, 200, 200],
            "coalesced": [200, 200],
        }[base]
        return responses == codes and paths == ["H092"] * len(codes)
    if base in {"receipts", main.DISTINCT}:
        return (
            paths == ["H096", "H096", "H069"]
            and all(200 <= code < 300 for code in responses)
            and result.get("secondAuto", 0) >= 1
            and result.get("heldAborted") is False
        )
    count = {
        "report": 6,
        "timeout": 7,
        "detached": 0,
        "task-views-start": 1,
        "task-views-steer": 1,
        **dict.fromkeys(SCOPE, 2),
        LEGACY: 4,
    }[base]
    return paths == ["H096"] * count and all(200 <= code < 300 for code in responses)


def expand(folder, row):
    case = row["case"]
    base = order.BASE.get(case, controls.ORIGINAL.get(case, case))
    row["issue"] = ISSUES[base]
    name = folder / "private" / "-".join(rollup.identity(row))
    raw = {}
    if row.get("raw"):
        path = name.with_suffix(".out")
        require(digest(path) == row["raw"], "Report changed during export")
        content = path.read_bytes()
        if content:
            try:
                raw = json.loads(content, object_pairs_hook=unique)
            except json.JSONDecodeError:
                require(row["state"] != "passed", "Unreadable successful report")
    if "trace" in row:
        trace = name.with_suffix(".trace")
        require(digest(trace) == row["trace"], "Trace changed during export")
        events = replay_trace.check(json.loads(trace.read_bytes()), successful=row["state"] == "passed")
        row.update(transport(events))
        row.update(timing(base, events, row["state"] != "passed" or row.get("profile") == "order"))
    if base in {"receipts", main.DISTINCT}:
        row.update(automatic(raw.get("checks", []), case.startswith("hold-beta-")))
    diagnostic = row.get("profile") == "order"
    if diagnostic:
        expected = controls.expect("hold-detail") if case == "detail-joined" else main.expected()[base]
    elif case == LEGACY:
        expected = EARLY_IDS
    elif case in SCOPE:
        expected = (SCOPE[case], "FE11.delivery.serial", "FE3.account.scope", "FE11.delivery.native")
    elif case in controls.ORIGINAL:
        expected = controls.expect(case)
    else:
        expected = main.expected()[case]
    if row["state"] == "passed":
        checks_ok = order.check_ids(case, row["checks"]) if diagnostic else tuple(row["checks"]) == expected
        require(case != LEGACY and row.get("trace") and checks_ok, "Unconfirmed verdict")
        row["verified"] = additional(base, row["view"], raw, row)
    else:
        row["verified"] = False
        completed = Counter(row.get("checks", []))
        missing = []
        for tag in expected:
            if completed[tag]:
                completed[tag] -= 1
            else:
                missing.append(tag)
        row["unconfirmed"] = missing
    return row


def validate_inputs(group, profile, rows, tools):
    cases = {
        "full": list(main.ISSUES),
        "controls": [x for x in controls.ORIGINAL if group == "A" or x != "early-current"],
        "legacy": [LEGACY],
        "scope": list(SCOPE),
    }
    inputs = [rollup.identity(r) for r in rows]
    names = {case for _, case, _, _ in inputs} - {"clients"}
    require(group == "A" or not names & {LEGACY, "early-current"}, "Wrong legacy input")
    if profile in {"repeat", "order"}:
        allowed = [order.BASE] if profile == "order" else cases.values()
        require(
            {g for g, _, _, _ in inputs} == {group}
            and (names or profile == "order")
            and any(names <= set(keys) for keys in allowed)
            and {(e, v) for _, c, e, v in inputs if c == "clients"} == {(e, v) for _, _, e, v in inputs},
            "Unexpected repeat",
        )
    else:
        engines = main.paired.ENGINES if profile == "full" else ["chromium"]
        grid = list(product([group], ["clients", *cases[profile]], engines, ("desktop", "touch")))
        require(inputs == grid, "Missing, reordered or mixed inputs")
    for driver, required in [(main, main.ISSUES), (controls, controls.ORIGINAL)]:
        path = Path(driver.__file__)
        if path.name in tools or names & required.keys():
            require(tools.get(path.name) == digest(path), "Missing or changed driver proof")
    order_path = Path(order.__file__)
    require((order_path.name in tools) == (profile == "order"), "Diagnostic driver mismatch")
    if profile == "order":
        require(tools[order_path.name] == digest(order_path), "Changed diagnostic driver")


def export(matrix, folder, group, profile):
    require(digest(main.PINS) == main.PINS_SHA, "Wrong 018 pins")
    pins = read_pins(main.PINS)
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, group)
    proofs = {group: (proof, rollup.tls_files(target / "frontend/dist"))}
    record, rows = replay_evidence.collect(folder, pins, source, proofs)
    validate_inputs(group, profile, rows, record["tools"])
    for row in rows:
        row.update(batch=record["batch"], run=proof["run"], profile=profile)
        expand(folder, row)
    record.update(
        group=group,
        profile=profile,
        pins=pins,
        candidate={k: proof[k] for k in replay_evidence.PROOF},
        status=Counter(r["state"] for r in rows),
        verified=sum(r["verified"] for r in rows),
    )
    return record, rows


def cli():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "folder", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--group", choices=("A", "C"), required=True)
    parser.add_argument(
        "--profile", choices=("full", "legacy", "controls", "scope", "repeat", "order"), required=True
    )
    args = parser.parse_args()
    record, rows = export(args.matrix.resolve(strict=True), args.folder, args.group, args.profile)
    text = "".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in rows)
    with args.output.open("x") as out:
        out.write(text)
    print(json.dumps(record, sort_keys=True, indent=2))
    return int(record["verified"] != len(rows) or record["state"] != "finished")


if __name__ == "__main__":
    raise SystemExit(cli())
