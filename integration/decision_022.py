"""Replay the same H091/H101 controls on 022, one attested slot at a time."""

from argparse import ArgumentParser
from pathlib import Path
from types import SimpleNamespace
import json
import re

from batch import BE, ROOT, git, read_pins, require
from candidate_controls import bound
import decision_service_results as results
import decision_services as driver
from scripts.build.common import digest

ID = "2b450a0e0c374e45ac153ccc2fc7f278"
LOCK = "4935aaef69753f56d83ac39f60a677416507d4cb456d2463abcd7afee4640117"


def fixed(batch):
    path = ROOT / "integration/batches/022.json"
    require(batch == "022" and digest(path) == LOCK, "Wrong batch")
    pins = read_pins(path)
    old = driver.fixed("021")
    changed = git(ROOT, "diff", "--name-only", old[BE], pins[BE], "--", "scripts").decode().splitlines()
    require(
        pins["main"] == old["main"]
        and changed == ["scripts/test_rust_import_recovery.py", "scripts/test_rust_p3_writes.py"],
        "Review changed fixtures",
    )
    require(
        digest(Path(driver.__file__)) == "b9c298b2a9985152b76a848981d2171b3f6bd0a64c2bf17e5ed97468b1978d32",
        "Review driver",
    )
    return pins


def ordered(attempts):
    require(len(attempts) == 4 and len({x["attempt"] for x in attempts}) == 4, "Expected four attempts")
    for g, data in zip("ABCD", attempts, strict=True):
        require([r["group"] for r in data["rows"]] == [g, g], "Wrong receipt order")
    first = attempts[0]
    require(
        all(
            {k: d[k] for k in ("pins", "batch", "driver")}
            == {k: first[k] for k in ("pins", "batch", "driver")}
            and d.keys() == first.keys()
            for d in attempts
        ),
        "Mixed sources",
    )
    return first | dict(rows=[r for d in attempts for r in d["rows"]])


def verify(data):
    require(
        data.keys() == {"wrapper", "attempts"} and data["wrapper"] == digest(Path(__file__)), "Wrong reader"
    )
    probe = SimpleNamespace(**(vars(driver) | dict(fixed=fixed, PINS={"022": (LOCK, ID, "ABCD")})))
    for item in data["attempts"]:
        require(re.fullmatch("[a-f0-9]{32}", item["attempt"]), "Unsafe attempt ID")
    # The same sealed matrix and tool revision are mandatory across the four
    # runs. The export retains the original attempt on each pair of probes.
    return bound(results.verify, probe=probe)("022", ordered(data["attempts"]))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--group", choices=list("ABCD"))
    actions.add_argument("--export", action="store_true")
    actions.add_argument("--verify", action="store_true")
    parser.add_argument("--matrix", type=Path)
    parser.add_argument("--root", type=Path)
    a = parser.parse_args()
    if a.group:
        execute = bound(driver.run, fixed=fixed, PINS={"022": (LOCK, ID, a.group)})
        raise SystemExit(execute("022", a.matrix.resolve(strict=True), a.root.absolute() / a.group))
    path = ROOT / "docs/acceptance/022/decision-services.json"
    content = (
        dict(wrapper=digest(Path(__file__)), attempts=[results.collect(a.root / g) for g in "ABCD"])
        if a.export
        else results.load(path)
    )
    counts = verify(content)
    if a.export:
        with path.open("x") as stream:
            print(json.dumps(content, indent=2), file=stream)
    print(dict(counts))
    raise SystemExit(int(bool(counts["difference"])))
