"""Check INT-043 through INT-048 against local history and distinct 001/006 receipts."""

import argparse
from collections import Counter
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, INT, ROOT, git, require
import issue_index as prior

SNAPSHOT = "9e807a599d7d2cf1dd7449a1414c2c0037a0fa24"
TABLE = ROOT / "docs/issues/followup.tsv"
FIELDS = [*prior.FIELDS, "状态"]
# Source batch, responsible branches, first and follow-up observation series in report order.
SERIES = {
    "INT-043": ("006", {FE}, "006/discovery-legacy", "006/discovery 006/discovery-other"),
    "INT-044": (
        "001",
        {FE, "main"},
        "001/goals",
        "001/goals-dismiss 001/goal-reentry "
        "006/goals 006/goals-dismiss 006/goals-dismiss-recheck 006/goal-reentry",
    ),
    "INT-045": (
        "001",
        {INT, FE},
        "001/goals",
        "001/goals-recheck 001/goals-trace "
        "001/goals-transport 006/goals 006/goals-transport 006/goals-transport-firefox",
    ),
    "INT-046": (
        "006",
        {INT},
        "006/routes 006/settings 006/goals-dismiss",
        "006/clients-recheck 006/goals-dismiss-recheck",
    ),
    "INT-047": (
        "001",
        {"main"},
        "001/extended 001/extended-touch 001/extended-other",
        "001/goal-clauses 001/dismissal",
    ),
    "INT-048": (
        "001",
        {"main"},
        "001/goal-flows",
        "001/goal-flows-touch 001/goal-traces 001/goal-retention 006/goal-traces 006/goal-retention",
    ),
}


def cases(key, stem):
    if stem == "goals":
        return "goalcheck-permission,goalcheck-proposal" if key == "INT-044" else "goalcheck-preflight"
    if stem.startswith("goals-dismiss"):
        return "goalcheck-dismissed"
    if stem.startswith("extended"):
        return "pending-dismissal"
    if stem.startswith("goal-flows"):
        return "goalflow-early,goalflow-synced"
    return {
        "discovery-legacy": "legacy-discovery-watch,legacy-discovery-backoff",
        "discovery": "catalog-watch,catalog-backoff",
        "discovery-other": "catalog-watch,catalog-backoff",
        "goal-reentry": "attempts",
        "goals-recheck": "goalcheck-preflight",
        "goals-trace": "goalcheck-trace",
        "goals-transport": "goalcheck-transport",
        "goals-transport-firefox": "goalcheck-transport",
        "routes": "clients",
        "settings": "clients",
        "clients-recheck": "clients",
        "goal-clauses": "pending-dismissal",
        "dismissal": "results",
        "goal-traces": "goalinspect-early,goalinspect-synced",
        "goal-retention": "goalretain-early,goalretain-synced",
    }[stem]


def reports(sha):
    raw = prior.read(sha, prior.REPORT).decode()
    # Preserve source line numbers when an issue heading itself is a Markdown link.
    plain = re.sub(r"(?m)^- \*\*\[(INT-\d{3})( · P[0-3] · [^\]\n]+)\]\(\1\.md\)", r"- **\1\2", raw)
    return prior.reports(plain)


@cache
def history():
    first = {}
    interval = f"{prior.SNAPSHOT}..{SNAPSHOT}"
    revisions = git(ROOT, "log", "--reverse", "--format=%H", interval, "--", prior.REPORT)
    for sha in revisions.decode().splitlines():
        for key, (priority, line, _) in reports(sha).items():
            if key in SERIES:
                first.setdefault(key, (priority, sha, line))
    current = reports(SNAPSHOT)
    require(
        current.keys() - reports(prior.SNAPSHOT).keys() == SERIES.keys() == first.keys(), "Issue history gap"
    )
    return first, current


