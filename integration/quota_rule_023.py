"""INT-060: separate transport, business starts, and requests from a new document."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, git, require
from decision_service_results import load
from import_022_results import exact
import quota_body_023_results as original
import quota_limit_023 as probe
import receipt_023 as batch
from rollup import tls_files
from scripts.build.common import digest

BEFORE = "32352913820ec182ea2ac2e984ce420ac91b7d95"
LIMIT = 30000
# W20-059 gives the live request its own deadline, distinct from the business interval.
DEADLINE = 12000
CUT = b"ERROR:    ASGI callable returned without completing response.\n"
ARCHIVE = batch.DOC / "quota-rule.json"


def classify(*, retry_ms=None, next_ms=None):
    """Offsets from the original start. Only attribute a retry to a live read after a transport cut."""
    for ms in (retry_ms, next_ms):
        require(ms is None or type(ms) is int and ms >= 0, "Invalid dispatch time")
    if retry_ms is not None:
        require(next_ms is None or next_ms > retry_ms, "Unordered attempts")
        if retry_ms >= DEADLINE:
            return "outside-live-window"
    if next_ms is None:
        return "single-retry-compatible" if retry_ms is not None else "no-recovery-observed"
    if next_ms < LIMIT:
        return "extra-dispatch" if retry_ms is not None else "early-restart"
    return "restart-at-or-after-gate"


def prior():
    # Read immutable evidence, including failures. Refuse a newer run with the same label.
    files = (
        "quota-body.json",
        "quota-source.json",
        "quota/runs.json",
        "quota/paired.jsonl",
        "quota/requests.json",
    )
    for name in files:
        path = batch.DOC / name
        require(
            path.read_bytes() == git(ROOT, "show", BEFORE + ":" + str(path.relative_to(ROOT))),
            "Changed prior run",
        )
    pins = batch.fixed("023")
    require(original.interval(pins["main"]) == LIMIT, "Review W20-057")
    source, body = load(batch.DOC / files[1]), load(batch.DOC / files[0])
    run = load(batch.DOC / files[2])
    records = list(map(json.loads, (batch.DOC / files[3]).read_text().splitlines()))
    traces = load(batch.DOC / files[4])
    require(
        source["totals"]["pass"] == 18
        and source["pins"] == run["pins"] == pins
        and source["batch"] == run["batch"] == batch.ID
        and source["run"] == run["groups"]["B"]["run"]
        and run["attempts"]["firefox"]["state"] == "failed",
        "Unmatched source controls",
    )
    results = []
    for view, one in zip(original.VIEWS, body["rows"], strict=True):
        exact(one["intervals"], original.measurements(one["events"]))
        require(
            one["view"] == view and one["pins"] == pins and one["run"] == source["run"], "Wrong body case"
        )
        (cut, restored) = [r for r in records if r["view"] == view and r["case"] != "clients"]
        (failed, observed) = [r for r in traces if r["view"] == view]
        for row, trace in ((cut, failed), (restored, observed)):
            require(
                row["attempt"] == trace["attempt"] == run["attempts"]["firefox"]["attempt"]
                and row["case"] == trace["case"]
                and row["state"] == trace["state"]
                and row["refresh"]["events"]["disconnected"] == 1,
                "Mismatched observer",
            )
        counts = restored["refresh"]["events"]
        gap = counts["quotaAt2"] - counts["quotaAt1"]
        require(
            cut["case"] == "nav-cut"
            and cut["exit"] == 1
            and cut["reason"] == "timeout"
            and failed["quota"]["original"] == [31]
            and not failed["quota"]["afterReload"]
            and restored["case"] == "nav-disconnect"
            and restored["exit"] == 0
            and observed["quota"]["original"] == [31, 147]
            and observed["quota"]["afterReload"] == [164]
            and counts["quotaInterval"] == gap,
            "Keep original timeouts and separate document boundaries",
        )
        ms = one["intervals"]["pageMs"]
        results.append(
            dict(
                view=view,
                bodyAttempt=one["attempt"],
                navigationAttempt=cut["attempt"],
                original10sExit=cut["exit"],
                liveMs=ms,
                live=classify(retry_ms=ms),
                reconnectMs=gap,
                reconnect=classify(next_ms=gap),
                excludedAfterReload=observed["quota"]["afterReload"],
            )
        )
    return results


def evaluate(events):
    expected = dict(
        closes=0, opens=1, cuts=2, navigations=0, dispatches=3, held=2, cancelled=0, serviceReads=3
    )
    marks = {
        "open1",
        "request1",
        "trigger",
        "request2",
        "request3",
        "secondMs",
        "thirdMs",
        "networkSecondMs",
        "networkThirdMs",
        "nativeReads",
    }
    require(set(events) == expected.keys() | marks, "Unexpected browser evidence")
    require(all(type(v) is int and v >= 0 for v in events.values()), "Bad counter")
    exact({k: events[k] for k in expected}, expected)
    require(
        events["request1"] <= events["trigger"] < events["request2"] < events["request3"]
        and events["nativeReads"] in (1, 2, 3)
        and 0 < events["networkSecondMs"] < events["networkThirdMs"]
        and 0 < events["secondMs"] < events["thirdMs"],
        "Unordered cuts or missing native call",
    )
    # Only the page clock determines the gate. Do not subtract values from different clocks.
    return classify(retry_ms=events["secondMs"], next_ms=events["thirdMs"])


def archive(matrix, directory):
    pins, _, target, info = probe.body.sources(matrix)
    copies = probe.fixtures()
    assets = tls_files(target / "frontend/dist")
    rows = []
    for view, (width, height, method) in original.VIEWS.items():
        folder = directory / view
        probe.body.verify(folder / "src", info)
        record = load(folder / "run.json")
        require(re.fullmatch("[0-9a-f]{32}", record["attempt"]), "Invalid run ID")
        for name, content in copies.items():
            require((folder / "src" / name).read_bytes() == content, "Changed control")
        exact(
            record,
            dict(
                batch=batch.ID,
                group="B",
                case="body",
                view=view,
                engine="firefox",
                pins=pins,
                attempt=record["attempt"],
                run=info["run"],
                web=info["frontendSha256"],
                fixtures={k: sha256(v).hexdigest() for k, v in copies.items()},
                runner=digest(Path(probe.__file__)),
                log=digest(folder / "body.out"),
                errors=digest(folder / "body.err"),
                exit=0,
            ),
        )
        require((folder / "body.err").read_bytes() == CUT * 2, "Unexpected diagnostic")
        data = load(folder / "body.out")
        require(
            data["backend"] == "python"
            and data["engine"] == "firefox"
            and data["case"] == "body"
            and re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", data["browserVersion"])
            and not {"failed", "boundary", "rejected", "kind"}.intersection(data),
            "Browser failure",
        )
        exact({k: data[k] for k in assets}, assets)
        expected = [
            ("W20-057.double-cut", probe.PREFIX + "mjs:84"),
            ("FE3.account.scope", original.CHECKS["FE3.account.scope"]),
        ]
        for item, (name, location) in zip(data["checks"], expected, strict=True):
            exact(
                [item[k] for k in ("id", "check", "viewport", "input")],
                [name, location, dict(width=width, height=height), method],
            )
        verdict = evaluate(data["events"])
        rows.append(
            dict(
                record,
                record=digest(folder / "run.json"),
                browser=data["browserVersion"],
                checks=[key for key, _ in expected],
                events=data["events"],
                verdict=verdict,
                ruleExit=int(verdict != "restart-at-or-after-gate"),
            )
        )
    require(len({r["attempt"] for r in rows}) == 2, "Repeated attempt")
    return dict(
        partial=True,
        rule="W20-057",
        gateMs=LIMIT,
        deadlineMs=DEADLINE,
        priorCommit=BEFORE,
        controls=prior(),
        matrix=digest(original.MATRIX),
        assets=assets,
        doubleCut=rows,
    )


def status(result):
    rows = result["doubleCut"]
    controls = result["controls"]
    exact([r["view"] for r in rows], list(original.VIEWS))
    exact([r["view"] for r in controls], list(original.VIEWS))
    codes = []
    for row, old in zip(rows, controls, strict=True):
        verdict = evaluate(row["events"])
        exact(row["verdict"], verdict)
        exact(row["ruleExit"], int(verdict != "restart-at-or-after-gate"))
        exact(old["live"], classify(retry_ms=old["liveMs"]))
        exact(old["reconnect"], classify(next_ms=old["reconnectMs"]))
        codes.extend(
            (
                row["ruleExit"],
                old["live"] != "single-retry-compatible",
                old["reconnect"] != "restart-at-or-after-gate",
            )
        )
    return int(any(codes))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("directory", type=Path)
    cli.add_argument(
        "--output", type=Path, help="Write a new file. By default compare to the committed receipt."
    )
    args = cli.parse_args()
    result = archive(args.matrix.absolute(), args.directory.absolute())
    code = status(result)
    if args.output:
        with args.output.open("x") as stream:
            print(json.dumps(result, indent=2), file=stream)
    else:
        exact(load(ARCHIVE), result)
    for row in result["doubleCut"]:
        print(row["view"], row["verdict"], row["ruleExit"])
    raise SystemExit(code)
