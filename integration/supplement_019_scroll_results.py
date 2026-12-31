"""INT-077. Cross-check per-page scroll samples with transport and native page depth."""

import argparse
import json
from pathlib import Path
import re

from batch import read_pins, require
from evidence import checked_group, context
import replay_evidence as evidence
import replay_trace
import rollup
from scripts.build.common import digest
import supplement_019_scroll as probe
import target_019_web_results as web


def classify(rows, native, sequence):
    require(2 <= len(rows) <= 70, "Incomplete list trace")
    time = -1
    for row in rows:
        require(len(row) == 12 and all(type(i) is int for i in row), "Bad sample")
        (
            event,
            milliseconds,
            top,
            remaining,
            delta,
            active,
            disabled,
            error,
            origin,
            trusted,
            list_node,
            target,
        ) = row
        require(
            1 <= event <= 13
            and time <= milliseconds < 180000
            and all(0 <= x <= 5000 for x in (top, remaining, abs(delta)))
            and 0 <= origin <= 11
            and 0 <= target <= 2
            and all(x in (0, 1) for x in (active, disabled, error, trusted, list_node)),
            "Unsafe sample",
        )
        time = milliseconds
    requests = [r for r in rows if r[0] == 13]
    count = len(requests)
    require(count >= 3 and len(native) == count, "Missing native events")
    require(
        native == [[1, 1, 2], [2, 1, 2], [3, 1, 2]] + [[i, i, i - 1] for i in range(4, count + 1)],
        "Unexpected page depth",
    )
    require([r[8:] for r in requests[:3]] == [[1, 1, 1, 0], [9, 1, 0, 1], [9, 1, 0, 1]], "Unknown trigger")
    all_ids = [r[3] for r in sequence if r[2] == "request"]
    require(
        len(all_ids) == count + 1 and not any(e[2] == "failed" for e in sequence),
        "Expected a single first page",
    )
    ids = all_ids[1:]
    require(len(ids) == count and len(set(ids)) == count, "No HTTP request")
    codes = {r[3]: r[4] for r in sequence if r[2] == "response"}
    require([codes.get(n) for n in ids] == [200, 503] + [200] * (count - 2), "Wrong retry statuses")
    for i, r in enumerate(requests[3:], 3):
        require(r[8:] == [1, 1, 1, 0] and r[3] <= 120 and not r[7], "Not initiated inside list scroll")
        require(
            r[2] > requests[i - 1][2]
            and any(
                s[0] == 1 and requests[i - 1][1] < s[1] <= r[1] and s[2:4] == r[2:4] and s[8:] == r[8:]
                for s in rows
            ),
            "No matching downward scroll",
        )
        require(
            not any(e[0] in (2, 3, 4, 5, 6, 9, 11) for e in rows if requests[2][1] < e[1] <= r[1]),
            "Later input",
        )
    return ids


def export(matrix, folders):
    require(digest(web.ui.PINS) == web.ui.PINS_SHA, "Wrong batch pins")
    pins = read_pins(web.ui.PINS)
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "A")
    public = json.loads(web.PUBLIC.read_bytes())
    require(source[0]["batch"] == public["batch"] and public["groups"]["A"] == proof, "Changed matrix")
    proofs = {"A": (proof, rollup.tls_files(target / "frontend/dist"))}
    runs = []
    for folder in folders:
        record, rows = evidence.collect(folder, pins, source, proofs)
        version = record["tools"][Path(probe.__file__).name]
        require(
            version in (probe.FIRST, probe.SECOND, probe.SKIP, digest(Path(probe.__file__))), "Changed probe"
        )
        require(
            [(r["group"], r["case"], r["engine"], r["view"]) for r in rows]
            == [("A", k, "chromium", "touch") for k in ("clients", "history")],
            "Wrong profile",
        )
        if version == probe.SKIP:
            raw = json.loads((folder / "run.json").read_bytes())
            require(
                all(r["state"] == "not-run" for r in rows)
                and raw["phase"] == "prepare-A"
                and raw["exception"] == "ValueError",
                "Unexpected preparation",
            )
            runs.append(dict(**record, mode="point", phase="prepare-A", exception="ValueError", rows=rows))
            continue
        row = rows[1]
        base = folder / "private/A-history-chromium-touch"
        trace = base.with_suffix(".trace")
        stderr = base.with_suffix(".err")
        sample = base.with_suffix(".trace.scroll")
        require(sample.resolve() == sample, "Linked trace")
        data = json.loads(sample.read_bytes())
        if version == probe.FIRST:
            require(row["state"] == "failed" and row["failure"] == "FE3.account.scope", "Wrong first attempt")
            data = {"mode": "auto", "samples": data}
        require(set(data) == {"mode", "samples"} and data["mode"] in ("auto", "point"), "Wrong input")
        require(version != probe.SECOND or data["mode"] == "auto", "Changed mode")
        events = replay_trace.check(json.loads(trace.read_bytes()), successful=row["state"] == "passed")
        sequence = web.sequence(events, "history")
        native = [
            list(map(int, m))
            for m in re.findall(r"^INT019_NATIVE (\d+) (\d+) (\d+)$", stderr.read_text(), re.M)
        ]
        ids = classify(data["samples"], native, sequence)
        if len(ids) > 3:
            require(
                row["state"] == "failed"
                and "assert len(self.attempts) == 3" in stderr.read_text()
                and "AssertionError" in stderr.read_text(),
                "Missing peer assertion",
            )
            row["nativeCountMismatch"] = True
        if row["state"] == "passed":
            raw = json.loads(base.with_suffix(".out").read_bytes())
            require(probe.original.verify("extra", row, raw) and len(ids) == 3, "Invalid recovery")
        runs.append(
            dict(
                **record,
                rows=rows,
                **data,
                sequence=sequence,
                native=native,
                requests=ids,
                scroll=digest(sample),
                wrapper=digest(stderr),
            )
        )
    require(len({r["attempt"] for r in runs}) == len(runs), "Repeated run")
    return dict(matrix=digest(web.PUBLIC), pins=pins, group={k: proof[k] for k in evidence.PROOF}, runs=runs)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("folders", type=Path, nargs="+")
    args = p.parse_args()
    data = export(args.matrix.absolute(), [x.absolute() for x in args.folders])
    with args.output.open("x") as stream:
        print(json.dumps(data, sort_keys=True, allow_nan=False), file=stream)
