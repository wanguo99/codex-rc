"""Run the reviewed network-isolated complement of the 018 service samples, preserving completion order."""

import argparse
import ast
import json
from pathlib import Path

from batch import BE, ROOT, git, read_pins, require
from candidate_controls import bound
import service_018 as service
from scripts.build.common import digest

SEPARATE = set(
    "windows_fixture macos_fixture first_use push_delivery self_socket update_flows update_polling update_binding platform_package soak".split()
)


def catalog():
    pins = read_pins(service.PINS)
    raw = git(ROOT, "show", pins[BE] + ":scripts/rust_regression.py")
    tree = ast.parse(raw)
    entries = {
        n.targets[0].id: n.value
        for n in tree.body
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
    }
    split = entries["SUITES"]
    require(
        isinstance(split, ast.Call) and split.func.attr == "split" and not split.args and not split.keywords,
        "Unknown suite catalog",
    )
    names = ast.literal_eval(split.func.value).split()
    require(ast.literal_eval(entries["SELF_ISOLATED"]) == SEPARATE, "Unexpected isolation changes")
    more = [name for name in names if name not in SEPARATE and name not in service.SUITES]
    require(len(set(names)) == len(names) == 235 and len(more) == 201, "Review suite coverage")
    return more


def indexed(rows, selected):
    require(
        len(selected) == len(set(selected)) and rows.keys() == set(selected), "Unexpected or missing suite"
    )
    return {name: rows[name] for name in selected}


def run(args):
    names = catalog()
    args.suite = args.suite or names
    workers = args.jobs
    require(1 <= workers <= 4, "Invalid worker count")
    checked = bound(service.reviewed, SUITES=names)
    checked(args.suite)

    def command(*params):
        original = service.command(*params)
        pos = original.index("--jobs") + 1
        require(original[pos] == "1", "Changed driver")
        original[pos] = str(workers)
        return original

    def collect(*params):
        rows, facts = service.attempt(*params)
        ordered = indexed(rows, args.suite)
        with (args.output / "completion.json").open("x") as f:
            print(json.dumps(dict(driver=digest(Path(__file__)), jobs=workers, order=list(rows))), file=f)
        return ordered, facts

    execute = bound(service.execute, command=command, attempt=collect)
    return bound(service.run, reviewed=checked, execute=execute)(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", required=True, choices=("C", "D"))
    parser.add_argument("--jobs", type=int, default=3, choices=range(1, 5))
    parser.add_argument("--suite", action="append")
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
