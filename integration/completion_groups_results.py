"""Validate immutable 007 B/C/D logs against the exact served Web and service. Publish counts and IDs only."""

import argparse
import json
from pathlib import Path
import re

from batch import ROOT
import completion
import completion_groups as lab
import paired
from scripts.build.common import digest, read, require

RUST_CHECKS = completion.CHECKS[:3] + ["INT.completion.active", "INT.completion.idle"] + completion.CHECKS[4:]
VERSIONS = {"chromium": "158.0.8127.18", "firefox": "159.0", "webkit": "27.2"}


# Also guard offline review when the private 007 B/D distribution is not mounted.
NEW_WEB = dict(
    publicFiles=113,
    compressedFiles={"br": 81, "gzip": 81},
    manifestSha256="a42aae69e6cfa33fd200787d0769786ea3b4bd390ed3a1cad9c59eb2b29d0522",
    compressedSha256="55f4cb983491c03f515ac50b1eea387259546a00c99f425d818620cef516f0ee",
)


def field_checks(group, view):
    if group == "B":
        checks, lines, script = completion.CHECKS, (15, 33, 48, 54, 61), "completion_pair"
    else:
        checks, lines, script = RUST_CHECKS, (52, 70, 85, 91, 94, 101), "completion_groups_pair"
    refs = [f"{script}.mjs:{n}" for n in lines] + ["registry_fixture.mjs:75"] * 2
    out = []
    for i, (step, ref) in enumerate(zip(checks, refs, strict=True)):
        touch = view == "touch" and i < len(checks) - 1
        out.append(
            dict(
                id=step,
                check="scripts/frontend_acceptance/" + ref,
                input="touch" if touch else "mouse",
                viewport=dict(width=390, height=844) if touch else dict(width=1360, height=840),
            )
        )
    return out


def facts(group, value):
    require(isinstance(value, dict) and all(type(n) is int for n in value.values()), "Non-integer count")
    if group == "B":
        require(value == completion.EXPECTED, "Different delivery or reply count")
        return {"delivery": value}
    require(
        set(value) == {"emitted", "replays", "webAnswers"}
        and value["emitted"] == 2
        and value["webAnswers"] == 0
        and value["replays"] > 0,
        "Unexpected terminal exchange",
    )
    return {"terminal": value}


def summarize(label, code, raw, served):
    require(label in lab.PROFILES and type(code) is int and -127 <= code <= 255, "Invalid profile or exit")
    group, engine, view = label.split("-")
    lines = raw.splitlines()
    reports = [json.loads(line) for line in lines if line.startswith("{") and line.endswith("}")]
    delivery = [json.loads(line[9:]) for line in lines if line.startswith("DELIVERY ")]
    terminal = [json.loads(line[9:]) for line in lines if line.startswith("TERMINAL ")]
    counts, wrong = (delivery, terminal) if group == "B" else (terminal, delivery)
    require(len(reports) <= 1 and len(counts) <= 1 and not wrong, "Mixed or duplicate receipt")
    report = reports[0] if reports else {}
    count = served["publicFiles"] + sum(served["compressedFiles"].values())
    result = paired.summarize(report, code, engine, group, "completion", count, view)
    steps = field_checks(group, view)
    checks = report.get("checks", [])
    if reports:
        require(result["assets"] and all(report.get(k) == v for k, v in served.items()), "Wrong HTTPS source")
        require("browser" not in result or result["browser"] == VERSIONS[engine], "Wrong browser")
        require(
            not report.get("serviceChecks")
            and len(checks) <= len(steps)
            and all(all(row.get(k) == v for k, v in step.items()) for row, step in zip(checks, steps)),
            "Unexpected step, viewport or input",
        )
    if not code:
        require(
            result["passed"]
            and len(checks) == len(steps)
            and len(counts) == 1
            and "browser" in result
            and "boundary" not in report,
            "Incomplete successful profile",
        )
        result |= facts(group, counts[0])
    else:
        require(not result["passed"], "Nonzero result counted")
        if result["failure"] not in {s["id"] for s in steps}:
            result["failure"] = "unverified"
        kind = report.get("kind")
        result["reason"] = kind if kind in ("assertion", "timeout", "exception") else "fixture-or-report"
        if type(report.get("line")) is int and 0 < report["line"] < 500:
            result["line"] = report["line"]
    return result


