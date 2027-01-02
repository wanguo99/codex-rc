"""Keep the 010 report-loss control, later successful inputs and the 018 service failure separate."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from batch import BE, ROOT, git, require
from message_states import unique
from order_023_results import read_row
from order_023_seen_results import markers, read
from preflight_probe_report import exact
import rank_confirm as rank
import rank_confirm_probe as fixture
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import sort_failure_origin as driver

PUBLIC = ROOT / "docs/acceptance"
WRAPPER = "dfab511936ab01cc17f52320feef892fa461d60028a306a6e74f720c1afec1f9"
SERVICE = "e075b1468ec4138eec8a44cece66707f23d570a5628c90d1814a0adffd089694"


def control(body):
    original = fixture.projected()[fixture.JS]
    failed = dict(exit=1, uncaught=True, initial=True, waitResponse=True, pageClosed=True, stderrPresent=True)
    reported = dict(chromium=True, beforeLogin=True, atNavigation=True, browser=rank.BROWSER)
    exact(
        body,
        dict(
            node="v22.23.5",
            tool=digest(Path(driver.__file__)),
            source=fixture.PINS,
            versions={"playwright": "1.65.0", "playwright-core": "1.65.0"},
            lock=sha256(git(ROOT, "show", fixture.PINS + ":rust-frontend/package-lock.json")).hexdigest(),
            original=dict(script=fixture.PROJECTED, bytes=0, **failed),
            guard=dict(
                script=sha256(driver.guard(original)).hexdigest(),
                bytes=232,
                report=reported,
                **{k: v if k == "exit" else False for k, v in failed.items()},
            ),
        ),
        "Report-loss control changed",
    )
    return body


def history():
    source = PUBLIC / "010/rank-confirm.json"
    require(digest(source) == WRAPPER, "Different historical receipt")
    original = read(source)
    rank.check(original)
    return {
        k: dict(
            phase=(case := original["attempts"][k][rank.CASE])["phase"],
            parentExit=case["row"]["exit"],
            stdoutBytes=case["bytes"],
            parentStderr=case["stderr"],
            node=case["trace"]["child"] if case["trace"] else None,
        )
        for k in rank.FOLDERS
    }


def paired(folder, number, groups):
    archive = PUBLIC / number / "order"
    run = read(archive / "runs.json")["attempts"]["confirm"]
    require(
        run["source"] == digest(folder / "run.json") and run["journal"] == digest(folder / "attempts.jsonl"),
        "Wrong paired input",
    )
    timing = read(archive / "timing.json")
    rows = [
        json.loads(line, object_pairs_hook=unique)
        for line in (archive / "paired.jsonl").read_bytes().splitlines()
    ]
    selected = [r for r in rows if r["attempt"] == run["attempt"]]
    require(
        [(r["group"], r["case"], r["engine"], r["view"]) for r in selected]
        == [(g, c, *rank.SCREEN) for g in groups for c in ("clients", rank.CASE)],
        "Missing pilot or confirmation",
    )
    records = {}
    for row in selected:
        label = "-".join(row[key] for key in ("group", "case", "engine", "view"))
        raw = folder / "private" / label
        require(
            digest(raw.with_suffix(".trace")) == row["trace"]
            and digest(raw.with_suffix(".out")) == row["raw"]
            and raw.with_suffix(".err").read_bytes() == b"RC_NODE [0, true, []]\n"
            and row["state"] == "passed",
            "Wrong attempt or unexpected diagnostic",
        )
        detail = read_row(folder, row)
        if row["case"] == rank.CASE:
            if number == "022":
                expected = timing["confirm"][label]["tail"]
            else:
                [match] = [r for r in timing["observations"]["confirm"] if r["input"] == label]
                expected = match["tail"]
            exact(detail["tail"], expected, "Changed readback order")
            records[row["group"]] = dict(
                trace=row["trace"],
                nodeExit=row["nodeExit"],
                nodeOutput=row["nodeOutput"],
                dropped=expected[0][3],
                pageResponses=[e[3] for e in expected[2:6] if e[2] == "response"],
                fixtureResponses=[e[3] for e in expected[6:] if e[2] == "response"],
            )
    return records


def failed_case(lines, asset):
    table = markers(lines, 1)
    require(
        [t["state"] for t in table] == ["failed"] + ["not-run"] * 7
        and lines[0] == "Python saved"
        and f"AssertionError [ERR_ASSERTION]: visible reply did not reach markSeen in /assets/{asset}"
        in lines
        and any(line.endswith("/rust_order_seen.mjs:83:16)") and "at readTwice (" in line for line in lines)
        and any(line.endswith("/rust_order_seen.mjs:207:3)") and "at async run (" in line for line in lines)
        and lines[-1] == "rust_diff.CheckFailed: ('Chromium', 'read-twice')",
        "Other service, phase or failure",
    )
    return table


def seen(root):
    archive = PUBLIC / "018/service-full-D.json"
    require(digest(archive) == SERVICE, "Different service receipt")
    service = read(archive)
    original, repeat = service["results"]["attempts"]["order_seen"]
    result = dict(batch=service["batch"], run=service["run"], web=service["web"])
    for folder, receipt, expected in (
        (root / "expanded-D", original, ("initial", 1, 4, 201)),
        (root / "repeat-D-input-order", repeat, ("repeat", 0, 1, 2)),
    ):
        [source] = [s for s in service["sources"] if s["source"] == digest(folder / "service.json")]
        require(
            (receipt["mode"], receipt["exit"], source["jobs"], len(source["order"])) == expected
            and source["mode"] == receipt["mode"]
            and source["log"] == digest(folder / "result.log")
            and "order_seen" in source["order"],
            "Wrong service or attempt",
        )
        lab = folder / "lab"
        dist = lab / "frontend/dist"
        [asset] = (dist / "assets").glob("sessionPreferences-*.js")
        require(manifest(dist)["sha256"] == result["web"] and b"markSeen" in asset.read_bytes(), "Wrong Web")
        for script in ("rust_order_seen.mjs", "test_rust_order_seen.py"):
            require(
                (lab / "scripts" / script).read_bytes()
                == git(ROOT, "show", service["pins"][BE] + ":scripts/" + script),
                "Changed browser or service fixture",
            )
        path = folder / "captures/order_seen.log"
        capture = path.with_suffix(".json")
        require(digest(path) == receipt["log"], "Changed log")
        lines = path.read_text().splitlines()
        if receipt["exit"]:
            require(not capture.exists(), "Unexpected failure samples")
            cases = failed_case(lines, asset.name)
        else:
            require(digest(capture) == receipt["capture"], "Wrong success samples")
            cases = markers(lines, 0, checked=10)
        result[receipt["mode"]] = dict(
            jobs=source["jobs"],
            receipt=receipt,
            suiteCount=len(source["order"]),
            asset=digest(asset),
            cases=cases,
        )
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("refused", "root018", "confirm022", "confirm023", "output"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    report = dict(
        attempts010=history(),
        isolatedRefusal=control(read(args.refused / "refused/run.json")),
        orderSeen018=seen(args.root018),
        confirm022=paired(args.confirm022, "022", "B"),
        confirm023=paired(args.confirm023, "023", "BD"),
    )
    with args.output.open("x") as stream:
        print(json.dumps(report, indent=2), file=stream)
