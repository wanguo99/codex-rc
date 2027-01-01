"""Cross-check historical and newly instrumented 018 uploads from their private receipts."""

from argparse import ArgumentParser
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace

from batch import ROOT, require
from candidate_controls import bound
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
import replay
from rollup import identity, tls_files
from scripts.build.common import digest
import upload_018_owner as owner
import upload_018_paths as paths
import upload_request_origin as observer
import upload_request_origin_race as race
import upload_request_origin_flush as flush

PUBLIC = ROOT / "docs/acceptance/018"
OUTPUT = ROOT / "docs/acceptance/023/upload-request-origin.json"
FIRST_C = "82da15a9cafb6b1c23c1da02d9c1e1525519316ae57e0c377af2b406017c0dd0"
PILOT = "4720bc4138e86dcd5ac6db0c523e58acb428af2302d9dcefddc4f07b18a59c74"
PILOT_LOGS = {
    "C": "a65173ef8e9902cc230c0c988ff59e7911c753e27aa2f1ff3e6c01293ecfea7a",
    "D": "2c4052c33959f24d3283efea1b4e1a6ec8673e18e3afc516495d382488eb4d42",
}
# Chromium 158 stack columns in the exact 018 bundles, bound to each reviewed route.
FRAMES = {
    "C": {("command", "H067"): 23795, ("command", "H086"): 23743, ("directory", "H086"): 23377},
    "D": {("command", "H067"): 36168, ("command", "H086"): 36141, ("directory", "H086"): 34911},
}
HISTORY = ("paths", "repeat", "watch", "owner")
CURRENT = ("replay", "strict", "race-replay", "race-strict")
MARKERS = ("start", "arrived", "held", "released", "queued", "delivered")


def lines(path):
    require(path.is_file() and not path.is_symlink(), "Missing private file")
    return [json.loads(line, object_pairs_hook=unique) for line in path.read_bytes().splitlines()]


def historical(label, group):
    if label in ("paths", "repeat"):
        return paths
    return SimpleNamespace(
        fixtures=partial(owner.fixtures, observe=label == "watch"),
        readout=bound(paths.readout, observations=owner.observations, matches=owner.matches),
        __file__=owner.__file__,
    )


def inputs(group):
    return [(group, case, "chromium", "desktop") for case in observer.CASES]


def begin(folder, proof, driver, runner, group):
    require(folder.resolve() == folder, "Unexpected slot link")
    run = read(folder / "run.json")
    require(
        re.fullmatch("[0-9a-f]{32}", run["attempt"])
        and run["batch"] == paths.BATCH
        and run["runner"] == runner,
        "Unrecognized directory driver",
    )
    exact(run["groups"], {group: proof}, "Source mismatch")
    exact(
        run["fixtures"],
        {k: sha256(data).hexdigest() for k, data in driver.fixtures().items()},
        "Different generated scripts",
    )
    return run


def original(folder, key):
    log = folder / ("-".join(key) + ".log")
    require(log.is_file() and not log.is_symlink(), "Missing original receipt")
    data = log.read_bytes()
    for line in data.splitlines():
        if line.startswith((b"DESTINATION ", b'{"engine":')):
            json.loads(line.removeprefix(b"DESTINATION "), object_pairs_hook=unique)
    return data


def ledger(folder, run, proof, served, driver, group):
    scope = list(map(tuple, run["inputs"]))
    journal = lines(folder / "attempts.jsonl")
    name = "base-results.jsonl" if run["state"] == "failed" else "results.jsonl"
    require(
        run["phase"] == "complete"
        and len(scope) == len(set(scope))
        and set(inputs(group)[-1:] if driver.__file__ == flush.__file__ else inputs(group)) <= set(scope)
        and list(folder.glob("*results.jsonl")) == [folder / name],
        "Incomplete run",
    )
    records = lines(folder / name)
    failed = False
    for key, row, start, end in zip(scope, records, journal[::2], journal[1::2], strict=True):
        require(
            identity(row) == identity(start) == identity(end) == key
            and key[0] == group
            and start["attempt"] == end["attempt"] == run["attempt"]
            and start["state"] == "started"
            and start["phase"] == end["phase"] == "probe"
            and type(end["exit"]) is int
            and type(end["elapsedMs"]) is int
            and end["elapsedMs"] >= 0,
            "Wrong attempt",
        )
        raw = original(folder, key)
        require(sha256(raw).hexdigest() == end["logSha256"], "Changed log")
        verdict = driver.readout(key, end["exit"], raw.splitlines(), served, proof)
        state = "passed" if verdict["passed"] else "extra-check-failed" if verdict["basePassed"] else "failed"
        require(state == end["state"], "Changed verdict")
        failed |= not verdict["passed"]
        verdict.update(
            state=state,
            attempt=run["attempt"],
            elapsedMs=end["elapsedMs"],
            logSha256=end["logSha256"],
            **replay.diagnostics(raw),
        )
        exact(row, verdict, "Original output differs from journal")
        if key in inputs(group):
            yield row
    require(run["state"] == ("failed" if failed else "finished"), "Changed batch verdict")