@cache
def batch(number):
    require(number in {"001", "006"}, "Unknown batch")
    folder = f"docs/acceptance/{number}"
    files = set(git(ROOT, "ls-tree", "--name-only", f"{SNAPSHOT}:{folder}").decode().splitlines())
    name = "matrix.json" if number == "001" else "increment.json"
    matrix = json.loads(prior.read(SNAPSHOT, f"{folder}/{name}"))
    versions = prior.read(SNAPSHOT, f"{folder}/versions.json")
    pins = json.loads(prior.read(SNAPSHOT, f"integration/batches/{number}.json"))
    groups = matrix["groups"]
    require(
        set(pins) == {"main", FE, BE, INT}
        and pins == {k: v["commit"] for k, v in matrix["branches"].items()}
        and sha256(versions).hexdigest() == matrix["versions"]
        and matrix["branches"] == json.loads(versions)["branches"]
        and matrix["batch"] == json.loads(versions)["batch"]
        and groups.keys() == set("ABCD" if number == "001" else "CD"),
        f"{number}: mismatched sources or groups",
    )
    for item in groups.values():
        require(
            item["run"] and all(prior.DIGEST.fullmatch(item[k]) for k in ("binarySha256", "frontendSha256")),
            f"{number}: incomplete program",
        )
    return pins, matrix, files


def program(record, expected):
    fields = ("run", "binarySha256", "frontendSha256", "frontendFiles")
    require(all(record[k] == expected[k] for k in fields), "Different program or run")


def reentry(number, doc, pins, groups):
    """Preserve the missing proposal reports separately from successful observations."""
    expected = (
        {"initial": "AB", "preview": "ABCD", "details": "ABCD"}
        if number == "001"
        else {
            "preview": "D",
            "details": "D",
        }
    )
    require(doc["pins"] == pins and doc["number"] == number, "Incorrect reentry batch")
    require([a["phase"] for a in doc["attempts"]] == list(expected), "Missing reentry attempt")
    for attempt in doc["attempts"]:
        phase = attempt["phase"]
        require(attempt["groups"].keys() == set(expected[phase]), "Wrong reentry groups")
        for group, result in attempt["groups"].items():
            program(result, groups[group])
            failed = [(r["case"], r["failure"]) for r in result["cases"] if not r["passed"]]
            require(
                failed == ([("goalcheck-proposal", "unverified")] if phase == "initial" else []),
                "Incorrect initial reentry outcome",
            )
            values = [r["observed"]["value"] for r in result["cases"] if r["case"].startswith("goal-reentry")]
            require(values == ["absent" if phase == "details" else "proposal"], "Wrong reentry observation")
    return set(expected["preview"])


@cache
def receipt(number, name):
    pins, matrix, files = batch(number)
    require(name in files, f"{number}: missing evidence {name}")
    raw = prior.read(SNAPSHOT, f"docs/acceptance/{number}/{name}")
    require(raw.strip(), "Empty evidence")
    groups = matrix["groups"]
    if name.endswith(".md"):
        return None
    if name.endswith(".jsonl"):
        rows = [json.loads(line) for line in raw.splitlines()]
        require(
            all(
                r["batch"] == matrix["batch"]
                and r["group"] in groups
                and r["run"] == groups[r["group"]]["run"]
                and type(r["passed"]) is bool
                and r["engine"] in {"chromium", "firefox", "webkit"}
                and r["view"] in {"desktop", "touch"}
                for r in rows
            ),
            f"{name}: wrong batch, group or run",
        )
        return rows
    doc = json.loads(raw)
    require(doc["batch"] == matrix["batch"], f"{name}: wrong batch")
    if name == "goal-reentry.json":
        return reentry(number, doc, pins, groups)
    require(name == "dismissal.json" and doc["case"] == "pending-dismissal", "Wrong dismissal")
    require(
        doc["programs"].keys() == {r["group"] for r in doc["results"]} == {"A", "C"}, "Wrong dismissal pair"
    )
    for group, meta in doc["programs"].items():
        program(meta, groups[group])
    return doc["results"]


