"""Check the 018 C pre-login failures against the exact paired journals and browser streams."""

import argparse
import json
from pathlib import Path
import re

from batch import ROOT, read_pins, require
import login_origin
import login_origin_loss as loss
import login_origin_marker as marker
from order_023_seen_results import read
from preflight_probe_report import exact
import replay_evidence
import replay_trace
from scripts.build.common import digest

OLD = ROOT / "docs/acceptance/018/priority-order.jsonl"
ARCHIVE = ROOT / "docs/acceptance/023/login-origin.json"
DRIVERS = {"run": login_origin, "marker": marker, "loss": loss, "recorded": loss}
ALLOWED = {"begin", "loaded", "cutSession", "cutDeployment", "cutChunk", "loginReturned"}
ALLOWED.update("login-state-" + name for name in ("absent", "ready", "hidden", "disabled"))


def states(lines):
    marks = []
    for line in lines:
        tag, value = line.split()
        require(tag in ALLOWED and re.fullmatch("[0-9]{13}", value), "Unknown login event")
        if not marks:
            require(tag == "begin", "Missing start")
            start = int(value)
        else:
            require(tag != "begin" and int(value) - start >= marks[-1][0], "Duplicate or unordered start")
        marks.append([int(value) - start, tag])
    require(sum(t == "loaded" for _, t in marks) == 1, "Missing page load")
    return marks


def network(trace):
    """Keep startup reads and all login requests, including failures after headers."""
    calls = {}
    submitted = False
    for time, device, kind, *data in replay_trace.check(trace):
        if submitted and device != 1:
            continue
        if kind == "request":
            identity, api = data
            if submitted and api != "H020":
                continue
            require(device == 1 and api in {"H027", "H028", "H020"}, "Unexpected pre-login traffic")
            calls[identity] = dict(request=identity, api=api, start=time)
            submitted |= api == "H020"
        elif kind in {"response", "failed"} and data[0] in calls:
            call = calls[data[0]]
            if kind == "response":
                call.update(status=data[1], headers=time)
            else:
                call.update(failed=time)
    return list(calls.values())


def historical(folder, run):
    require(
        digest(OLD) == "ddd5b3aef357167d33d9e0b9c1cccd6b2d87b9d1f720bf2607553e2bb4803cba", "Changed original"
    )
    pilot, original = map(json.loads, OLD.read_text().splitlines()[:2])
    require(
        pilot["attempt"] == original["attempt"]
        and pilot["failure"] == "FE7-reconnect"
        and original["run"] == run
        and original["state"] == "timeout"
        and original["nodeOutput"] is False,
        "Wrong 018 attempt",
    )
    for row in (pilot, original):
        base = folder / "private" / ("C-" + row["case"] + "-chromium-touch")
        require(
            digest(base.with_suffix(".trace")) == row["trace"]
            and digest(base.with_suffix(".out")) == row["raw"],
            "Changed 018 streams",
        )
    calls = network(read(folder / "private/C-report-chromium-touch.trace"))
    require(
        len(calls) == 4
        and all("failed" in c for c in calls[:2])
        and all(c["status"] == 200 for c in calls[2:]),
        "Review original startup",
    )
    return dict(
        attempt=original["attempt"],
        pilot=pilot["trace"],
        trace=original["trace"],
        calls=calls,
        clues=original["clues"],
    )