def verify_trace(page, group):
    events = []
    prior = 0
    wire = page["transport"]
    posts = []
    held = []
    for r in page["requests"]:
        ids = [r[k] for k in MARKERS if k in r]
        require(
            r["start"] > prior
            and ids == sorted(set(ids))
            and ("arrived" in r) == ("status" in r)
            and r["sent"] == len(posts),
            "Impossible chronology",
        )
        prior = r["start"]
        events.extend(ids)
        if r["kind"] == "H101":
            posts.append(r)
            continue
        require(observer.role(group, r["frame"]) == r["role"], "Wrong application frame")
        if r["role"] in ("directory", "command"):
            require(FRAMES[group].get((r["role"], r["kind"])) == r["frame"], "Frame does not call this route")
        if "index" in r:
            require(
                r["kind"] == "H086"
                and r["status"] == 200
                and any(
                    k == r["index"]
                    and linked is r["paired"]
                    and sent == r["sent"]
                    and choices == r["choices"]
                    for k, _, linked, sent, choices in wire["controls"]
                ),
                "Unrelated H086 record",
            )
        if "held" in r:
            require(
                r["kind"] == "H086" and not r["paired"] and "index" in r and "queued" not in r,
                "Invalid barrier",
            )
            held.append(r)
        if "queued" in r:
            require("arrived" in r and "delivered" not in r and "index" not in r, "Already delivered")
    require(
        len(set(events)) == len(events)
        and len(posts) == len(wire["sentSizes"])
        and sum("queued" in r for r in page["requests"]) == wire["queuedReads"]
        and len(held) == wire["held"] == 1
        and int("released" in held[0]) == wire["released"],
        "Missing or duplicate events",
    )
    if "witness" in page:
        witness = page["witness"]
        trigger, control, resume = (witness[k] for k in ("trigger", "control", "resume"))
        require(trigger not in events and resume not in events and trigger < resume, "Unexpected hook timing")
        require(
            posts[0]["status"] == 201
            and posts[0]["start"] < trigger < control < resume
            and any(
                r["kind"] == "H067" and r["role"] == "command" and trigger < r["start"] < control
                for r in page["requests"]
            )
            and any(
                r["kind"] == "H086"
                and r["role"] == "command"
                and r["start"] == control
                and r["arrived"] < resume
                for r in page["requests"]
            ),
            "No preceding real refresh",
        )
        if "flush" in page:
            completion = page["flush"]
            require(
                "completed" not in witness
                and completion["completed"] is True
                and completion["delivered"] > max(events)
                and any(
                    r["kind"] == "H067"
                    and r["role"] == "command"
                    and trigger < r["start"] == completion["start"] < control
                    and "queued" in r
                    and "delivered" not in r
                    for r in page["requests"]
                ),
                "Wrong released command",
            )
    return held[0]["role"]


def summary(row):
    page = row["client"]
    wire = page["transport"]
    data = {
        key: row[key]
        for key in ("case", "logSha256", "state", "exit", "failure", "reason", "line", "elapsedMs", "browser")
        if key in row
    }
    data.update(
        last=row["checks"][-1],
        basePassed=row["basePassed"],
        attempts=page["attempts"],
        statuses=page["statuses"],
        held=wire["held"],
        released=wire["released"],
        queued=wire["queuedReads"],
        sequence=wire["sequence"],
        controls=wire["controls"],
        storage=row["storage"],
    )
    if "owner" in page:
        data["owner"] = page["owner"]
    if "requests" in page:
        data["heldRole"] = verify_trace(page, row["group"])
        data.update({k: page[k] for k in ("requests", "toggle", "noticed", "witness", "flush") if k in page})
    return data


