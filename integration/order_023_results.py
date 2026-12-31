"""Check 023 trace order by request identity and keep page reads apart from independent probes."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from batch import ROOT, read_pins, require
from message_states import unique
import order_022 as previous
import order_023 as driver
from preflight_probe_report import exact
import replay
import replay_evidence
import replay_trace
from scripts.build.common import digest
import waits_022_results as console
import waits_023_results as pilot

CHECKS = {
    "clients": pilot.CHECKS["clients"],
    "ranks-confirm": (
        "FE4.rank.open FE4.rank.open W09-243 W09-242 W09-254 W09-248 W09-245 W09-239 W09-127 "
        "INT.ranks.box.2.2.2.0 INT.ranks.revision.1-1.1-1.3-2.3-2.1 INT.ranks.last.200.0213.0213.0213 "
        "INT.ranks.confirmed FE3.account.scope FE3.account.scope"
    ).split(),
    "ranks-seen": "FE4.rank.open W09-221 W09-252 W09-105 W09-215 W09-103 FE3.account.scope".split(),
}


def writes(case, events):
    """Validate the interleaved PATCH calls, including deliberate browser-visible drops."""
    rows = []
    for index, event in enumerate(replay_trace.check(events)):
        if event[2] != "request" or event[4] not in ("H114", "H074"):
            continue
        outcome = [
            (i, e) for i, e in enumerate(events) if e[2] in ("failed", "response") and e[3] == event[3]
        ]
        require(len(outcome) == 1, "Missing or ambiguous write result")
        end, reply = outcome[0]
        status = reply[4] if reply[2] == "response" else "failed"
        rows.append((index, end, event, reply, status))
    sequence = [(e[1], e[4], s) for _, _, e, _, s in rows]
    if case == "ranks-confirm":
        require(
            sequence == [(1, "H114", 200), (1, "H114", 409), (2, "H114", 200), (1, "H114", "failed")],
            "Wrong ordering writes",
        )
        require(
            rows[0][1] < rows[1][0] < rows[2][0] < rows[2][1] < rows[1][1] < rows[3][0],
            "No competing device write",
        )
    else:
        require(
            case == "ranks-seen"
            and sequence
            == [
                (1, "H114", 200),
                (1, "H074", 200),
                (1, "H074", 200),
                (1, "H114", 200),
                (1, "H074", "failed"),
            ],
            "Wrong seen or order writes",
        )
        require(all(a[1] < b[0] for a, b in zip(rows, rows[1:])), "Order and read acknowledgement overlapped")
    return [[e[0], e[1], e[3], e[4], r[0], s] for _, _, e, r, s in rows]


def read_row(folder, row):
    label = "-".join(row[k] for k in replay.FIELDS)
    name = folder / "private" / label
    err = name.with_suffix(".err")
    case = row["case"]
    result = dict(input=label, status=row["state"])
    if err.is_file():
        clues = replay.diagnostics(err.read_bytes())
        if "clues" in row:
            exact({k: row[k] for k in clues}, clues, "Changed exit observations")
    if row["state"] != "passed":
        return result
    require(
        row["checks"] == CHECKS[case]
        and row["exit"] == row["nodeExit"] == 0
        and row["nodeOutput"]
        and not row["clues"]
        and err.is_file(),
        "Missing or failed steps",
    )
    events = json.loads(name.with_suffix(".trace").read_bytes())
    raw = name.with_suffix(".out").read_bytes()
    result.update(previous.summary(row, events), console=console.timing(events))
    if case == "clients":
        result.update(pilot.report_fields("normal", raw))
        return result
    devices = [
        [c["input"], c["viewport"]["width"], c["viewport"]["height"]]
        for c in json.loads(raw)["checks"]
        if c["id"] == "FE3.account.scope"
    ]
    require(devices == [["touch", 390, 844]] * (2 if case == "ranks-confirm" else 1), "Wrong touch input")
    result.update(scopeChecks=devices, writes=writes(case, events))
    if case == "ranks-seen":
        final = result["writes"][-1][2]
        end = next(i for i, e in enumerate(events) if e[2:] == ["failed", final])
        reads = [e for e in events[end + 1 :] if e[1:3] == [1, "request"] and e[4] == "H073"]
        require(len(reads) == 1, "Missing or repeated read after lost preference reply")
        seen = reads[0]
        responses = [e for e in events[end + 1 :] if e[2] in ("response", "failed") and e[3] == seen[3]]
        require(
            len(responses) == 1 and responses[0][2:] == ["response", seen[3], 200], "Wrong preference read"
        )
        result["tail"] = [events[end], seen, *responses]
    return result


def collect(matrix, root, output):
    driver.source(matrix)
    pins = read_pins(driver.CONFIG)
    folders = [root / name for name in driver.JOBS]
    runs, rows = replay_evidence.verified(output, pins, matrix, folders)
    published = json.loads((ROOT / "docs/acceptance/023/matrix.json").read_text(), object_pairs_hook=unique)
    require(
        published["batch"] == driver.waits.BATCH == runs["batch"] and set(runs["groups"]) == {"B", "D"},
        "Wrong 023 candidate",
    )
    for group, proof in runs["groups"].items():
        exact(proof, {k: published["groups"][group][k] for k in replay_evidence.PROOF}, "Mixed builds")
    names = (set(pilot.TOOLS) - {"waits_023.py"}) | {"order_023.py"}
    tools = {k: digest(Path(__file__).with_name(k)) for k in names}
    records = {}
    for folder in folders:
        name = folder.name
        info = runs["attempts"][name]
        run = json.loads((folder / "run.json").read_text(), object_pairs_hook=unique)
        require(
            info["tools"] == tools and info["batch"] == driver.waits.BATCH and run["phase"] == "complete",
            "Different run",
        )
        require(
            set(run["groups"]) == {"B", "D"}
            and all(g["registry"] == pilot.OBSERVED["new"] for g in run["groups"].values()),
            "Wrong registry",
        )
        items = [r for r in rows if r["attempt"] == info["attempt"]]
        expected = list(product("BD", ("clients", driver.JOBS[name]), ["chromium"], ["touch"]))
        require(
            [tuple(row[k] for k in replay.FIELDS) for row in items] == expected, "Missing or repeated input"
        )
        records[name] = [read_row(folder, row) for row in items]
    return dict(
        batch=driver.waits.BATCH,
        registry=driver.waits.registry("normal"),
        tracedRegistry=pilot.OBSERVED["new"],
        observations=records,
        states=dict(Counter(r["state"] for r in rows)),
        order=driver.ORDER,
        waits=driver.WAITS,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("matrix", "root", "output"):
        cli.add_argument(arg, type=Path)
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    data = collect(args.matrix, args.root, args.output)
    path = args.output / "timing.json"
    if args.export:
        with path.open("x") as f:
            print(json.dumps(data, indent=2, sort_keys=True), file=f)
    exact(json.loads(path.read_text(), object_pairs_hook=unique), data, "Changed timing comparison")
    print(data["states"])
    raise SystemExit(int(set(data["states"]) != {"passed"}))
