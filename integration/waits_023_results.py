"""Verify 023 navigation failures independently from genuine B/D touch pairs."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from batch import FE, ROOT, git, read_pins, require
from candidate_controls import bound
import replay_evidence
from scripts.build.common import digest
import waits_022_results as prior
import waits_023 as driver

OBSERVED = {
    "old": "fb710d0a2fd4ab8d0e9a0d5f5fb08ea4b7d88d4a8a8da611b181597fd7dc47fa",
    "new": "a2b21ad147a48cc72d8c2ea067581b38b88367c13fdbdbbde955eeabd9741f79",
}
CASES = ("clients", "selection")
SLOTS = [f"{group}-{mode}" for group in "BD" for mode in driver.MODES]
TOOLS = (
    "paired.py replay.py replay_refresh.py replay_trace.mjs replay_trace.py rollup.py waits_023.py".split()
)
CHECKS = {
    "clients": (
        "FE7-devices W18-660 FE7-replay W18-272 FE7-read FE7-reconnect W18-764 W18-631 "
        "W18-765 W18-647 W18-768 FE7-cancel FE7-expired FE3.account.scope FE3.account.scope"
    ).split(),
    "selection": (
        "W08-131.desktop W08-132.dual W08-133.dual FE3.account.scope W08-130.reloaded FE3.account.scope"
    ).split(),
}


def verdict(key, row):
    mode = key.partition("-")[2]
    require(mode in driver.MODES and row["case"] in CASES, "Unexpected input")
    prior.verdict(mode, row)
    if mode != "normal":
        require(row["events"] == 0 and not row["errors"] and row["exit"] == 1, "Navigation failure continued")
        return
    require(
        row["nodeExit"] == 0 and not row["clues"] and row["checks"] == CHECKS[row["case"]],
        "Missing second device",
    )


def report_fields(mode, raw):
    """Only export checked markers. A requested touch input may fail on its first desktop page."""
    if mode == "before":
        require(not raw, "Unexpected old report")
        return {}
    report = json.loads(raw)
    if mode == "after":
        require(report["kind"] == "exception", "Wrong first exception")
        return {"kind": "exception"}
    devices = [
        [c["input"], c["viewport"]["width"], c["viewport"]["height"]]
        for c in report["checks"]
        if c["id"] == "FE3.account.scope"
    ]
    require(devices == [["touch", 390, 844], ["mouse", 1360, 840]], "Missing desktop or touch scope")
    return {"scopeChecks": devices}


def login_events(events):
    """Require the first reads after H020, never a later reload hiding a failed read."""
    observed = []
    for device in (1, 2):
        records = [e for e in events if e[1] == device]
        require(sum(e[2] == "request" and e[4] == "H020" for e in records) == 1, "Expected one login")
        start = 0
        end = -1
        for api in ("H020", "H027", "H045"):
            req = next((e for e in records[start:] if e[2] == "request" and e[4] == api), None)
            require(req is not None and records.index(req) > end, "Missing or reordered request " + api)
            responses = [e for e in records if e[2] in {"response", "failed"} and e[3] == req[3]]
            require(
                len(responses) == 1 and responses[0][2:] == ["response", req[3], 200], "Read failed " + api
            )
            end = records.index(responses[0])
            if api == "H020":
                start = end + 1
            observed.extend((req, responses[0]))
    return observed


def collect(matrix, root, output):
    path = ROOT / "integration/batches/023.json"
    require(digest(path) == driver.LOCK, "Wrong 023 config")
    pins = read_pins(path)
    folders = [root / key[0] / key for key in SLOTS]
    runs, rows = replay_evidence.verified(output, pins, matrix, folders)
    require(runs["batch"] == driver.BATCH and runs["groups"].keys() == {"B", "D"}, "Wrong matrix")
    scripts = {
        name: git(ROOT, "show", pins[FE] + ":" + driver.script(name)).decode() for name in driver.SOURCES
    }
    original = {
        "revision": driver.PREVIOUS,
        "fixtures": {name: marker for name, (_, marker) in driver.waits_022.SOURCES.items()},
    }
    inputs, diagnostics = {}, {}
    review = bound(prior.review, verdict=verdict)
    tools = {name: digest(Path(driver.__file__).with_name(name)) for name in TOOLS}
    for folder in folders:
        key = folder.name
        group, mode = key.split("-")
        record = runs["attempts"][key]
        require(record["tools"] == tools, "Changed 023 tools")
        run = json.loads((folder / "run.json").read_bytes())
        require(
            run["phase"] == "complete"
            and run["state"] == ("finished" if mode == "normal" else "failed")
            and run["groups"].keys() == {group},
            "Mismatched execution",
        )
        observed = run["groups"][group]["registry"]
        require(observed == OBSERVED["old" if mode == "before" else "new"], "Wrong registry")
        inputs[mode] = dict(
            registry=driver.registry(mode),
            tracedRegistry=observed,
            fixtures={
                name: sha256(driver.fixture(source, name, mode).encode()).hexdigest()
                for name, source in scripts.items()
            },
        )
        items = [r for r in rows if r["attempt"] == record["attempt"]]
        require(
            [(r["group"], r["case"], r["engine"], r["view"]) for r in items]
            == [(group, case, "chromium", "touch") for case in CASES],
            "Unexpected group or scenario",
        )
        diagnostics[key] = []
        for row in items:
            info = review(folder.parent, key, row)
            raw = (folder / "private" / (info["input"] + ".out")).read_bytes()
            info.update(report_fields(mode, raw))
            if mode == "normal":
                events = json.loads((folder / "private" / (info["input"] + ".trace")).read_bytes())
                info["login"] = login_events(events)
            diagnostics[key].append(info)
    return dict(
        previous=original,
        inputs=inputs,
        diagnostics=diagnostics,
        states=dict(Counter(row["state"] for row in rows)),
    )


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("matrix", "root", "output"):
        cli.add_argument(arg, type=Path)
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    data = collect(args.matrix, args.root, args.output)
    payload = json.dumps(data, sort_keys=True, indent=2) + "\n"
    target = args.output / "diagnostics.json"
    if args.export:
        with target.open("x") as stream:
            stream.write(payload)
    require(target.read_bytes() == payload.encode(), "Changed diagnostics")
    print(data["states"])