def archived(group, label, old, slot, proof, served):
    previous = label in HISTORY
    if previous:
        folder = old / (f"{label}-{group}-desktop" if label in ("paths", "repeat") else f"{label}-{group}")
        driver = historical(label, group)
    else:
        folder = slot / f"{label}-{group}"
        driver = (
            flush.driver(group, True)
            if label == "flush"
            else (race if label.startswith("race-") else observer).driver(group, label.endswith("strict"))
        )
    runner = FIRST_C if label == "owner" and group == "C" else digest(Path(driver.__file__))
    run = begin(folder, proof, driver, runner, group)
    rows = list(ledger(folder, run, proof, served, driver, group))
    if previous:
        suffix = {"paths": group, "repeat": "repeat", "watch": "observe", "owner": "owner"}[label]
        public = PUBLIC / f"upload-paths-{suffix}.jsonl"
        exact(rows, [r for r in lines(public) if identity(r) in inputs(group)], "Different archived evidence")
    else:
        exact(run["inputs"], inputs(group)[-1:] if label == "flush" else inputs(group), "Changed order")
        for row in rows:
            if not row["basePassed"]:
                continue
            page = row["client"]
            actual = [r.get("status") for r in page["requests"] if r["kind"] == "H101"]
            exact(actual, page["statuses"], "XHR and HTTP receipts differ")
            require(page["attempts"] == len(actual), "Dispatch count differs")
    return dict(
        label=label,
        group=group,
        attempt=run["attempt"],
        runner=runner,
        fixtures=run["fixtures"],
        rows=list(map(summary, rows)),
    )


def pilot(folder, group, proof):
    driver = observer.driver(group, False)
    run = begin(folder, proof, driver, PILOT, group)
    require(
        run["state"] == "interrupted"
        and run["phase"] == "probe"
        and (folder / "base-results.jsonl").read_bytes() == b""
        and (folder.with_suffix(".log")).read_bytes().endswith(b"ValueError: Unexpected transport record\n"),
        "Wrong interrupted observer",
    )
    exact(run["inputs"], inputs(group), "Unexpected pilot")
    expected = [
        (inputs(group)[0], "started"),
        (inputs(group)[0], "interrupted"),
        (inputs(group)[1], "not-run"),
    ]
    for row, (key, state) in zip(lines(folder / "attempts.jsonl"), expected, strict=True):
        require(
            identity(row) == key and row["state"] == state and row["attempt"] == run["attempt"],
            "Missing pilot",
        )
    raw = original(folder, inputs(group)[0])
    require(sha256(raw).hexdigest() == PILOT_LOGS[group], "Unexpected interrupted log")
    (report,) = [json.loads(line) for line in raw.splitlines() if line.startswith(b'{"engine":')]
    page = observer.observations(report["checks"][0]["scope"], group, observer.CASES[0])
    require(any(r.get("frame", 0) > 10000 for r in page["requests"]), "Expected parser rejection")
    return dict(
        group=group,
        attempt=run["attempt"],
        runner=PILOT,
        fixtures=run["fixtures"],
        first="interrupted",
        second="not-run",
        logSha256=sha256(raw).hexdigest(),
        heldRole=verify_trace(page, group),
        requests=page["requests"],
        toggle=page["toggle"],
        observed=page["attempts"],
        nodeExit=replay.diagnostics(raw)["nodeExit"],
    )


def report(matrix, old, slot):
    data = dict(batch=paths.BATCH, pins=observer.fixed(), groups={}, archived=[], pilot=[], diagnostics=[])
    for group in "CD":
        proof = observer.source(matrix, group)
        exact(proof, read(PUBLIC / "matrix.json")["groups"][group], "Wrong release")
        target, _ = observer.checked_group(matrix, observer.context(matrix, observer.fixed()), group)
        served = tls_files(target / "frontend/dist")
        data["groups"][group] = {k: proof[k] for k in ("run", "binarySha256", "frontendSha256")}
        name, sha, _ = observer.PROFILES[group]
        data["groups"][group].update(asset=name, assetSha256=sha)
        for label in HISTORY:
            data["archived"].append(archived(group, label, old, slot, proof, served))
        data["pilot"].append(pilot(slot / f"old-{group}", group, proof))
        labels = CURRENT + ("flush",) if group == "C" else CURRENT
        for label in labels:
            data["diagnostics"].append(archived(group, label, old, slot, proof, served))
    attempts = [row["attempt"] for section in ("archived", "pilot", "diagnostics") for row in data[section]]
    require(len(set(attempts)) == len(attempts), "Duplicate slot")
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("matrix", "old", "slot"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    record = report(
        args.matrix.resolve(strict=True), args.old.resolve(strict=True), args.slot.resolve(strict=True)
    )
    if args.export:
        with OUTPUT.open("x") as stream:
            # One execution per line. Preserve the independent pilot and failure rows.
            def encode(value):
                return json.dumps(value, separators=(",", ":"), sort_keys=True)

            sections = []
            for key, value in record.items():
                body = (
                    ("[\n" + ",\n".join(map(encode, value)) + "\n]")
                    if isinstance(value, list)
                    else encode(value)
                )
                sections.append(encode(key) + ":" + body)
            print("{\n" + ",\n".join(sections) + "\n}", file=stream)
    exact(read(OUTPUT), record, "Different upload chronology")
