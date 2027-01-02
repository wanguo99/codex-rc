"""Validate public batch 007 evidence. No replay, product imports or private test output."""

from collections import defaultdict
from hashlib import sha256
import json
import re

from batch import BE, ROOT, git, read_pins
from channel_results import CASES, review
from coverage_index import table
from observations import JOINT, inputs_for
from scripts.build.common import digest, require
from service_lab import CHANNELS, select_engine, suite_names
from service_results import SIDES, category, routes, service_catalog, summarize
from verify_matrix import checked, expect

SOURCE = ROOT / "docs/acceptance/007"
INDEX = ROOT / "docs/comparison/007"
DEFINITIONS = INDEX.parent / "001"
PINS = ROOT / "integration/batches/007.json"
PAIRS = {"C": "A", "D": "B"}
SHA = re.compile(r"[a-f0-9]{64}")


class Inputs:
    """Hash every public evidence file consumed, including the immutable ID definitions."""

    def __init__(self, pending=False):
        self.pending = pending
        self.missing = []
        self.inputs = {}
        self.pins = read_pins(self.bind(PINS))
        for folder in (SOURCE, SOURCE.parent / "001"):
            for name in ("matrix.json", "versions.json"):
                self.bind(folder / name)
        self.matrix, _ = inputs_for(SOURCE, self.pins)
        expect(self.matrix, batch=JOINT)
        self.groups = self.matrix["groups"]
        self.ledger = expect(checked(self.bind(INDEX / "ledger/counts.json")), pins=self.pins)
        self.approved = suite_names(self.pins)
        require(len(set(self.approved)) == len(self.approved) == 234, "Review short suite set")
        self.services = {}
        for pair in PAIRS:
            service = self.optional(f"service-{pair}", required=True)
            if service is not None:
                verify_service(service, self.matrix, self.pins, pair, self.approved)
                self.services[pair] = service

    def bind(self, path):
        require(path == path.resolve() and path.is_file(), "Missing or linked evidence: " + path.name)
        key = str(path.relative_to(ROOT))
        before = self.inputs.setdefault(key, digest(path))
        require(before == digest(path), "Input changed during review")
        return path

    def read(self, name):
        return expect(checked(self.bind(SOURCE / (name + ".json"))), batch=JOINT)

    def optional(self, name, *, required=False):
        path = SOURCE / (name + ".json")
        if path.is_file():
            return self.read(name)
        require(not required or self.pending, "Publish 007 receipt before review: " + name)
        self.missing.append(path.name)
        return None

    def lines(self, name):
        path = self.bind(SOURCE / (name + ".jsonl"))
        return [json.loads(line) for line in path.read_bytes().splitlines()]

    def publish(self, dest, tables, counts):
        for key, checksum in self.inputs.items():
            require(digest(ROOT / key) == checksum, "Changed input: " + key)
        dest.mkdir()
        files = {}
        for name, (fields, rows) in tables.items():
            path = dest / (name + ".tsv")
            require(rows, f"Empty output {name}")
            table(path, fields, [[str(x) if not isinstance(x, list) else x for x in r] for r in rows])
            files[path.name] = dict(rows=len(rows), sha256=digest(path))
        summary = dict(
            batch=JOINT,
            pins=self.pins,
            groups={g: row["run"] for g, row in self.groups.items()},
            inputs=self.inputs,
            missing=sorted(self.missing),
            tables=files,
            counts=counts,
        )
        (dest / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        )
        print(json.dumps(counts, ensure_ascii=False, sort_keys=True))
        return summary


def check_attempt(row):
    require(type(row["exit"]) is int and SHA.fullmatch(row["log"]), "Bad service receipt")
    if row["exit"]:
        require(not ({"capture", "samples"} & row.keys()), "Failed probes cannot supply samples")
    else:
        require(
            SHA.fullmatch(row["capture"]) and type(row["samples"]) is int and row["samples"] >= 0,
            "Missing successful capture",
        )


def verify_service(service, matrix, pins, pair, approved):
    """Invert HTTP samples by suite and reconstruct the original public counters."""
    proof = matrix["groups"][pair]
    expect(
        service,
        group=pair,
        batch=matrix["batch"],
        run=proof["run"],
        binarySha256=proof["binarySha256"],
        inventory=service_catalog(pins),
        excluded=["soak"],
        attempted=len(approved),
    )
    ids = routes(pins)
    records = service["attempts"]
    require(records.keys() == set(approved) and service["http"].keys() == ids, "Incomplete receipt")
    facts = defaultdict(list)
    for op, sides in service["http"].items():
        for side, kinds in sides.items():
            require(side in SIDES, "Unknown service side")
            for kind, codes in kinds.items():
                for status, names in codes.items():
                    require(kind in (category(int(status)), "placeholder"), "Bad HTTP status")
                    require(names and names == sorted(set(names)), "Repeated or missing sample")
                    for name in names:
                        require(name in records and not records[name][-1]["exit"], "Unproven sample source")
                        facts[name].append((op, side, kind, int(status)))
    attempts = []
    for name, rows in records.items():
        require(rows and rows[0]["mode"] == "initial" and all(r["exit"] for r in rows[:-1]), "Bad history")
        for row in rows:
            check_attempt(row)
            if not row["exit"]:
                expect(row, samples=len(facts[name]))
            item = dict(row)
            mode = item.pop("mode")
            attempts.append((mode, {name: item}, {name: facts[name]}))
    rebuilt = summarize(ids, approved, attempts)
    rebuilt["attempts"] = dict(rebuilt["attempts"])
    expect(service, **rebuilt)


