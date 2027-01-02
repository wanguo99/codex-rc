"""Trace prior 018 prompt TAP names and certify the new independent management series."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

from batch import FE, ROOT, git, require
from scripts.build.common import digest
import supplement_018_prompt as probe
from ui_018_results import collect

SCRIPT = "fa82e7f4fb365fe02ecbc5f149aa08e91bfa8bc241679a5f2b045a92356fabb0"
UPSTREAM = {
    "A": (
        "ui-shared",
        "workspace/prompt-library.mjs",
        "prompt save applies only to the submitted edit · ",
        [
            "direct",
            "conflict",
            "management",
            "changed back",
            "composition",
            "cancel",
            "unchanged",
            "same list",
            "different list",
        ],
    ),
    "B": (
        "ui-focus",
        "fe13/prompt-save.test.mjs",
        probe.PREFIX,
        ["edited", "readback", "composition", "cancel", "retyped", "wrong reply", "unchanged"],
    ),
}


def exact(left, right):
    require(
        json.dumps(left, sort_keys=True, allow_nan=False)
        == json.dumps(right, sort_keys=True, allow_nan=False),
        "Changed prompt receipt",
    )


def prior(group, proof, private=None):
    name, case, prefix, modes = UPSTREAM[group]
    source = json.loads((probe.BASE / "ui.json").read_bytes())
    exact(source["pins"], probe.fixed())
    exact(source["batch"], probe.BATCH)
    (attempt,) = [item for item in source["attempts"] if item["name"] == name]
    (suite,) = [row for row in attempt["rows"] if row["group"] == group and row["case"] == case]
    require(
        suite["engine"] == "chromium" and suite["passed"] and suite["pass"] == suite["tests"],
        "Missing prior results",
    )
    start = 5 if group == "A" else 1
    selected = {str(i): mode for i, mode in enumerate(modes, start)}
    if private:
        matrix = json.loads((probe.BASE / "matrix.json").read_bytes())
        exact(collect(private, name, matrix, source["pins"]), attempt)
        log = private / name / group / (Path(case).stem + ".log")
        titles = re.findall(r"^ok ([0-9]+) - (.+)$", log.read_text(), re.M)
        exact(len(titles), suite["tests"])
        exact({i: title[len(prefix) :] for i, title in titles if title.startswith(prefix)}, selected)
    return dict(
        attempt=attempt["attempt"],
        batch=probe.BATCH,
        group=group,
        engine="chromium",
        run=proof["run"],
        web=proof["frontendSha256"],
        runner=attempt["driver"],
        source=suite["test"],
        log=suite["log"],
        suite=name,
        case=case,
        index=selected,
        exit=suite["exit"],
    )


def verify(rows, public, folder=None):
    inputs = list(product("AB", probe.ENGINES))
    exact(len(rows), len(inputs))
    attempt = rows[0]["attempt"]
    require(re.fullmatch("[a-f0-9]{32}", attempt), "Invalid attempt")
    if folder:
        original = git(ROOT, "show", probe.fixed()[FE] + ":" + probe.ORIGINAL)
        exact(sha256(probe.instrument(original)).hexdigest(), SCRIPT)
    for row, (group, engine) in zip(rows, inputs, strict=True):
        proof = public["groups"][group]
        require(re.fullmatch("[a-f0-9]{64}", row["log"]), "Invalid digest")
        code = row["exit"]
        require(type(code) is int and code in (0, 1), "Unknown browser exit")
        if folder:
            log = folder / f"{group}-{engine}.log"
            exact(digest(log), row["log"])
            exact(probe.summary(log.read_text(), code), row["tap"])
        if code == 0:
            expected = [
                [mode, [0, 1] if mode in ("edited", "composition") else [0], 0] for mode in probe.MODES
            ]
            exact(
                row["tap"],
                {
                    "tests": 4,
                    "pass": 4,
                    "fail": 0,
                    "cancelled": 0,
                    "skipped": 0,
                    "todo": 0,
                    "verified": expected,
                },
            )
        exact(
            row,
            dict(
                attempt=attempt,
                group=group,
                engine=engine,
                batch=probe.BATCH,
                run=proof["run"],
                web=proof["frontendSha256"],
                runner=digest(Path(probe.__file__)),
                source=probe.SOURCE,
                script=SCRIPT,
                log=row["log"],
                exit=code,
                tap=row["tap"],
            ),
        )


def export(matrix, private, folder):
    public = json.loads((probe.BASE / "matrix.json").read_bytes())
    src = probe.context(matrix, probe.fixed())
    require(src[0]["batch"] == public["batch"] == probe.BATCH, "Unexpected assembly")
    first = []
    for group in "AB":
        _, proof = probe.checked_group(matrix, src, group)
        exact(proof, public["groups"][group])
        first.append(prior(group, proof, private))
    new = [json.loads(line) for line in (folder / "results.jsonl").read_bytes().splitlines()]
    verify(new, public, folder)
    require(len({row["attempt"] for row in first + new}) == 3, "Reused run")
    return first + new


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("matrix", "private", "folder", "output"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    rows = export(
        args.matrix.resolve(strict=True), args.private.resolve(strict=True), args.folder.resolve(strict=True)
    )
    with args.output.open("x") as stream:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=stream)
