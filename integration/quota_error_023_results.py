"""Bind the strict replay to the original B and D binaries and report INT-100 separately."""

from argparse import ArgumentParser
import json
from pathlib import Path

from batch import ROOT, git, require
from candidate_controls import bound
from order_023_seen_results import read
from preflight_probe_report import exact
import quota_error_023 as probe
import quota_service_023_results as original
from scripts.build.common import digest

REFERENCE = ROOT / "docs/acceptance/023/quota-service.json"
DOC = REFERENCE.with_name("quota-error.json")


def verify(rows):
    require(len(rows) == 4, "Incomplete INT-102 controls")
    original.disabled(rows[:3])
    for row in rows[:3]:
        require((row["status"], row["code"]) in probe.DETAILS, "Unreviewed refusal")
    exact(
        rows[3],
        dict(case="strict", marked=True, checked=3, distinct=True, exactFields=True, publicDetail=True),
        "Incomplete shape or sentinel checks",
    )


def prior():
    for path in (
        REFERENCE,
        Path(original.control.__file__),
        Path(original.driver.__file__),
        Path(original.__file__),
        Path(original.__file__).with_name(original.driver.PROBE),
    ):
        require(
            path.read_bytes() == git(ROOT, "show", probe.ORIGINAL + ":" + str(path.relative_to(ROOT))),
            "Changed original H064 evidence or harness",
        )
    return read(REFERENCE)


def assess(previous, current):
    initial, cold = previous["primary"], previous["revocation"]
    require(len({initial["attempt"], cold["attempt"], current["attempt"]}) == 3, "Reused attempt")
    require(set(current["observations"]) == {"B", "D"}, "Missing group")
    decision = {}
    for group, rows in current["observations"].items():
        verify(rows)
        for prior_run in (initial, cold):
            for key in ("binary", "run"):
                exact(current["rows"][group][key], prior_run["rows"][group][key], "Changed service")
        decision[group] = dict(
            strictChecks=3,
            strictExit=0,
            inFlight=rows[1]["status"],
            previousInFlight=[
                initial["observations"][group][10]["inFlight"],
                cold["observations"][group][1]["status"],
            ],
            loginLossExit=int(rows[1]["status"] != 401),
        )
    return decision


def report(matrix, folder):
    old = prior()
    cold = folder / "src" / probe.COLD
    require(digest(cold) == digest(Path(original.control.__file__)), "Changed cold control")
    evidence = bound(original.evidence, disabled=verify)
    collect = bound(original.archive, control=probe, evidence=evidence)
    live = collect(original.driver.candidate(matrix), folder, revoke=True)
    result = assess(old, live)
    return dict(
        issue="INT-102",
        previousCommit=probe.ORIGINAL,
        previousReceipt=digest(REFERENCE),
        cold=digest(cold),
        live=live,
        groups=result,
        strictExit=0,
        loginLossIssue="INT-100",
        loginLossExit=max(r["loginLossExit"] for r in result.values()),
        assessor=digest(Path(__file__)),
    )


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    receipt = report(args.matrix.resolve(strict=True), args.folder)
    if args.output:
        with args.output.open("x") as f:
            print(json.dumps(receipt, indent=2, sort_keys=True), file=f)
    else:
        exact(read(DOC), receipt, "Different INT-102 receipt")
    print("INT-102", receipt["strictExit"], "INT-100", receipt["loginLossExit"])
    raise SystemExit(max(receipt["strictExit"], receipt["loginLossExit"]))