def check_transcript(name, row):
    cases = sorted(CASES[name].split())
    require(type(row["exit"]) is int and SHA.fullmatch(row["log"]), "Untraceable channel test")
    if not row["exit"]:
        expect(row, cases=cases)
        require(not {"beforeFailure", "lastStarted"} & row.keys(), "Contradictory success")
    else:
        sides = row["beforeFailure"]
        require("cases" not in row and set(sides) == {"Python", "Rust"}, "Contradictory failure")
        for done in sides.values():
            require(sorted(set(done)) == done and set(done) <= set(cases), "Unknown pre-failure case")
        step = row["lastStarted"]
        require(step == [] or (len(step) == 2 and step[0] in sides and step[1] in cases), "Unknown step")


def verify_channels(channels, service, proof_hash, matrix, pins):
    pair = service["group"]
    ref = PAIRS[pair]
    proof = matrix["groups"][pair]
    reference = matrix["groups"][ref]
    require(proof["frontendSha256"] == reference["frontendSha256"], "Mismatched Web pair")
    expect(
        channels,
        group=pair,
        reference=ref,
        batch=matrix["batch"],
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        run=proof["run"],
        referenceWeb=reference["run"],
        python=pins["main"],
        rust=pins[BE],
        controller=matrix["framework"],
        service=proof_hash,
    )
    repeats = channels.get("repeats", {})
    expected = {name for name in CASES if len(service["attempts"][name]) > 1}
    require(channels["original"].keys() == CASES.keys() and repeats.keys() == expected, "Missing channel run")
    for name, first in channels["original"].items():
        for i, (row, receipt) in enumerate(
            zip([first, *repeats.get(name, [])], service["attempts"][name], strict=True)
        ):
            expect(receipt, mode="repeat" if i else "initial", log=row["log"], exit=row["exit"])
            check_transcript(name, row)
    verify_extras(channels["extra"], pins)


def verify_extras(extra, pins):
    traces = {k for k in extra if k.startswith("webkit-close-")}
    require(traces == {f"webkit-close-{n + 1}" for n in range(len(traces))}, "Lost close history")
    for key, rows in extra.items():
        trace = bool(re.fullmatch(r"webkit-close-[1-9][0-9]*", key))
        synthetic = key == "firefox-synthetic-paste"
        require(trace or key in {"firefox", "webkit", "webkit-repeat"} or synthetic, "Unknown browser run")
        if key in {"firefox", "webkit"}:
            require(set(rows) == set(CHANNELS), "Incomplete engine")
        else:
            require(set(rows) == {"terminal_browser"}, "Unknown repeat")
            first = extra.get(key.split("-")[0], {}).get("terminal_browser", {})
            require(first.get("exit"), "Lost original")
        for name, row in rows.items():
            check_attempt(row)
            check_transcript(name, row)
            raw = git(ROOT, "show", pins[BE] + ":scripts/" + CHANNELS[name][0])
            script = select_engine(name, raw, key.split("-")[0], synthetic, trace)
            expect(row, script=sha256(script).hexdigest())
            require(("closeStatus" in row) == (trace and not row["exit"]), "Missing close diagnostics")
            if "closeStatus" in row:
                require(set(row["closeStatus"]) == {"Python", "Rust"}, "Missing close side")
                for side in row["closeStatus"].values():
                    require(type(side["closed"]) is bool and type(side["clean"]) is bool, "Bad close outcome")
                    require(type(side["errors"]) is int and side["errors"] >= 0, "Bad close error count")


def channel_inputs(inputs):
    review(SOURCE, inputs.pins)
    result = {}
    for pair in PAIRS:
        data = inputs.optional("channels-" + pair, required=True)
        if data is not None:
            require(pair in inputs.services, "No matching service evidence")
            path = inputs.bind(SOURCE / f"service-{pair}.json")
            verify_channels(data, inputs.services[pair], digest(path), inputs.matrix, inputs.pins)
            result[pair] = data
    return result
