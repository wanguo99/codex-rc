"""Validate native counts, privilege changes and both actual time origins on 023 H064."""

import argparse
import json
from pathlib import Path
import re

from batch import require
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
import quota_service_023 as driver
import quota_service_023_revoke as control
from scripts.build.common import digest


def checks(rows):
    require(len(rows) == 12, "Incomplete service probe")
    concurrent = rows[1]
    points = [
        concurrent["secondHeadersMs"],
        concurrent["releaseMs"],
        concurrent["bothMs"],
        rows[2]["atMs"],
        rows[3]["atMs"],
        rows[5]["atMs"],
        rows[5]["endMs"],
        rows[6]["atMs"],
        rows[6]["endMs"],
    ]
    require(
        all(type(t) is int and 0 <= t < 90000 for t in points) and sorted(points) == points,
        "Wrong request timing",
    )
    sent, released, replied, _, _, earlier, earlier_end, later, _ = points
    require(
        sent < released and earlier >= 30000 and earlier_end < released + 30000 and later >= replied + 30000,
        "Windows do not distinguish request from reply",
    )
    require(type(rows[10]["inFlight"]) is int and 400 <= rows[10]["inFlight"] <= 599, "Late read succeeded")
    expected = [
        dict(case="foreign-cold", status=404, native=0),
        dict(
            case="concurrent", requests=2, native=1, secondHeadersMs=sent, releaseMs=released, bothMs=replied
        ),
        dict(case="repeat-1", native=1, atMs=points[3]),
        dict(case="repeat-2", native=1, atMs=points[4]),
        dict(case="foreign-hot", status=404, native=1),
        dict(case="start-plus-30", atMs=earlier, endMs=earlier_end, native=1, same=True),
        dict(case="reply-plus-30", atMs=later, endMs=points[8], native=2, same=False),
        dict(case="native-switch", newEpoch=True, native=3),
        dict(case="rpc-refused", status=200, available=False, requests=3, native=4),
        dict(case="signed-out", status=401, native=4),
        dict(case="disabled", inFlight=rows[10]["inFlight"], after=401, hidden=True, native=5),
        dict(case="complete", native=5, writes=0),
    ]
    exact(rows, expected, "Changed H064 result or unsafe fields")


def disabled(rows):
    require(len(rows) == 3, "Incomplete revocation probe")
    before, held, after = rows
    for sample in (before, after):
        require(
            sample["code"] in ("AUTH_REQUIRED", "SESSION_REQUIRED", "HTTP_401"),
            "Unknown authentication refusal",
        )
    require(
        type(held["pendingAfterDisable"]) is bool and type(held["socketAccepted"]) is bool,
        "Expected actual close observations",
    )
    require(
        type(held["status"]) is int
        and (held["status"], held["code"])
        in (
            (503, "TARGET_READ_UNAVAILABLE"),
            (409, "STALE_SCOPE"),
            (401, "AUTH_REQUIRED"),
            (401, "SESSION_REQUIRED"),
            (401, "HTTP_401"),
            (403, "HTTP_403"),
        ),
        "Review new in-flight refusal",
    )
    exact(
        rows,
        [
            dict(case="signed-out", status=401, code=before["code"], requestIdPresent=True, native=0),
            dict(
                case="in-flight",
                status=held["status"],
                code=held["code"],
                requestIdPresent=True,
                pendingAfterDisable=held["pendingAfterDisable"],
                socketAccepted=held["socketAccepted"],
                native=1,
            ),
            dict(case="after", status=401, code=after["code"], requestIdPresent=True, native=1, writes=0),
        ],
        "Unexpected in-flight refusal or unsafe fields",
    )


def evidence(group, raw, *, revoke=False):
    require(group in ("B", "D"), "Unknown group")
    lines = raw.splitlines()
    require(len(lines) >= 4, "Missing service log")
    if group == "B":
        require(
            lines[0] == "Codex RC configuration is valid."
            and re.fullmatch("HTTPS certificate SHA-256: [a-f0-9]{64}", lines[1])
            and lines[-2] == "INT packaged",
            "Missing B startup and shutdown",
        )
        del lines[:2]
        del lines[-2]
    require(
        lines.pop()
        == f"PASS: {7 if revoke else 11} v2 HTTP operations validated against the reference route models",
        "Incomplete model validation",
    )
    require(all(line.startswith("Q23 ") for line in lines), "Unrecognized log content")
    rows = [json.loads(line[4:], object_pairs_hook=unique) for line in lines]
    (disabled if revoke else checks)(rows)
    return rows


