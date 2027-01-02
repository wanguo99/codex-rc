"""Bind startup events to 018 resources and separate artificial controls from the original errors."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

import asset_origin as driver
import asset_origin_package as package
from batch import ROOT, require
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
from rollup import tls_files
from upload_018_asset import CODES
from upload_018_console import SOURCES, REASONS
from scripts.build.common import digest

PUBLIC = ROOT / "docs/acceptance/018"
PRIOR = {
    "upload-console-B.jsonl": "6662846137eeb198b5f5822095c4c882de839efded8d2140b955aabf418b62d3",
    "upload-asset-B.jsonl": "1ec6f4bdadd0d422f3c6e1e083d01eaf2df7202986dc43b9ec21b96399699d62",
    "reconcile.json": "cb1417fc32dde4a771afbc8efd233658e2bc2eeff850383c03bf829816223729",
}
INPUTS = [
    (kind, n, touch)
    for kind, count in (("fixture", 6), ("direct", 2), ("control", 1))
    for n in range(1, count + 1)
    for touch in (False, True)
]
BOOT = sha256(b"/assets/boot.js").hexdigest()
MODES = {
    "favicon": "ERR_ABORTED",
    "aborted": "ERR_ABORTED",
    "connectionreset": "ERR_CONNECTION_RESET",
    "internetdisconnected": "ERR_INTERNET_DISCONNECTED",
}


def historical(proof):
    require(all(digest(PUBLIC / k) == v for k, v in PRIOR.items()), "Changed first observations")
    earlier = read(PUBLIC / "reconcile.json")
    require(earlier["batch"] == driver.BATCH and earlier["groups"]["B"]["run"] == proof["run"], "Other B")
    seen = []
    for name in PRIOR:
        if name.endswith(".jsonl"):
            source = [json.loads(line) for line in (PUBLIC / name).read_bytes().splitlines()]
            require(
                all(row["batch"] == driver.BATCH and row["run"] == proof["run"] for row in source),
                "Different upload",
            )
        else:
            source = [row for bundle in earlier["attempts"] for row in bundle["rows"]]
        for row in source:
            for ms, device, kind, reason in row.get("console", []):
                if kind == "asset":
                    require(
                        reason == "network" and row["group"] == "B" and row["engine"] == "chromium",
                        "Review original errors",
                    )
                    seen.append(
                        dict(
                            file=name,
                            attempt=row["attempt"],
                            case=row["case"],
                            view=row["view"],
                            device=device,
                            ms=ms,
                        )
                    )
    require([r["ms"] for r in seen] == [866, 842, 822], "Lost historical errors")
    return seen


def controls(events):
    ids = {}
    for tag, code in MODES.items():
        source, asset = ("favicon", None) if tag == "favicon" else ("asset", BOOT)
        require(events and events.pop(0)[1:] == ["control", source, asset, tag], "Wrong injection")
        stop = next((i for i, e in enumerate(events) if e[1] == "control"), len(events))
        section = events[:stop]
        del events[:stop]
        by_name = {e[1]: e[2:] for e in section}
        require(len(by_name) == len(section) and "cdpFailed" in by_name, "Missing or repeated observation")
        serial = by_name["cdpFailed"][2]
        require(type(serial) is int and serial > 0 and serial not in ids.values(), "Wrong CDP request")
        ids[tag] = serial
        expected = dict(cdpFailed=[source, asset, serial, code, code == "ERR_ABORTED"])
        if tag != "favicon":
            expected["failed"] = [source, asset, code]
        if code != "ERR_ABORTED":
            expected.update(
                console=[source, asset, "asset", "network", code], cdpError=[source, asset, serial, code]
            )
        exact(by_name, expected, "Control and browser events do not match")
    require(not events, "Extra diagnostic event")
    return ids


def validate(row, profile, allowed):
    mode, n, touch = profile
    injected = 3 if mode == "control" else 0
    counts = [row[k] for k in ("assets", "ok", "completed")]
    require(
        all(type(x) is int and 0 <= x < 512 for x in counts) and counts[0] > injected,
        "Missing resource counts",
    )
    events = row["events"]
    exact(
        row,
        dict(
            touch=touch,
            mode=mode,
            round=n,
            login=True,
            writes=0,
            assets=counts[0],
            ok=counts[1],
            completed=counts[2],
            aborted=injected,
            phase="done",
            events=events,
        ),
        "Wrong page or unfiltered data",
    )
    before = []
    in_control = False
    last = -1
    for ms, kind, source, path, *fields in events:
        require(type(ms) is int and last <= ms and 0 <= ms < 120000, "Invalid event clock")
        last = ms
        if kind == "control":
            in_control = True
        if in_control:
            continue
        require(
            source in ("asset", "favicon", "H027", "H028", "page", "icon", "api", "other")
            and (path in allowed if source == "asset" else path is None),
            "Unverified origin",
        )
        valid_codes = [*CODES, "ERR_INTERNET_DISCONNECTED", "other"]
        if kind == "http":
            require(len(fields) == 1 and type(fields[0]) is int and 100 <= fields[0] <= 599, "HTTP status")
        elif kind == "console":
            require(
                len(fields) == 3
                and fields[0] in SOURCES
                and fields[1] in REASONS
                and fields[2] in valid_codes,
                "Raw console",
            )
        elif kind in ("cdpError", "cdpFailed"):
            require(
                len(fields) == (2 if kind == "cdpError" else 3)
                and type(fields[0]) is int
                and fields[0] >= 0
                and fields[1] in valid_codes
                and (len(fields) == 2 or type(fields[2]) is bool),
                "Raw CDP",
            )
        elif kind == "failed":
            require(len(fields) == 1 and fields[0] in valid_codes, "Raw failure")
        else:
            require(kind in ("document", "crash", "exception", "socket") and not fields, "Unknown event")
        before.append([ms, kind, source, path, *fields])
    tail = events[len(before) :]
    ids = controls(tail.copy()) if injected else {}
    require(not tail or injected, "Unexpected control")
    responses = Counter(e[2] for e in before if e[1] == "http" and e[4] == 200)
    require(responses["H027"] and responses["H028"], "Initial requests not verified")
    bad = [e for e in before if e[1] != "document" and not (e[1] == "http" and e[4] == 200)]
    return dict(
        mode=mode,
        round=n,
        touch=touch,
        assets=counts[0] - injected,
        ok=counts[1],
        finished=counts[2],
        initial=responses,
        unexpected=bad,
        controlRequests=ids,
        controlEvents=tail,
        exit=int(bool(bad) or counts[0] - injected != counts[1] or counts[1] != counts[2]),
    )


def collect(sources, folder, tools, *, single_file=False):
    pins, groups = sources
    state = read(folder / "state.json")
    require(re.fullmatch("[a-f0-9]{32}", state["attempt"]), "Attempt required")
    expected = dict(
        attempt=state["attempt"],
        pins=pins,
        batch=driver.BATCH,
        tools=tools,
        fixtures=driver.FIXTURE,
        groups={},
    )
    observations = {}
    for group, (target, proof) in groups.items():
        base = folder / group / ("-".join((group, *driver.MODE)))
        out, err = base.with_suffix(".out"), base.with_suffix(".err")
        require(not err.read_bytes(), "Review browser errors")
        expected["groups"][group] = dict(
            state="finished",
            run=proof["run"],
            web=proof["frontendSha256"],
            setup=digest(base.parent / "prepare.log"),
            exit=0,
            stdout=digest(out),
            stderr=digest(err),
        )
        meta, *lines = out.read_bytes().splitlines()
        report = json.loads(meta, object_pairs_hook=unique)
        dist = target / "frontend/dist"
        tls = tls_files(dist)
        require(
            report["engine"] == "chromium"
            and report["browserVersion"] == "158.0.8127.18"
            and report["backend"] == "python"
            and "failed" not in report
            and "boundary" not in report,
            "Wrong runtime or page error",
        )
        exact({k: report[k] for k in tls}, tls, "Wrong bytes delivered")
        allowed = {
            sha256(("/" + str(p.relative_to(dist))).encode()).hexdigest()
            for p in (dist / "assets").rglob("*")
            if p.is_file()
        }
        require(BOOT in allowed, "No boot script")
        sample = []
        for line, profile, check in zip(lines, INPUTS, report["checks"], strict=True):
            touch = profile[-1]
            require(
                line.startswith(b"OBS ")
                and check["id"] == "FE3.account.scope"
                and check["input"] == ("touch" if touch else "mouse")
                and check["viewport"]
                == (dict(width=390, height=844) if touch else dict(width=1360, height=840)),
                "Incomplete boundary",
            )
            sample.append(validate(json.loads(line[4:], object_pairs_hook=unique), profile, allowed))
        observations[group] = dict(
            tls=tls,
            browser=report["browserVersion"],
            pages=sample,
            binary=proof["binarySha256"] if single_file else None,
        )
    exact(state, expected, "Changed pair or receipt")
    return dict(
        isolated=expected,
        observations=observations,
        ruleExit=max(row["exit"] for g in observations.values() for row in g["pages"]),
    )


def review(matrix, folder, packaged):
    inputs = driver.sources(matrix)
    initial = collect(inputs, folder, driver.tools())
    followup = collect(inputs, packaged, package.tools(), single_file=True)
    require(initial["isolated"]["attempt"] != followup["isolated"]["attempt"], "Reused run")
    return dict(
        issue="INT-072",
        historical=historical(inputs[1]["B"][1]),
        prior=PRIOR,
        source=initial,
        packaged=followup,
        controls=MODES,
        boot=BOOT,
        assessor=digest(Path(__file__)),
        ruleExit=max(initial["ruleExit"], followup["ruleExit"]),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("packaged", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    result = review(a.matrix.resolve(strict=True), a.folder, a.packaged)
    if a.check:
        exact(read(a.output), result, "Changed diagnostics")
    else:
        with a.output.open("x") as f:
            print(json.dumps(result, indent=2, sort_keys=True), file=f)
    print("INT-072", result["source"]["ruleExit"], result["packaged"]["ruleExit"])
    raise SystemExit(result["ruleExit"])
