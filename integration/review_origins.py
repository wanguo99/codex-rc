"""Tie public 017–023 records to immutable sources, profiles and distinct build runs."""

from batch import ROOT, git, read_pins, require
from prepare_matrix import PROFILES, SOURCES
from scripts.build.common import digest
from verify_matrix import checked, expect
import re

SCOPE = {"017": "ABCD", "018": "ABCD", "019": "ABCD", "020": "BD", "021": "BD", "022": "ABCD", "023": "BD"}


def verify(number, pins, version, freeze, matrix, seen):
    scope = SCOPE[number]
    require(
        set(freeze) == {"batch", "versions", "snapshot"} and re.fullmatch("[a-f0-9]{64}", freeze["snapshot"]),
        "Missing snapshot or invalid freeze",
    )
    require(set(matrix["groups"]) == set(scope), "Wrong candidate groups")
    require(matrix.get("partial", False) is (scope != "ABCD"), "Wrong candidate scope")
    expect(version, batch=freeze["batch"], profiles=PROFILES)
    expect(matrix, batch=version["batch"])
    require(
        set(version["branches"]) == set(pins) and set(version["sources"]) == set(SOURCES),
        "Wrong version origins",
    )
    if number == "020":
        # 020 published the two build receipts inside the reading comparison.
        expect(matrix, pins=pins)
    else:
        expect(matrix, **freeze, branches=version["branches"], framework=version["framework"])
        require(set(matrix["sources"]) == set(SOURCES), "Incomplete build inputs")
    for name, ref in pins.items():
        tree = git(ROOT, "rev-parse", "--verify", ref + "^{tree}").decode().strip()
        expect(version["branches"][name], commit=ref, rootTree=tree)
    for product, (name, path) in SOURCES.items():
        ref = pins[name]
        tree = git(ROOT, "rev-parse", "--verify", ref + ":" + path).decode().strip()
        expect(
            version["sources"][product],
            commit=ref,
            branch=name,
            tree=tree,
            path=path,
            rootTree=version["branches"][name]["rootTree"],
        )
        if number != "020":
            expect(matrix["sources"][product], tree=tree, path=path, commit=ref)
    runs = set()
    for group, item in matrix["groups"].items():
        expect(item, profile=PROFILES[group])
        run = item["run"]
        require(
            re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{32}", run) and run not in seen | runs,
            "Repeated or malformed run",
        )
        runs.add(run)
        for field in ("frontendSha256", "binarySha256"):
            require(re.fullmatch("[0-9a-f]{64}", item[field]), "Invalid artifact digest")
    seen.update(runs)


def origins():
    seen = set()
    for number in SCOPE:
        folder = ROOT / "docs/acceptance" / number
        pins = read_pins(ROOT / f"integration/batches/{number}.json")
        version = checked(folder / "versions.json")
        freeze = checked(folder / "freeze.json")
        expect(freeze, versions=digest(folder / "versions.json"))
        matrix = checked(folder / ("reading.json" if number == "020" else "matrix.json"))
        verify(number, pins, version, freeze, matrix, seen)
        yield number, pins, matrix


if __name__ == "__main__":
    for number, pins, matrix in origins():
        print(number, matrix["batch"], "".join(sorted(matrix["groups"])), *pins.values())
