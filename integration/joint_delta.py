"""Compare two complete browser runs on the same suite, side, engine and viewport."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import browser_matrix
import joint
import joint_repeat_summary as retries
from batch import BE, FE, ROOT, read_pins, require
from coverage_index import table
from rollup import identity
from scripts.build.common import digest

# These are contexts for investigation, not automatic assignments or tickets.
# A failed check can precede the path that originally triggered the report.
LINKS = """001 A report timeout early-end
002 AC coalesced
003 ABCD history history-spec
004 AC detached
005 AC receipts
006 AC prompts-current prompt-reopen prompt-review prompt-both
006 A prompt-initial
007 CD prompts prompts-current
008 BD uploads
009 BD delivery
012 ABCD search
021 CD appearance-settings order-settings current-order-settings current-appearance-settings
021 CD archives-pins archives-copy current-archives-pins current-archives-copy
022 BD draft
023 AB return-now return-retry
023 CD current-return-now current-return-retry current-release-now current-release-retry
024 CD creation-paths
025 CD activity-earlier activity-history trace-activity-earlier trace-activity-history
028 ABCD goal-usage
029 AC uploads
030 AC registry-deadline registry-invitations registry-recovery registry-reference-deadline registry-reference-invitations registry-reference-recovery
031 AC registry-links registry-links-unavailable
032 ABCD catalog-round
033 ABCD creation-receipts
034 AC task-views-start
035 ABCD blank-immediate blank-rendered
037 CD ranks-temporary ranks-retired
039 AC ranks-session ranks-gesture ranks-point ranks-live ranks-sync
040 CD ranks-receipt ranks-reads
041 CD writes-button writes-enter writes-serial-button writes-serial-enter
043 CD legacy-discovery-backoff legacy-discovery-watch catalog-watch catalog-backoff
044 BD goalcheck-permission goalcheck-proposal goalcheck-dismissed
045 ABCD goalcheck-preflight
045 CD goalcheck-transport
046 ABCD clients
046 BD goalcheck-dismissed
047 AC pending-dismissal
048 AC goalflow-early goalflow-synced goalretain-early goalretain-synced goalinspect-early goalinspect-synced
050 BD prompt-server prompt-reopen"""
FIELDS = "007文件 007行 010文件 010行 组 场景 内核 视口 对照 007结果 007标签 010结果 010标签 复验文件 复验序号 复验结果 复验位置 相关问题"
CHANGES = ("两批均通过", "007未过010通过", "007通过010未过", "两批均未过")
GROUPS = "ABCD"


def contexts():
    raw = {}
    for name in ("initial", "followup", "handoff"):
        with (ROOT / f"docs/issues/{name}.tsv").open() as file:
            for row in csv.DictReader(file, delimiter="\t"):
                key = row["编号"]
                require(key not in raw, "Repeated ticket")
                raw[key] = row["核查对象"]
    where = defaultdict(set)
    for line in LINKS.splitlines():
        number, groups, *cases = line.split()
        issue = "INT-" + number
        require(issue in raw and set(groups) <= set(GROUPS), "Unknown ticket group")
        for g in groups:
            for case in cases:
                where[g, case].add(issue)
    return where, raw


def transition(passed, now):
    require(type(passed) is bool and type(now) is bool, "Invalid result")
    return CHANGES[0 if passed and now else 1 if now else 2 if passed else 3]


def observation(first, second, retest):
    require(identity(first) == identity(second), "Different input")
    if first.get("browser") and second.get("browser"):
        require(first["browser"] == second["browser"], "Different browser versions")
    require(bool(retest) is not second["passed"], "Only compare first failures to repeats")
    return transition(first["passed"], second["passed"])


def read(number):
    book = ROOT / "docs/acceptance" / number
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    matrix, inputs = browser_matrix.setup(book, pins)
    receipt = ROOT / f"docs/comparison/{number}/pairs/summary.json"
    summary = json.loads(receipt.read_bytes())
    require(digest(receipt.with_name("profiles.tsv")) == summary["digest"], "Changed profile table")
    records = {}
    for name, suite in joint.SUITES.items():
        path = book / (name + ".jsonl")
        rows = retries.parse(path, True)
        inputs[path.name] = digest(path)
        require([identity(r) for r in rows] == sorted(suite.scope()), "Changed first population")
        for i, r in enumerate(rows, 1):
            browser_matrix.verdict(r, matrix)
            records[(name, *identity(r))] = i, r
    require(len(records) == 4250 and inputs.items() <= summary["inputs"].items(), "Wrong first sources")
    return records, pins, matrix, inputs


def tabulate(data, keys):
    names = (*CHANGES, "复验通过", "复验未过")
    return [[*key, *[str(data[key][n]) for n in names]] for key in keys]


def build():
    left, pins7, old, h7 = read("007")
    right, pins10, current, h10 = read("010")
    require(
        old["batch"] != current["batch"]
        and pins7[FE] != pins10[FE]
        and all(pins7[k] == pins10[k] for k in ("main", BE)),
        "Wrong batch relationship",
    )
    require(left.keys() == right.keys(), "Unpaired inputs")
    ledger, lines = retries.evaluate()
    retests = {(line[0], *line[1:5]): line for line in lines}
    require(len(lines) == len(retests), "Repeated failure")
    where, issues = contexts()
    totals = defaultdict(Counter)
    related = defaultdict(Counter)
    touched = set()
    rows = []
    for key, (i, before) in sorted(left.items()):
        name, g, case, engine, view = key
        j, after = right[key]
        again = retests.get(key)
        result = observation(before, after, again)
        tail = [""] * 4
        kind = "业务" if case != "clients" else "先导"
        counts = [totals[kind, g]]
        names = sorted(where.get((g, case), set()))
        for issue in names:
            counts.append(related[issue, g])
            touched.add((g, case))
        if again:
            require(again[5] == str(j), "Wrong original reference")
            tail = [again[q] for q in (8, 9, 10, 12)]
        for counter in counts:
            counter[result] += 1
            if again:
                counter["复验通过" if tail[2] == "通过" else "复验未过"] += 1
        rows.append(
            [
                name + ".jsonl",
                str(i),
                name + ".jsonl",
                str(j),
                g,
                case,
                engine,
                view,
                result,
                browser_matrix.verdict(before, old),
                before.get("failure", ""),
                browser_matrix.verdict(after, current),
                after.get("failure", ""),
                *tail,
                names,
            ]
        )
    require(set(where) == touched, "Unreconciled case")
    require(
        len(rows) == 4250 and sum(t["复验通过"] + t["复验未过"] for t in totals.values()) == len(retests),
        "Wrong number of trials",
    )
    heading = " ".join(CHANGES) + " 复验通过 复验未过"
    groups = tabulate(totals, sorted(totals))
    tickets = [[r[0], issues[r[0]], *r[1:]] for r in tabulate(related, sorted(related))]
    sources = {"007": h7, "010": h10, "reviewed": ledger["inputs"]}
    return {
        "runs": (FIELDS, rows),
        "groups": ("范围 组 " + heading, groups),
        "contexts": ("问题 核查对象 组 " + heading, tickets),
    }, sources


def publish(out):
    data, inputs = build()
    out.mkdir()
    index = {}
    for stem, (header, rows) in data.items():
        file = out / (stem + ".tsv")
        table(file, header, rows)
        index[stem] = dict(rows=len(rows), sha256=digest(file))
    with (out / "summary.json").open("x") as f:
        print(json.dumps(dict(inputs=inputs, tables=index), sort_keys=True, indent=2), file=f)
    print(index)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    publish(p.parse_args().output)
