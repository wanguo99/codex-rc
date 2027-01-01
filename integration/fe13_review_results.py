"""IT501. Verify both original FE13 checks and the distinct INT-104 polling failures."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import FE, ROOT, git, require
from candidate_controls import bound
from decision_service_results import load, unique
import fe13_review as driver
import fe13_review_poll as poll
from preflight_probe_report import exact
from priority_018_web import outcome
from receipt_023 import DOC
from scripts.build.common import digest

REPORT = DOC / "fe13-review.json"
ORIGIN = "539f609e72e65d46df1319c05300ba4623e93d87"
FIX = "7dfd8fa5e4bf86735bc2af01ea8df7243fe6de3b"
IDS = {"FE13-I113": ["W19-491", "W19-495", "W19-499", "W19-503"], "FE13-I114": ["W24-781"]}
FAILURE = "Cached check error returned before H006 completed"
SUITES = driver.SUITES | poll.SUITES


def lineage(inputs):
    front = inputs["pins"][FE]
    for pin in (ORIGIN, FIX):
        require(git(ROOT, "merge-base", pin, front).decode().strip() == pin, "Wrong ancestor")
    for name in (
        *driver.ORIGINAL,
        "src/features/tasks/PlanWindow.vue",
        "src/features/settings/UpdatePolicy.vue",
        "src/features/settings/useServiceUpdates.ts",
    ):
        pin = ORIGIN if name.endswith("PlanWindow.vue") else FIX
        require(
            sha256(git(ROOT, "show", pin + ":rust-frontend/" + name)).hexdigest() == inputs["files"][name],
            "Review changed handoff",
        )
    rows = git(ROOT, "show", front + ":docs/progress/frontend-fe13-issues.jsonl").splitlines()
    mapped = {}
    for item in map(json.loads, rows):
        issue = item["issue"]
        if issue in IDS:
            exact(item["ids"], IDS[issue], "Changed historical input")
            require(issue not in mapped, "Repeated issue")
            mapped[issue] = dict(features=item["features"], interactions=item["ids"])
    require(set(mapped) == set(IDS), "Missing historical issue")
    return dict(plan=ORIGIN, handoff=FIX, issues=mapped)


def base(data):
    version = data["version"]
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version), "Invalid browser")
    return dict(version=version, stage="complete", pageErrors=0)


def controls(rows):
    plan, update = rows
    require(plan["version"] == update["version"], "Mixed engines")
    exact(
        plan,
        dict(
            base(plan),
            initial=[816, 60, 448, 455],
            small=[944, 60, 320, 210],
            modified=[768, 60, 472, 479],
            unconsumed=[10, 10],
            prevented=29,
            focus=True,
            draft=True,
            writes=0,
        ),
        "Different plan boundaries, key handling or side effects",
    )
    sample = update["duringPoll"]
    require(
        len(sample) == 3 and all(type(b) is bool for b in sample) and not sample[0], "Unexpected feedback"
    )
    exact(
        update,
        dict(
            base(update),
            rejected=[False, True, False],
            poll="GET",
            duringPoll=sample,
            changed=[True, 0],
            beforeConsent=[False, True, 2],
            actions=["configure"] * 3,
            distinct=3,
            reads=2,
            install=False,
        ),
        "Changed update behavior",
    )
    return int(sample[2])


def additional(rows, failed):
    for n, (name, row) in enumerate(zip(("cached", "empty", "wall"), rows, strict=True), 1):
        cached = name != "empty"
        if name == "wall":
            require(type(row["waitMs"]) is int and 0 < row["waitMs"] <= 36000, "Missing normal clock")
        for field in ("inFlight", "after"):
            state = row[field]
            require(
                len(state) == 3
                and all(type(x) is bool for x in state)
                and not state[0]
                and (cached or not state[2]),
                "Missing feedback or impossible cached value",
            )
        exact(
            row,
            dict(
                base(row),
                name=name,
                before=[True, False, cached],
                status=409,
                refused=[False, True, False],
                waitMs=row["waitMs"] if name == "wall" else None,
                inFlight=row["inFlight"],
                sameRevision=True,
                after=row["after"],
                confirmed=True,
                unchanged=True,
                actions=["GET", "configure", "configure", "GET"],
                installed=False,
            ),
            "Incomplete same-revision control",
        )
        require(row["inFlight"][2] == (n in failed), "Dropped or misattributed INT-104")
    require(len({row["version"] for row in rows}) == 1, "Mixed polling engines")


def parse(suite, text, code):
    require(type(code) is int and code in (0, 1), "Invalid child exit")
    totals = bound(outcome, SUITES=SUITES)(suite, text, code)
    require(text.splitlines().count(f"1..{len(SUITES[suite])}") == 1, "Wrong plan")
    sections = text.split("# Subtest: ")[1:]
    require(len(sections) == len(SUITES[suite]), "Changed TAP sections")
    samples = []
    failed = totals.get("failedTests", [])
    for n, (section, name) in enumerate(zip(sections, SUITES[suite], strict=True), 1):
        require(section.splitlines()[0] == name, "Changed input")
        if n in failed:
            require(
                suite == "poll"
                and f"    {FAILURE}\n" in section
                and "  code: 'ERR_ASSERTION'" in section
                and "  expected: false" in section
                and "  actual: true" in section,
                "Review new failure before publishing",
            )
        events = re.findall(r"^# OBS (.+)$", section, re.M)
        require(len(events) == int(suite != "original"), "Missing or duplicate observation")
        if events:
            samples.append(json.loads(events[0], object_pairs_hook=unique))
    result = dict(counts=totals, samples=samples)
    if suite == "control":
        result["pollExit"] = controls(samples)
    if suite == "poll":
        additional(samples, failed)
        result["pollExit"] = int(bool(failed))
    return result


def collect(module, metadata, folder):
    data = load(folder / "run.json")
    expected = {}
    receipts = {}
    for engine in module.ENGINES:
        for suite in module.SUITES:
            key = engine + "-" + suite
            entry = data["rows"][key]
            require(re.fullmatch(r"[0-9a-f]{32}", entry["attempt"]), "Wrong attempt ID")
            code = entry["exit"]
            path = folder / (key + ".log")
            row = dict(
                engine=engine,
                suite=suite,
                state="failed" if code else "finished",
                attempt=entry["attempt"],
                exit=code,
                log=digest(path),
            )
            expected[key] = row
            receipts[key] = row | parse(suite, path.read_text(), code)
    exact(data, dict(metadata, rows=expected), "Mixed journal or missing attempt")
    return dict(journal=digest(folder / "run.json"), rows=receipts)


def report(matrix, first, second):
    _, metadata = driver.inputs(matrix)
    provenance = lineage(metadata)
    primary = collect(driver, metadata, first)
    detail = dict(metadata, runner=digest(Path(poll.__file__)), fixture=digest(poll.EXTRA))
    followup = collect(poll, detail, second)
    rows = primary["rows"] | followup["rows"]
    require(len({row["attempt"] for row in rows.values()}) == 7, "Reused attempt")
    require(
        rows["chromium-control"]["samples"][0]["version"] == rows["chromium-poll"]["samples"][0]["version"],
        "Different Chromium",
    )
    return dict(
        inputs=metadata,
        lineage=provenance,
        suites=SUITES,
        primary=primary,
        followup=followup,
        polling={k: detail[k] for k in ("runner", "fixture")},
        issue="INT-104",
        tests=sum(row["counts"]["tests"] for row in rows.values()),
        failed=sum(row["counts"]["fail"] for row in rows.values()),
        ruleExit=max(row.get("pollExit", 0) for row in rows.values()),
        assessor=digest(Path(__file__)),
    )


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("first", type=Path)
    cli.add_argument("second", type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    result = report(args.matrix.resolve(strict=True), args.first, args.second)
    if args.output:
        with args.output.open("x") as stream:
            print(json.dumps(result, indent=2), file=stream)
    else:
        exact(load(REPORT), result, "Changed FE13 review")
    print(result["tests"], "inputs", result["failed"], "failed, INT-104", result["ruleExit"])
    raise SystemExit(result["ruleExit"])
