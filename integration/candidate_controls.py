"""Replay E05/T07, T07/T08 and H100 with the original checks and new run identities."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import FunctionType

import message_states
import paired
import plan_apply
import plan_apply_fixture
import terminal_states
from batch import FE, ROOT, git, read_pins, require
from candidate_series import CANDIDATES, joint_sources
from observations import inputs_for
from scripts.build.common import digest


NUMBER = "010"
FILES = (
    "message_states.py message_states.mjs terminal_states.py terminal_states_probe.py "
    "plan_apply.py plan_apply_fixture.py paired.py current_contract.py current_goals.py"
).split()
DRIVERS = "f1a24cc10837361266ed64ac228223b26e23517af4205268e311e3e9b084b7ca"


def fixed(number):
    require(number == NUMBER and number in CANDIDATES, "Use the reviewed candidate")
    require(
        sha256(b"".join((ROOT / "integration" / f).read_bytes() for f in FILES)).hexdigest() == DRIVERS,
        "Review changes to the controls",
    )
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    pub, ref = inputs_for(ROOT / "docs/acceptance" / number, pins)
    require(
        ref
        and pins["main"] == terminal_states.MAIN
        and pub["batch"] == CANDIDATES[number][0]
        and set(pub["groups"]) == set("ABCD"),
        "Unexpected candidate receipts",
    )
    return pins, pub


def sources(number, matrix):
    pins, pub = fixed(number)
    path, batch, source = joint_sources(number, matrix)
    require(
        pins == read_pins(path) and batch == pub["batch"] and source[0]["framework"] == pub["framework"],
        "Wrong private inputs",
    )
    return pins, pub, source


def assembly(number, matrix, groups):
    require(groups and set(groups) <= set("ABCD") and len(groups) == len(set(groups)), "Invalid H100 groups")
    pins, pub, src = sources(number, matrix)
    programs = {g: paired.checked_group(matrix, src, g) for g in groups}
    require(all(row[1] == pub["groups"][g] for g, row in programs.items()), "Wrong service")
    return pins, src[0], programs


def fixture_inputs(pins):
    # Only reuse the file fingerprints. Each projection comes from the new frontend revision.
    inputs = plan_apply_fixture.INPUTS["007"]
    for name, expected in inputs.items():
        original = git(ROOT, "show", pins[FE] + ":scripts/frontend_acceptance/" + name)
        require(sha256(original).hexdigest() == expected, "Review H100 fixture changes")
    return {NUMBER: dict(inputs)}


def bound(fn, **bindings):
    """Use a local namespace so other batches keep their original source selectors."""
    require(set(bindings) <= fn.__globals__.keys(), "Unknown selector")
    return FunctionType(fn.__code__, fn.__globals__ | bindings, fn.__name__, fn.__defaults__, fn.__closure__)


def original(number, matrix):
    return sources(number, matrix)[:2]


def driver(task, pins):
    if task == "terminal":
        return bound(terminal_states.run, inputs=original)
    if task == "messages":
        return bound(message_states.run, published=fixed)
    require(task == "apply", "Unexpected control")
    install = bound(plan_apply_fixture.install, INPUTS=fixture_inputs(pins))
    return bound(plan_apply.run, assembly=assembly, install=install)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("task", choices=("terminal", "messages", "apply"))
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    p.add_argument("--groups", nargs="+", choices=tuple("ABCD"))
    p.add_argument("--cases", nargs="+", choices=plan_apply.SCENARIOS)
    a = p.parse_args()
    require(a.task == "apply" or not (a.groups or a.cases), "Only H100 allows task selection")
    a.batch = a.number = NUMBER
    a.private = a.output = a.output.absolute()
    a.engines = paired.ENGINES
    a.groups = a.groups or list("ABCD")
    a.cases = a.cases or plan_apply.SCENARIOS
    pins, pub, _ = sources(NUMBER, a.matrix.resolve(strict=True))
    identity = dict(matrix=CANDIDATES[NUMBER][1], drivers=DRIVERS, tool=digest(Path(__file__)), task=a.task)
    code = driver(a.task, pins)(a)
    raw = a.output / "results.json"
    result = json.loads(raw.read_bytes())
    require(result["batch"] == pub["batch"] and result["number"] == NUMBER, "Wrong output")
    require(fixed(NUMBER) == (pins, pub) and identity["tool"] == digest(Path(__file__)), "Inputs changed")
    with (a.output / "checked.json").open("x") as out:
        print(
            json.dumps(
                dict(**result, candidate=dict(**identity, result=digest(raw))), sort_keys=True, indent=2
            ),
            file=out,
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
