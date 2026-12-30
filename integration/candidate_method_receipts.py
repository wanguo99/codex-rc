"""Offline validation of the 010 method receipts, and provenance for two complete model runs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, ROOT, git, require
import candidate_methods as candidate
import catalog_version
import local_helpers
import maintenance
import models_lab
import queue_lab
import reference_cases
import reference_lab
from scripts.build.common import digest, key
from unit_index import linked
from verify_matrix import expect, checked

PINS = candidate.PINS
SHA = re.compile("[0-9a-f]{64}")


def reference_y(data, matrix):
    expect(data, batch=matrix["batch"], python=PINS["main"], scripts=PINS[FE])
    wanted = reference_cases.selection(linked(PINS["main"])[1])
    require(set(data["groups"]) == set("AB"), "Missing original or new Web run")
    for group, run in data["groups"].items():
        program = matrix["groups"][group]
        expect(
            run,
            run=program["run"],
            web=program["frontendSha256"],
            exit=0,
            cases={n: "ok" for n in wanted.values()},
        )
        require(SHA.fullmatch(run["log"]), "Missing Y log")
    return wanted


def direct(data):
    names = {
        f"{group}.test_{name}": dict(
            feature=name[:7].replace("_", "-"),
            status="failure" if name == "F19_007_empty_name" else "ok",
        )
        for group, items in reference_lab.CASES.items()
        for name in items.split()
    }
    expect(
        data,
        python=PINS["main"],
        cases=names,
        exit=1,
        counts={"ok": 16, "failure": 1},
        probe=digest(candidate.TOOLS / "reference_direct.py"),
    )
    require(SHA.fullmatch(data["log"]), "Missing direct log")


def model(data, matrix):
    expect(
        data,
        batch=matrix["batch"],
        fixture=models_lab.MODELS,
        probes={n: digest(candidate.TOOLS / n) for n in ("models_probe.py", "rollback_probe.py")},
    )
    require(set(data["groups"]) == set("ABCD"), "Need four model groups")
    output = []
    for group in "ABCD":
        proof = matrix["groups"][group]
        record = expect(data["groups"][group], run=proof["run"], binary=proof["binarySha256"])
        for row, variant in zip(record["cases"], models_lab.VARIANTS, strict=True):
            raw = {k: row[k] for k in ("group", "variant", "models")}
            require(
                models_lab.validate(raw, group, variant) == row["passed"] == (variant != "empty"),
                "Review changed projection",
            )
            require(
                SHA.fullmatch(row["digest"]) and row["models"]["H065"] == row["models"]["H097"],
                "Changed archive or device outcome",
            )
            output.append([group, variant, row["passed"], row["digest"]])
    return output


def catalog(data, matrix):
    expect(
        data,
        batch=matrix["batch"],
        main=PINS["main"],
        frontend=PINS[FE],
        engine="chromium",
        script=catalog_version.SCRIPT,
        runner=digest(candidate.TOOLS / "catalog_version.py"),
    )
    require(
        set(data["groups"]) == set("AB") and key(data["fixtures"]) == catalog_version.MODULES,
        "Wrong E04 scope",
    )
    for group, record in data["groups"].items():
        proof = matrix["groups"][group]
        expect(record, run=proof["run"], webSha256=proof["frontendSha256"], playwright="1.65.0")
        for item, case in zip(record["cases"], catalog_version.CASES, strict=True):
            expect(item, name=case, passed=True, exit=0, stages=catalog_version.expected(case))
    return set(data["groups"])


def collect_models(matrix, locations, freeze):
    """Deterministic stdout can be identical across runs. Record write times separately from outcomes."""
    attempts = []
    files = set()
    for number, directory in enumerate(locations, 1):
        directory = directory.absolute()
        require(
            directory == directory.resolve() and not directory.is_relative_to(ROOT),
            "Need separate private inputs",
        )
        path = directory / "models.json"
        require(
            path == path.resolve() and (directory / "status").read_text() == "1\n", "Missing failure status"
        )
        entries = []
        for group, variant, passed, checksum in model(checked(path), matrix):
            target = directory / "lab" / (group + "-" + variant + ".out")
            info = target.stat()
            identity = (info.st_dev, info.st_ino)
            require(
                target == target.resolve() and identity not in files and digest(target) == checksum,
                "Model source missing or reused",
            )
            files.add(identity)
            raw = checked(target)
            require(
                models_lab.validate(raw, group, variant) == passed
                and raw["models"] == checked(path)["groups"][group]["cases"][len(entries) % 3]["models"],
                "Mismatched raw observation",
            )
            entries.append([group, variant, passed, checksum, info.st_mtime_ns])
        attempts.append(dict(order=number, receipt=digest(path), exit=1, records=entries))
    first, second = attempts
    report = dict(batch=matrix["batch"], matrix=candidate.MATRIX, attempts=attempts)
    verify_attempts(report, checked(locations[0] / "models.json"), first["receipt"], matrix, freeze)
    return report


def verify_attempts(record, data, checksum, matrix, after=0):
    expect(record, batch=matrix["batch"], matrix=candidate.MATRIX)
    expected = model(data, matrix)
    for n, attempt in zip((1, 2), record["attempts"], strict=True):
        # If outcomes diverge the repeat must be reviewed and published separately.
        expect(attempt, order=n, receipt=checksum, exit=1)
        for entry, identity in zip(attempt["records"], expected, strict=True):
            require(
                len(entry) == 5 and entry[:4] == identity and type(entry[4]) is int and entry[4] > after,
                "Changed, repeated or reordered model trial",
            )
            after = entry[4]


def verify(inputs):
    matrix = inputs.matrix
    candidate.check_files()
    for name in ("direct", "direct-repeat"):
        direct(inputs.read(name))
    require(
        inputs.read("direct")["log"] != inputs.read("direct-repeat")["log"], "Review identical direct logs"
    )
    reference_y(inputs.read("reference-Y"), matrix)
    checksum = digest(inputs.bind(candidate.BOOK / "models.json"))
    verify_attempts(inputs.read("model-attempts"), inputs.read("models"), checksum, matrix)
    catalog(inputs.read("catalog-version"), matrix)
    cli = expect(inputs.read("maintenance"), python=PINS["main"], rust=PINS[BE])
    versions = maintenance.versions(PINS)
    require(set(cli["groups"]) == set("ABCD"), "Missing version command")
    for g, proof in matrix["groups"].items():
        expect(
            cli["groups"][g],
            run=proof["run"],
            binary=proof["binarySha256"],
            arguments=["version" if g in "AB" else "--version"],
            expected=versions["python" if g in "AB" else "rust"],
            exit=0,
            feature="F24-030",
            stderrBytes=0,
            remaining=dict(home=0, tmp=0, work=0),
            passed=True,
            match=True,
        )
    entry = cli["queue"]
    expect(
        entry,
        exit=0,
        probe=digest(candidate.TOOLS / "reference_queues.py"),
        cases={k: dict(feature=f, status="ok") for k, f in maintenance.EXPECTED.items()},
    )
    scripts = expect(
        inputs.read("local-helpers"),
        harness=digest(candidate.TOOLS / "local_helpers.py"),
        main=PINS["main"],
        sources=local_helpers.SOURCES,
    )
    for feature in ("F24-079", "F24-130"):
        row = expect(scripts["features"][feature], scope="static", runtime="not-run")
        require(row["checks"] and all(v is True for v in row["checks"].values()), "Invalid template proof")
    trials = expect(scripts["features"]["F24-131"], scope="stub", matched=27)["cases"]
    require(
        len(trials) == 27
        and all(row["matched"] is True and row["exit"] == row["expectedExit"] for row in trials),
        "Check synthetic launchers",
    )
    program = git(ROOT, "show", PINS[BE] + ":" + queue_lab.SOURCE)
    expect(
        inputs.read("rust-queue"),
        rust=PINS[BE],
        mode="isolated-excerpts",
        feature="F18-017",
        tests=sorted(queue_lab.TEST_NAMES),
        source=queue_lab.SOURCE_SHA,
        image=queue_lab.IMAGE,
        regions=[list(r) for r in queue_lab.REGIONS],
        excerpts=sha256(queue_lab.fragments(program)).hexdigest(),
        fixture=digest(candidate.TOOLS / "queue_capacity.rs"),
        runner=queue_lab.RUNNERS[PINS[BE]],
    )


class Public:
    """Read only published 010 records without depending on service and engineering completion."""

    def __init__(self):
        self.matrix = candidate.reviewed()

    @staticmethod
    def bind(path):
        require(path == path.resolve() and path.is_file(), "Missing or linked input")
        return path

    def read(self, name):
        return expect(checked(self.bind(candidate.BOOK / (name + ".json"))), batch=candidate.BATCH)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="operation")
    commands.add_parser("check")
    observe = commands.add_parser("record")
    for field in ("matrix", "first", "repeat", "report"):
        observe.add_argument(field, type=Path)
    args = parser.parse_args()
    if args.operation == "check":
        verify(Public())
        print("010 method receipts verified")
        raise SystemExit(0)
    published = candidate.reviewed()
    candidate.joint_sources(candidate.NUMBER, args.matrix)
    freeze = (args.matrix / ".local/matrix/freeze.json").stat().st_mtime_ns
    value = collect_models(published, (args.first, args.repeat), freeze)
    with args.report.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