def load_attempt(folder, common, profiles):
    base = folder.absolute()
    require(base == base.resolve() and not base.is_relative_to(ROOT), "Use private logs")
    source, results = base / "source.json", base / "outcomes.jsonl"
    require(source == source.resolve() and read(source) == common, "Changed source or tooling")
    require(results == results.resolve(), "Linked outcomes")
    rows = [json.loads(line) for line in results.read_text().splitlines()]
    require(profiles and [row["label"] for row in rows] == profiles, "Missing, duplicate or wrong profile")
    clean = {}
    for row in rows:
        label = row["label"]
        log = base / (label + ".log")
        require(
            set(row) == {"label", "exit", "log"} and log.resolve() == log and digest(log) == row["log"],
            "Changed log",
        )
        summary = summarize(label, row["exit"], log.read_text(), common["groups"][label[0]]["served"])
        clean[label] = dict(log=row["log"], **summary)
    return clean


def combine(common, first, retries):
    attempts, selected = {}, list(lab.PROFILES)
    for n, folder in enumerate((first, *retries)):
        name = f"retry{n}" if n else "suite"
        rows = load_attempt(folder, common, selected)
        attempts[name] = rows
        selected = [k for k, row in rows.items() if not row["passed"]]
    return dict(**common, attempts=attempts)


def validate(data):
    """Check a public rollup without access to the private output directory."""
    pins, public = lab.reviewed("007")
    require(
        data.keys() == {"number", "batch", "pins", "tools", "groups", "attempts"}
        and data["number"] == "007"
        and data["batch"] == public["batch"]
        and data["pins"] == pins
        and data["tools"] == lab.tools()
        and set(data["groups"]) == set("BCD"),
        "Changed source or tooling",
    )
    for group, proof in data["groups"].items():
        build = public["groups"][group]
        served = proof["served"]
        expected = dict(
            run=build["run"],
            web=build["frontendSha256"],
            served=served,
            scope="python-source" if group == "B" else "rust-binary",
        )
        if group != "B":
            expected["binary"] = build["binarySha256"]
        require(expected == proof, "Wrong 007 service")
        require(
            served.keys() == {"publicFiles", "compressedFiles", "compressedSha256", "manifestSha256"}
            and set(served["compressedFiles"]) == {"br", "gzip"}
            and all(
                type(n) is int and n > 0 for n in (served["publicFiles"], *served["compressedFiles"].values())
            )
            and served["publicFiles"] + sum(served["compressedFiles"].values()) == build["frontendFiles"]
            and all(re.fullmatch("[0-9a-f]{64}", served[k]) for k in ("manifestSha256", "compressedSha256")),
            "Invalid asset identity",
        )
    require(
        data["groups"]["B"]["served"] == data["groups"]["D"]["served"] == NEW_WEB
        and data["groups"]["C"]["served"] == read(lab.REFERENCE)["served"],
        "Different Web fixtures",
    )
    attempts = data["attempts"]
    require("suite" in attempts, "Missing first run")
    selected = set(lab.PROFILES)
    for n in range(len(attempts)):
        rows = attempts.get(f"retry{n}" if n else "suite", {})
        require(selected and set(rows) == selected, "Wrong attempt profiles")
        for label, row in rows.items():
            group, engine, view = label.split("-")
            steps = [item["id"] for item in field_checks(group, view)]
            require(
                re.fullmatch("[0-9a-f]{64}", row["log"])
                and type(row["exit"]) is int
                and -127 <= row["exit"] <= 255
                and row["passed"] is (row["exit"] == 0)
                and type(row["assets"]) is bool
                and row["checks"] == steps[: len(row["checks"])]
                and ("browser" not in row or row["browser"] == VERSIONS[engine]),
                "Invalid check or status",
            )
            expected = dict(
                log=row["log"],
                exit=row["exit"],
                assets=row["assets"],
                passed=row["passed"],
                checks=row["checks"],
            )
            if row["passed"]:
                require(row["assets"] and row["checks"] == steps, "Missing evidence")
                expected["browser"] = VERSIONS[engine]
                expected |= facts(group, row.get("delivery" if group == "B" else "terminal"))
            else:
                require(
                    row["failure"] in (*steps, "unverified")
                    and row["reason"] in ("assertion", "timeout", "exception", "fixture-or-report"),
                    "Unexpected failure",
                )
                expected |= {k: row[k] for k in ("failure", "reason", "browser", "line") if k in row}
                require(
                    "line" not in row or type(row["line"]) is int and 0 < row["line"] < 500, "Invalid line"
                )
            require(row == expected, "Unexpected public fields")
        selected = {k for k, row in rows.items() if not row["passed"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("first", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--retry", type=Path, action="append", default=[])
    args = p.parse_args()
    _, metadata = lab.bind(args.matrix.resolve(strict=True))
    public = combine(metadata, args.first, args.retry)
    validate(public)
    with args.output.open("x") as dest:
        print(json.dumps(public, indent=2, sort_keys=True), file=dest)
