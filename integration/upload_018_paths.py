"""018 INT-054/055/056. Replay historical directory barriers with independent per-file controls."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace

from batch import ROOT, require
from candidate_controls import bound
from evidence import checked_group, context
from goal_flows import replace_once
import paired
import replay
import rollup
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from upload_018 import fixed
from upload_018_results import BATCH, fields
from upload_destination import stage
from upload_destination_results import native
from upload_precondition import CASES, PAIR, PROBE, SCRIPT, projected
from web_lab import run_browser

FROZEN = {
    PAIR: "e4e72a9c13429cedbe79f5f6f8d4f6560ee0ce62964db80cfafe237e427dd30f",
    PROBE: "51cac967681ea4a508fcc864f01e6b4b6d83afae53e54c15abf3e92320fb7b88",
}
CASES_018 = {
    "stable": [201, 201],
    "visible": [],
    "returned": [],
    "late": [409],
    "holdSame": [201],
    "transitSame": [201],
    "transit": [409],
    "reselect": [201],
    "cancel": [],
    "afterFirst": [201, 409],
    "visibleAfterFirst": [201],
    "between": [201],
    "overflowTransit": [409],
    "holdVisible": [],
    "stop": [],
    "lost": [201],
    "badVersion": [201],
    "oldMissing": [],
    "mobile": [201],
    "mobileMove": [409],
}


def fixtures():
    # This keeps the existing request guard, timing, user interactions and all assertions.
    files = projected()
    require({k: sha256(v).hexdigest() for k, v in files.items()} == FROZEN, "Review directory fixture")
    text = replace_once(files[PAIR].decode(), "    sequence: [],", "    sequence: [],\n    controls: [],")
    text = replace_once(
        text,
        "    const response = await read(...args)",
        """    const dispatched = stats.sentSizes.length
    const selection = tracking.counters.choices
    const response = await read(...args)""",
    )
    text = replace_once(
        text,
        "      stats.sequence.push(original ? 'old' : 'new')",
        """      stats.controls.push([stats.sequence.length, row?.phase ?? null, row?.paired ?? null, dispatched, selection])
      stats.sequence.push(original ? 'old' : 'new')""",
    )
    return files | {PAIR: text.encode()}


def observations(input_page, group, case):
    page = dict(input_page)
    require(page.pop("case") == case and page.pop("group") == group, "Unrelated browser report")
    statuses = page.pop("statuses")
    require(
        isinstance(statuses, list) and all(type(s) is int and 100 <= s < 600 for s in statuses),
        "Invalid status",
    )
    if "rejection" in page:
        require(page.pop("rejection") == "PROJECT_DIRECTORY_CHANGED", "Unknown rejection")
        page["rejected"] = True
    wire = dict(page.pop("transport", {}))
    sequence = wire.pop("sequence", [])
    controls = wire.pop("controls", [])
    sizes = wire.pop("sentSizes", [])
    require(
        all(isinstance(values, list) for values in (sequence, controls, sizes))
        and all(op in ("old", "new", "post") for op in sequence)
        and all(type(n) is int and n >= 0 for n in sizes)
        and all(
            type(index) is int
            and phase in ("before", "picker", "change", "after", None)
            and (type(paired_read) is bool or paired_read is None)
            and all(type(n) is int and n >= 0 for n in (dispatched, selection))
            for index, phase, paired_read, dispatched, selection in controls
        )
        and [row[0] for row in controls] == [n for n, op in enumerate(sequence) if op != "post"],
        "Unexpected H086 tracker",
    )
    if "heldPhase" in wire:
        require(wire.pop("heldPhase") in ("change", "after"), "Wrong held read")
    fields(
        wire,
        "held released movedCatalog movedControl queuedEvents queuedReads".split(),
        "sameScope heldVersion tampered".split(),
    )
    fields(
        page,
        "attempts exactReceipts controlsBefore catalogBefore forwarded".split(),
        (
            "visibleBefore rejected draft inline successNotice mismatch changedNotice originalShown "
            "cancelFocused confirmFocused cancelled unconfirmed atList"
        ).split(),
    )
    return dict(
        page, statuses=statuses, transport=dict(wire, controls=controls, sequence=sequence, sentSizes=sizes)
    )


def per_file(case, stream):
    # A periodic refresh can run alongside the upload. Require an unpaired H086
    # in each file's own interval even if the final bytes and statuses match.
    reads = {
        n: sent
        for n, phase, linked, sent, selection in stream["controls"]
        if phase in ("change", "after") and linked is False and selection == (2 if case == "reselect" else 1)
    }
    eligible = False
    dispatched = 0
    for n, op in enumerate(stream["sequence"]):
        if op == "post":
            if not eligible:
                return False
            eligible = False
            dispatched += 1
        elif reads.get(n) == dispatched and op == ("new" if case == "reselect" else "old"):
            eligible = True
    return True


def matches(case, page, host):
    before, after = CASES[case]
    expected = CASES_018[case]
    wire = page["transport"]
    return (
        host["verified"]
        and host["resumes"] == 1
        and not any(
            host[key] for key in ("errors", "threadStarts", "starts", "steers", "interrupts", "answers")
        )
        and host["original"] == host["originalExact"] == before
        and host["changed"] == host["changedExact"] == after
        and page["draft"]
        and page["statuses"] == expected
        and page["exactReceipts"] == before + after == expected.count(201)
        and page["attempts"] == len(expected) == len(wire["sentSizes"]) == wire["sequence"].count("post")
        and page.get("rejected", False) == (409 in expected)
        and wire["sameScope"]
        and wire["held"] == wire["released"]
        and per_file(case, wire)
    )


def readout(key, code, lines, supplied, proof):
    group, case, engine, view = key
    hosts = [json.loads(line[12:]) for line in lines if line.startswith(b"DESTINATION ")]
    reports = [json.loads(line) for line in lines if line.startswith(b'{"engine":')]
    require(len(hosts) <= 1 and len(reports) <= 1, "Duplicate upload receipts")
    report = reports[0] if reports else {}
    row = paired.summarize(report, code, engine, group, case, proof["frontendFiles"], view)
    row.update(dict(zip(replay.FIELDS, key, strict=True)), batch=BATCH, run=proof["run"])
    clean = rollup.verify(row, json.dumps(report), supplied, BATCH, proof)
    if hosts:
        native(hosts[0], group, case)
        clean["storage"] = {k: v for k, v in hosts[0].items() if k not in ("group", "case")}
    if row["checks"] and row["checks"][0] == "INT.destination.original":
        clean["client"] = observations(report["checks"][0]["scope"], group, case)
    width, height, action = (390, 844, "touch") if view == "touch" else (1360, 840, "mouse")
    clean["basePassed"] = clean["passed"]
    clean["passed"] = bool(
        clean["passed"]
        and clean["checks"][-3:] == ["INT.destination.draft", "INT.destination.finish", "FE3.account.scope"]
        and all(
            c["input"] == action and c["viewport"] == dict(width=width, height=height)
            for c in report["checks"]
        )
        and "storage" in clean
        and "client" in clean
        and matches(case, clean["client"], clean["storage"])
    )
    return clean


def run(args):
    os.umask(0o077)
    matrix = args.matrix.resolve(strict=True)
    browsers = args.browsers.resolve(strict=True)
    output = args.output.absolute()
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and output == output.resolve()
        and output.parent.stat().st_mode & 0o077 == 0
        and (not output.is_relative_to(ROOT) or output.is_relative_to(ROOT / ".local"))
        and all(not output.is_relative_to(p) for p in (Path("/tmp"), matrix, browsers, Path(sys.prefix))),
        "Use an unprivileged venv and private output outside the inputs and the masked /tmp",
    )
    keys = [(args.group, case, args.engine, args.view) for case in args.cases]
    require(
        keys
        and len(set(keys)) == len(keys)
        and (not any(case.startswith("mobile") for case in args.cases) or args.view == "touch"),
        "Expected unique inputs and touch for mobile return",
    )
    output.mkdir()
    journal = replay.Journal(output, keys)
    journal.save("running")
    try:
        source = context(matrix, fixed(args.pins))
        require(source[0]["batch"] == BATCH, "Unexpected assembly")
        target, proof = checked_group(matrix, source, args.group)
        served = rollup.tls_files(target / "frontend/dist")
        files = fixtures()
        journal.data.update(
            batch=BATCH,
            groups={args.group: proof},
            runner=digest(Path(__file__)),
            fixtures={name: sha256(data).hexdigest() for name, data in files.items()},
        )
        journal.phase = "prepare"
        journal.save("running")
        with TemporaryDirectory(dir=output) as slot:
            src = stage(Path(slot), target, matrix, browsers, args.group)
            require(manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"], "Changed Web")
            if args.group in ("C", "D"):
                require(digest(src / "candidate") == proof["binarySha256"], "Changed Rust service")
            for name, body in files.items():
                with (src / SCRIPT / name).open("xb") as f:
                    f.write(body)
            replay.observe_runtime(src)
            runner = bound(
                run_browser,
                subprocess=SimpleNamespace(
                    run=replay.execute, DEVNULL=subprocess.DEVNULL, STDOUT=subprocess.STDOUT
                ),
            )
            journal.phase = "probe"
            journal.save("running")
            with (output / "results.jsonl").open("x") as rows:
                for key in keys:
                    group, case, engine, view = key
                    label = "-".join(key)
                    journal.emit(key, "started")
                    started = monotonic_ns()
                    cmd = [sys.executable, "-B", "-W", "error", str(SCRIPT / PROBE), group, case]
                    if view == "touch":
                        cmd.append("--narrow")
                    code = runner(src, browsers, output, engine, label, cmd).returncode
                    elapsed = (monotonic_ns() - started) // 1000000
                    path = output / (label + ".log")
                    raw = path.read_bytes()
                    row = readout(key, code, raw.splitlines(), served, proof)
                    state = (
                        "passed" if row["passed"] else "extra-check-failed" if row["basePassed"] else "failed"
                    )
                    row.update(
                        attempt=journal.run,
                        state=state,
                        elapsedMs=elapsed,
                        logSha256=digest(path),
                        **replay.diagnostics(raw),
                    )
                    journal.emit(key, state, elapsedMs=elapsed, logSha256=digest(path), exit=code)
                    print(json.dumps(row, separators=(",", ":")), file=rows, flush=True)
                    print(label, state, len(row["checks"]), flush=True)
    except BaseException:
        journal.finish(interrupted=True)
        raise
    journal.phase = "complete"
    journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("group", choices=tuple("ABCD"))
    parser.add_argument("engine", choices=paired.ENGINES)
    parser.add_argument("view", choices=("desktop", "touch"))
    parser.add_argument("cases", nargs="+", choices=tuple(CASES_018))
    with replay.interruptible():
        raise SystemExit(run(parser.parse_args()))
