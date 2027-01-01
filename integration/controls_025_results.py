"""Read-only 025 control verifier. Match the 024 packaged criteria for real Rust reports."""

import argparse
import json
from pathlib import Path

from ab024_pages import rows, trace, verify_paging
from batch import require
from controls_025 import CASES, check, inputs
from message_states import unique
import restart_018
from rollup import tls_files
from scripts.build.common import digest


def assess(root, group, proof, assets, case, view):
    key = group, case, "chromium", view
    name = root / case / "-".join(key)
    out, err = name.with_suffix(".out"), name.with_suffix(".err")
    require((name.parent / "status").read_text() == "0", "Packaged probe failed")
    (report,) = [
        json.loads(line, object_pairs_hook=unique)
        for line in out.read_text().splitlines()
        if line.startswith('{"engine":')
    ]
    require(
        report["backend"] == "rust"
        and report["engine"] == "chromium"
        and not report.get("failed")
        and assets.items() <= report.items(),
        "Unexpected report",
    )
    ids = [c["id"] for c in report["checks"]]
    for i, c in enumerate(report["checks"]):
        mobile = case == "history" or i >= 11
        require(
            c["input"] == ("touch" if mobile else "mouse")
            and c["viewport"] == (dict(width=390, height=844) if mobile else dict(width=1360, height=840)),
            "Unexpected viewport",
        )
    result = dict(stdout=digest(out), stderr=digest(err), checks=ids)
    if case == "forms":
        state, details = restart_018.collect(0, out, err, proof, assets, key)
        require(
            state == "passed" and len(details["checks"]) == 22 and not err.stat().st_size, "Incomplete SSH"
        )
        (point,) = rows(out, "CLOSE ")
        trace(point, "observe")
        require(all(c["sent"] < point["begin"] for c in point["calls"]), "Call during close")
        return dict(result, close=point, native=details["native"])
    require(verify_paging("extra", dict(case=case, checks=ids), report), "Unexpected paging")
    require(rows(out, "NATIVE ") == [dict(verified=1)], "Missing native verification")
    require(err.read_text().splitlines() == [f"INT019_NATIVE {i} 1 2" for i in (1, 2, 3)], "Extra page")
    (scroll,) = rows(out, "SCROLL ")
    samples = scroll["samples"]
    events = [i for i, s in enumerate(samples) if s[0] == 13]
    require(scroll["mode"] == "point" and len(events) == 3, "Expected three requests")
    last = samples[events[-1]]
    following = samples[events[-1] + 1 :]
    require(
        last[8:12] == [9, 1, 0, 1] and not any(r[0] in (2, 3, 4, 5, 6, 9, 11, 13) for r in following),
        "Extra input",
    )
    require(any(r[0] == 1 and r[2] > last[2] for r in following), "No post-click scroll")
    return dict(result, depths=[2, 2, 2], last=last, following=following)


def review(matrix, root, group, selected=None):
    _, target, proof = inputs(matrix.resolve(strict=True), group)
    check(root / "src", proof)
    assets = tls_files(target / "frontend/dist")
    return dict(
        group=group,
        run=proof["run"],
        binary=proof["binarySha256"],
        cases={
            case: assess(root, group, proof, assets, case, view)
            for case, view in CASES
            if selected is None or selected == case
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("C", "D"))
    parser.add_argument("--case", choices=[case for case, _ in CASES])
    args = parser.parse_args()
    print(json.dumps(review(args.matrix, args.output, args.group, args.case), indent=2, sort_keys=True))