def archive(inputs, folder, *, revoke=False):
    pins, groups = inputs
    source = folder / "src"
    tools = (
        driver.FILES
        | driver.lab.HELPERS
        | {driver.PROBE: digest(Path(driver.__file__).with_name(driver.PROBE))}
    )
    module = control if revoke else driver
    entry = Path(module.__file__)
    if revoke:
        tools[entry.name] = digest(entry)
    require(all(digest(source / k) == v for k, v in tools.items()), "Changed fixtures")
    require((source / "reconcile_state.py").read_bytes() == driver.startup(), "Unexpected Python startup")
    private = read(folder / "result.json")
    require(re.fullmatch("[a-f0-9]{32}", private["attempt"]), "Wrong run ID")
    metadata = dict(
        attempt=private["attempt"],
        pins=pins,
        batch=driver.BATCH,
        tool=digest(entry),
        probe=tools[entry.name if revoke else driver.PROBE],
        rows={},
    )
    records = {}
    for group, (_, proof) in groups.items():
        output, err = folder / (group + ".out"), folder / (group + ".err")
        require(not err.read_bytes(), "Review service errors")
        records[group] = evidence(group, output.read_text(), revoke=revoke)
        metadata["rows"][group] = dict(
            state="finished",
            run=proof["run"],
            binary=proof["binarySha256"],
            exit=0,
            output=digest(output),
            errors=digest(err),
        )
    exact(private, metadata, "Changed suite or group")
    return dict(
        metadata,
        observations=records,
        fixtures=tools,
        startup=digest(source / "reconcile_state.py"),
        runner=digest(Path(driver.lab.__file__)),
        receipt=digest(folder / "result.json"),
    )


def assess(original, repeated):
    """INT-100 is specific to loss of Web login while the limits reply is held."""
    require(original["attempt"] != repeated["attempt"], "Reused attempt")
    require(
        set(original["observations"]) == set(repeated["observations"]) == {"B", "D"},
        "Need both programs in both attempts",
    )
    by_group = {}
    for group in "BD":
        first = original["observations"][group]
        second = repeated["observations"][group]
        checks(first)
        disabled(second)
        a, b = first[10]["inFlight"], second[1]["status"]
        by_group[group] = dict(
            primaryStatus=a,
            revocationStatus=b,
            revocationCode=second[1]["code"],
            primaryExit=int(a != 401),
            revocationExit=int(b != 401),
            ruleExit=int(a != 401 or b != 401),
        )
    return dict(
        issue="INT-100",
        scenario="web-user-disabled-with-native-limits-read-in-flight",
        expectedStatus=401,
        groups=by_group,
        sameAcrossPrograms=(by_group["B"] == by_group["D"]),
        sameStatusOnRepeat=all(d["primaryStatus"] == d["revocationStatus"] for d in by_group.values()),
        ruleExit=max(d["ruleExit"] for d in by_group.values()),
    )


def combined(matrix, folder, revoke):
    inputs = driver.candidate(matrix)
    original = archive(inputs, folder)
    repeated = archive(inputs, revoke, revoke=True)
    return dict(
        primary=original,
        revocation=repeated,
        decision=assess(original, repeated),
        assessor=digest(Path(__file__)),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("revocation", type=Path)
    p.add_argument("archive", type=Path)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    data = combined(a.matrix.resolve(strict=True), a.folder, a.revocation)
    if a.check:
        exact(read(a.archive), data, "Wrong H064 receipt")
    else:
        with a.archive.open("x") as f:
            print(json.dumps(data, indent=2, sort_keys=True), file=f)
    for k, v in data["decision"]["groups"].items():
        print(
            "INT-100",
            k,
            v["primaryStatus"],
            v["revocationStatus"],
            v["revocationCode"],
            "ruleExit",
            v["ruleExit"],
        )
    raise SystemExit(data["decision"]["ruleExit"])