def check_evidence(row, label, series):
    key = row["编号"]
    files = set()
    expected = series.split()
    observed = []
    scores = {g: {} for g in "ABCD"}
    for reference in prior.tokens(row[label + "证据"], key):
        match = prior.REFERENCE.fullmatch(reference)
        require(match, f"{key}: unsafe or invalid reference {reference}")
        number, name, kind, selector = match.groups()
        stem = name.rsplit(".", 1)[0]
        files.add(f"{number}/{name}")
        if kind == "md":
            require(not selector and number in {s[:3] for s in expected}, f"{key}: wrong report")
            receipt(number, name)
            continue
        observed.append(f"{number}/{stem}")
        require(
            observed == expected[: len(observed)] and selector == cases(key, stem),
            f"{key}: wrong scenario, scope or order {reference}",
        )
        data = receipt(number, name)
        if stem == "goal-reentry":
            for group in data:
                scores[group].setdefault(number, [])
            continue
        for case in selector.split(","):
            records = data if case == "results" else [r for r in data if r["case"] == case]
            require(records, f"{key}: missing case {case}")
            for group in {r["group"] for r in records}:
                selected = [r for r in records if r["group"] == group]
                # A normal browser exit is insufficient for the retention assertion.
                passed = sum(r["passed"] for r in selected)
                scores[group].setdefault(number, []).append(f"{passed}/{len(selected)}")
    require(observed == expected, f"{key}: incomplete evidence series")
    for group, batches in scores.items():
        column = label + group
        value = row[column]
        if not batches:
            require(value == ("未执行" if label == "首轮" else "未复测"), f"{key}: untested {column}")
            continue
        parts = value.split("。")
        require(len(parts) == len(batches), f"{key}: separate {column} batches")
        for part, (number, counts) in zip(parts, batches.items(), strict=True):
            require(
                part.startswith(number + " ") and re.findall(r"\d+/\d+", part) == counts,
                f"{key}: wrong {column} batch or counts",
            )
            if key == "INT-044" and label == "复测" and group in "AB":
                require("首次对照未取得报告" in part, f"{key}: missing initial reentry failure")
    return files


def check_row(row, first, current):
    key = row["编号"]
    priority, line, source = current
    original, owners, initial, repeats = SERIES[key]
    require((row["首报优先级"], row["首报提交"], row["首报行"]) == first, f"{key}: wrong first report")
    require((row["优先级"], row["快照行"]) == (priority, line), f"{key}: wrong snapshot")
    require(
        row["原批次"] == original and set(prior.tokens(row["责任分支"], key)) == owners,
        f"{key}: wrong batch or branch",
    )
    require(row["修复提交"] == "未交付" and row["状态"] == "未关闭", f"{key}: unexpected closure")
    require(row["归因边界"].startswith(("待核，", "待裁决，", "已定位，")), f"{key}: unclear attribution")
    declared = prior.declared(source)
    if key == "INT-048":
        detail = prior.read(SNAPSHOT, "docs/issues/INT-048.md").decode().splitlines()[2]
        declared.update(prior.declared(detail.split("。")[1]))
    given = set()
    for field, allowed in prior.inventory(batch(original)[0]["main"]).items():
        names = set(prior.tokens(row[field], key))
        require(names <= allowed, f"{key}: ID outside inventory for {field}")
        given.update(names)
    require(given == declared, f"{key}: unreported or missing IDs {sorted(given ^ declared)}")
    files = check_evidence(row, "首轮", initial) | check_evidence(row, "复测", repeats)
    cited = set(prior.LINK.findall(source))
    require(not cited or cited & files, f"{key}: missing source evidence")


def validate(text):
    lines = text.splitlines()
    require(lines and lines[0].split("\t") == FIELDS, "Wrong handoff columns")
    rows = []
    for index, line in enumerate(lines[1:], 2):
        cells = line.split("\t")
        require(
            len(cells) == len(FIELDS)
            and all(c and c.strip() == c and c.isprintable() and c[0] not in "@+=-" for c in cells),
            f"Line {index}: empty, unsafe or malformed fields",
        )
        rows.append(dict(zip(FIELDS, cells, strict=True)))
    require([r["编号"] for r in rows] == list(SERIES), "Missing, reordered or duplicate issue")
    first, current = history()
    for row in rows:
        key = row["编号"]
        check_row(row, first[key], current[key])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, nargs="?", default=TABLE)
    rows = validate(parser.parse_args().table.read_text(encoding="utf-8"))
    result = {field: Counter(r[field] for r in rows) for field in ("优先级", "原批次", "状态")}
    print(json.dumps({"快照": SNAPSHOT, "问题数": len(rows), **result}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
