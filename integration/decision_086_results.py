"""Reconstruct 019 INT-086 controls, keeping timing differences and interrupted service cleanup visible."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import ROOT, require
from candidate_controls import bound
import decision_086 as first
import decision_086_async as nonblocking
import decision_086_drain as drain
import decision_086_recheck as recheck
import decision_086_window as window
import decision_service_results as common
from scripts.build.common import digest

RUNS = {"first": first, "window": window, "drain": drain, "recheck": recheck}
SHUTDOWN_FAILURES = {
    window: "ce24280568f7e5df187759e0c129b688e59896c5a8e30e367241a5bc3ac29abe",
    drain: "e5fdf6da2bc3917698c5b63f90d095a95e5f9a2d137770acbd0f23868340a3a1",
}
PATH = ROOT / "docs/acceptance/019/decision-086.json"
ASYNC_PATH = PATH.with_name("decision-086-async.json")
ASYNC = {"async": nonblocking}


def exact(value, expected):
    require(
        json.dumps(value, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True),
        "Altered measurement",
    )


def collect(root, runs=RUNS):
    receipt = {}
    for name, module in runs.items():
        data = bound(common.collect, probe=module)(root / name)
        for row in data["rows"]:
            if row["exit"]:
                group, case = row["group"], row["case"]
                error = (root / name / f"{group}-{case}" / f"{group}.err").read_text()
                match = re.search(
                    r'File "/lab/reconcile_state.py", line (\d+), in python_service\n    assert b"Application shutdown complete\."',
                    error,
                )
                require(match and error.endswith("AssertionError\n"), "Unclassified service failure")
                row["assertion"] = int(match[1])
        receipt[name] = data
    return receipt


def checked_trace(module, row):
    group, case, trace = row["group"], row["case"], row["trace"]
    expected = []
    if group == "A":
        require(re.fullmatch(r"HTTPS certificate SHA-256: [a-f0-9]{64}", trace[1]), "Temporary certificate")
        expected.extend(["Codex RC configuration is valid.", trace[1]])
    for kind in module.JOBS:
        line = trace[len(expected)]
        require(line.startswith("INT086 {"), "Missing marker")
        item = json.loads(line[7:], object_pairs_hook=common.unique)
        ref = (
            module.expected(kind, item["writes"])
            if module is not drain
            else window.expected(kind, item["writes"])
        )
        if kind == "lost" and item["retry"] == 429:
            # Retain this observed difference and the original 409 requirement separately.
            ref.update(retry=429, code="HTTP_429")
        if case == "drain":
            ref["afterClose"] = [409, 1] if kind == "held" else []
        exact(item, ref)
        expected.append("INT086 " + json.dumps(item, separators=(",", ":")))
    if module in (drain, recheck, nonblocking):
        line = trace[len(expected)]
        require(re.fullmatch(r"INT086 shutdown(?: [01]){6}", line), "Missing shutdown signals")
        flags = list(map(int, line.split()[2:]))
        exact(flags[:3] != [1, 0, 0], bool(row["exit"]))
        expected.append(line)
    if row["exit"] == 0:
        expected.extend(
            [
                "INT packaged" if group == "A" else "INT rust",
                "PASS: 7 v2 HTTP operations validated against the reference route models",
            ]
        )
    exact(trace, expected)
    raw = ("\n".join(trace) + "\n").encode("ascii")
    if row["exit"]:
        return sha256(raw).hexdigest(), None
    try:
        obs = module.observations(raw, group, case)
    except json.JSONDecodeError:
        require(module is drain, "Unanticipated parse failure")
        obs = "JSONDecodeError"
    return sha256(raw).hexdigest(), obs


def verify(receipt, runs=RUNS):
    matrix = common.load(PATH.with_name("matrix.json"))
    pins = first.service.fixed("019")
    require(set(receipt) == set(runs), "Missing runs")
    exact(matrix["batch"], first.PINS["019"][1])
    exact({key: item["commit"] for key, item in matrix["branches"].items()}, pins)
    require(len({data["attempt"] for data in receipt.values()}) == len(runs), "Run overlap")
    counts = Counter()
    for name, module in runs.items():
        data = receipt[name]
        require(re.fullmatch("[a-f0-9]{32}", data["attempt"]), "Attempt")
        exact(
            data,
            dict(
                pins=pins,
                batch=matrix["batch"],
                attempt=data["attempt"],
                driver=digest(Path(module.__file__)),
                rows=data["rows"],
            ),
        )
        keys = [(g, case) for g in module.PINS["019"][2] for case in module.CASES]
        exact([(r["group"], r["case"]) for r in data["rows"]], keys)
        for group in module.PINS["019"][2]:
            proof = matrix["groups"][group]
            with TemporaryDirectory(dir=ROOT / ".local") as tmp:
                fixtures = module.prepare(Path(tmp) / group, group, pins)
            for row in data["rows"]:
                if row["group"] != group:
                    continue
                case = row["case"]
                stdout, obs = checked_trace(module, row)
                require(type(row["ms"]) is int and row["ms"] > 0, "Duration")
                checked = dict(
                    issue="INT-086",
                    group=group,
                    case=case,
                    run=proof["run"],
                    binary=proof["binarySha256"],
                    web=proof["frontendSha256"],
                    fixtures=fixtures,
                    stdout=stdout,
                    ms=row["ms"],
                    trace=row["trace"],
                )
                if obs is None:
                    require(
                        group == "A"
                        and module in (window, drain)
                        and row["stderr"] == SHUTDOWN_FAILURES[module],
                        "Unexpected failure",
                    )
                    checked.update(
                        state="failed", exit=1, stderr=row["stderr"], assertion=57 if module is window else 61
                    )
                elif obs == "JSONDecodeError":
                    checked.update(state="tool-error", error=obs, exit=0, stderr=sha256(b"").hexdigest())
                else:
                    state = "passed" if module.conforms(case, group, obs) else "difference"
                    checked.update(state=state, exit=0, stderr=sha256(b"").hexdigest(), observed=obs)
                exact(row, checked)
                counts[row["state"]] += 1
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--async-exit", action="store_true")
    a = parser.parse_args()
    runs, path = (ASYNC, ASYNC_PATH) if a.async_exit else (RUNS, PATH)
    data = collect(a.export, runs) if a.export else common.load(path)
    counts = verify(data, runs)
    if a.export:
        with path.open("x") as stream:
            print(json.dumps(data, indent=2), file=stream)
    print(dict(counts))
    raise SystemExit(int(any(key != "passed" for key in counts)))