def validate(mode, row, calls, points):
    case = row["case"]
    require(case in DRIVERS[mode].JOBS["C"], "Unexpected login variant")
    names = [tag for _, tag in points]
    persistent = mode in ("loss", "recorded")
    cuts = int(case != "login-clean")
    chunks = names.count("cutChunk")
    require(
        names.count("cutDeployment") == names.count("cutSession") == cuts,
        "First read was not intercepted",
    )
    require(
        chunks >= 2 if persistent else chunks == int(mode == "marker" and case != "login-probe"),
        "Wrong application resource control",
    )
    require(len(calls) >= 2 and {c["api"] for c in calls[:2]} == {"H027", "H028"}, "Missing probes")
    if cuts:
        failures = {c["api"] for c in calls if "failed" in c}
        require({"H027", "H028"} <= failures, "Missing failed read")
    if persistent:
        require(
            not row["checks"]
            and row["exit"] == 1
            and row["nodeExit"] == 1
            and not {"login-state-ready", "loginReturned"}.intersection(names)
            and not any(c["api"] == "H020" for c in calls),
            "Login proceeded despite persistent resource failure",
        )
        if case == "login-guard":
            require(
                row["state"] == "failed"
                and row["nodeOutput"] is True
                and (row.get("failure"), row.get("line"), row.get("reason")) == ("login", 97, "timeout")
                and "uncaught" not in row["clues"],
                "Guard did not preserve the login error",
            )
        else:
            require(
                row["state"] == "timeout"
                and row["nodeOutput"] is False
                and {"uncaught", "timeout"} <= set(row["clues"]),
                "Missing original timeout",
            )
    else:
        require(
            row["state"] == "passed"
            and row["nodeOutput"] is True
            and "login-state-ready" in names
            and names[-1] == "loginReturned"
            and sum(c["api"] == "H020" for c in calls) == 1
            and calls[-1]["api"] == "H020"
            and calls[-1].get("status") == 200
            and "failed" not in calls[-1]
            and tuple(row["checks"]) == login_origin.main.expected()["report"],
            "Missing successful login observations",
        )


def review(folder, row, mode):
    trace = folder / "private" / ("C-" + row["case"] + "-chromium-touch.trace")
    events = trace.with_suffix(".trace.states")
    require(
        events.is_file() and not events.is_symlink() and digest(trace) == row["trace"],
        "Changed login evidence",
    )
    calls = network(read(trace))
    points = states(events.read_text().splitlines())
    validate(mode, row, calls, points)
    return dict(**row, calls=calls, marks=points, marksSha256=digest(events))


def check_tools(name, meta):
    old = name == "loss" and (meta["attempt"], meta["source"], meta["journal"]) == (
        "bf8422f8e82644988857acb1f406891a",
        "749ce7bc13f770b1965945e4c3f560cc48167ddf53a47399a3c0737fee473a86",
        "a8c3fc62c73e6f8bf943cdf216783b1210fa28b3a7cafe492e202789f5b2c843",
    )
    hooks = [login_origin] if name == "run" else [login_origin, marker]
    if name in ("loss", "recorded") and not old:
        hooks.append(loss)
    if old:
        require(Path(loss.__file__).name not in meta["tools"], "Do not backfill the first run")
    for hook in hooks:
        path = Path(hook.__file__)
        require(meta["tools"].get(path.name) == digest(path), "Different hook or missing entry")


def frames(matrix, base, original):
    login_origin.source(matrix)
    pins = read_pins(login_origin.main.PINS)
    attempts = {}
    seen = set()
    for name, driver in DRIVERS.items():
        folder = base / name / "C"
        files = replay_evidence.render(pins, matrix, [folder])
        source = json.loads(files["runs.json"])
        proof = source["groups"]["C"]
        if not attempts:
            fixed = proof
        exact(fixed, proof, "Mixed C builds")
        meta = source["attempts"]["C"]
        require(meta["attempt"] not in seen, "Duplicate attempt")
        seen.add(meta["attempt"])
        check_tools(name, meta)
        pilot, *rows = map(json.loads, files["paired.jsonl"].splitlines())
        require(
            pilot["case"] == "clients"
            and pilot["state"] == "passed"
            and tuple(pilot["checks"]) == login_origin.main.expected()["clients"]
            and [r["case"] for r in rows] == driver.JOBS["C"]
            and all(
                (r["group"], r["engine"], r["view"]) == ("C", "chromium", "touch") for r in [pilot, *rows]
            ),
            "Changed inputs",
        )
        attempts[name] = dict(meta=meta, pilot=pilot, observations=[review(folder, r, name) for r in rows])
    return dict(source=fixed, pins=pins, initial=historical(original, fixed["run"]), attempts=attempts)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "base", "original"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    data = frames(args.matrix.resolve(strict=True), args.base, args.original)
    if args.output:
        with args.output.open("x") as stream:
            print(json.dumps(data, separators=(",", ":")), file=stream)
    else:
        exact(read(ARCHIVE), data, "Changed login summary")
    failed = False
    for name, group in data["attempts"].items():
        rows = [group["pilot"], *group["observations"]]
        print(name, [r["state"] for r in rows])
        failed |= any(r["state"] != "passed" for r in rows)
    raise SystemExit(int(failed))
