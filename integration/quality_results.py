"""Check build-size limits and completed frontend gates even when a later suite failed."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import FE, INT, ROOT, git, read_pins
from scripts.build.common import digest, require
from verify_matrix import checked


def limits(old, new):
    require(old and old.keys() <= new.keys(), "Missing original budget")
    tightened = []
    for name, record in new.items():
        require(
            re.fullmatch("[A-Za-z][A-Za-z0-9]{0,49}", name)
            and set(record) == {"actual", "max"}
            and all(type(n) is int for n in record.values())
            and 0 <= record["actual"] <= record["max"]
            and record["max"] > 0,
            "Exceeded or invalid limit",
        )
        if name in old:
            require(old[name]["max"] >= record["max"], "Looser budget")
            if old[name]["max"] > record["max"]:
                tightened.append(name)
    return sorted(tightened)


def check(log, group, pins, path, matrix):
    report = checked(path.absolute())
    proof = matrix["groups"][group]
    require(
        report["matrix"] == matrix["batch"]
        and report["group"] == group
        and all(
            report[k] == proof[k] for k in ("profile", "binarySha256", "frontendSha256", "frontendFiles")
        ),
        "Different build",
    )
    text = log.read_text()
    require(
        re.findall(r"^config-.*$", text, re.M) == [f"{proof['profile']} {pins[INT]} dirty {report['run']}"]
        and text.count("All matched files use Prettier code style!") == 1
        and "vue-tsc --noEmit && vite build" in text
        and "PASS bounded identity/startup baseline and synthetic business operations: chromium" in text,
        "Missing browser or build evidence",
    )
    requests = re.findall(
        r"^PASS identity migration budget: (\d+) calls/references in (\d+) sites$", text, re.M
    )
    require(len(requests) == 1, "Identity evidence missing")
    source = "rust-frontend" if group in "BD" else "frontend"
    commit = pins[FE] if group in "BD" else pins["main"]
    marker = "> node scripts/check-build-budget.mjs"
    require(text.count(marker) == 1, "Missing budget report")
    data = text.split(marker)[1].strip()
    budget, end = json.JSONDecoder().raw_decode(data)
    other = dict(
        legacyReferences=int(requests[0][0]),
        legacySites=int(requests[0][1]),
        budgetScript=sha256(
            git(ROOT, "show", commit + ":" + source + "/scripts/check-build-budget.mjs")
        ).hexdigest(),
    )
    if group in "BD":
        require(
            data[end:].lstrip().startswith("PASS all clean-build size budgets")
            and "vue-tsc --noEmit --noUnusedLocals --noUnusedParameters" in text,
            "Incomplete new Web checks",
        )
        architecture = re.findall(
            r"^PASS architecture: (\d+) source files, 0 direct request importers outside adapters$",
            text,
            re.M,
        )
        require(len(architecture) == 1, "Missing architecture check")
        full = budget.pop("full")
        indirect = budget.pop("indirect")
        require(
            set(full) == {"workspace", "workspaceWithControllers"}
            and all(type(n) is int and budget[k]["actual"] <= n <= budget[k]["max"] for k, n in full.items()),
            "Full workspace budget",
        )
        require(
            len(indirect) == len(set(indirect))
            and all(re.fullmatch(r"assets/[A-Za-z0-9_-]+\.(?:js|css)", name) for name in indirect),
            "Unexpected indirect chunk",
        )
        other.update(
            files=int(architecture[0]), directImportsOutsideAdapters=0, full=full, indirect=len(indirect)
        )
    else:
        require(data[end:].lstrip().startswith("PASS local clean-build size budgets"), "Missing clean build")
    limits(budget, budget)
    return dict(run=report["run"], log=digest(log), receipt=digest(path), web=proof["frontendSha256"]), dict(
        **other, limits=budget
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--logs", type=Path, nargs=4, required=True)
    args = p.parse_args()
    pins = read_pins(args.pins)
    matrix = checked(args.matrix.absolute())
    require(pins == {k: r["commit"] for k, r in matrix["branches"].items()}, "Mixed pins")
    builds = {}
    data = {}
    for group, log in zip("ABCD", args.logs, strict=True):
        builds[group], data[group] = check(
            log, group, pins, args.matrix.with_name(f"engineering-{group}.json"), matrix
        )
    require(data["A"] == data["C"] and data["B"] == data["D"], "Different frontend results")
    old, new = [data[k]["limits"] for k in "AB"]
    report = dict(
        batch=matrix["batch"],
        runs=builds,
        original=data["A"],
        current=data["B"],
        tightened=limits(old, new),
        additions=sorted(new.keys() - old.keys()),
    )
    with args.output.open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2), file=f)
    print("Compared", len(old), len(new), len(report["tightened"]), "lower caps")


if __name__ == "__main__":
    main()
