"""Check the manually reviewed integration issue handoff against immutable local Git objects."""

import argparse
from collections import Counter
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, INT, ROOT, git, require
from coverage_index import BOOK, domains, index, jsonlines

SNAPSHOT = "18484c90cb3e390470ecde37cd994b5d21f2927b"
REPORT = "docs/issues/README.md"
TABLE = ROOT / "docs/issues/initial.tsv"
FIELDS = (
    "编号 优先级 首报优先级 首报提交 首报行 快照行 原批次 责任分支 核查对象 F W 接口 环境 最小复现 "
    "预期 失败位置 首轮A 首轮B 首轮C 首轮D 复测A 复测B 复测C 复测D 原生次数 归因边界 修复提交 "
    "复验条件 首轮证据 复测证据"
).split()
HEADER = re.compile(r"^(?:\| |- \*\*)(INT-\d{3}) · (P[0-3])\b")
LINK = re.compile(r"\.\./acceptance/(\d{3}/[\w.-]+)")
REFERENCE = re.compile(r"(\d{3})/([A-Za-z0-9_-]+\.(jsonl|json|md))(?:#([\w.,/-]+))?")
DIGEST = re.compile("[0-9a-f]{64}")


def read(sha, path):
    return git(ROOT, "show", f"{sha}:{path}")


def reports(text):
    """Use the first priority-bearing entry. A later section may revisit the same issue."""
    found = {}
    for number, line in enumerate(text.splitlines(), 1):
        if match := HEADER.match(line):
            key, priority = match.groups()
            found.setdefault(key, (priority, str(number), line))
            require(priority == found[key][0], f"{key}: conflicting priorities")
    return found


@cache
def history():
    first = {}
    revisions = git(ROOT, "log", "--reverse", "--format=%H", SNAPSHOT, "--", REPORT)
    for sha in revisions.decode().splitlines():
        for key, (priority, number, _) in reports(read(sha, REPORT).decode()).items():
            first.setdefault(key, (priority, sha, number))
    current = reports(read(SNAPSHOT, REPORT).decode())
    keys = [f"INT-{n:03}" for n in range(1, len(current) + 1)]
    require(current and set(keys) == current.keys() == first.keys(), "Missing issue in report history")
    return keys, first, current


@cache
def inventory(main):
    features = index(domains(main, "features", "F"), "F")
    interactions = index(domains(main, "interactions", "W"), "W")
    ops = index(jsonlines(main, f"{BOOK}/contracts/web.jsonl"), "operation")
    active = {key for key, item in interactions.items() if "life" not in item}
    return {"F": set(features), "W": active, "接口": set(ops)}


@cache
def batch(number):
    folder = f"docs/acceptance/{number}/"
    files = set(git(ROOT, "ls-tree", "--name-only", SNAPSHOT + ":" + folder[:-1]).decode().splitlines())
    receipt = "matrix.json" if "matrix.json" in files else "increment.json"
    matrix = json.loads(read(SNAPSHOT, folder + receipt))
    versions = read(SNAPSHOT, folder + "versions.json")
    pins = json.loads(read(SNAPSHOT, f"integration/batches/{number}.json"))
    require(
        set(pins) == {"main", FE, BE, INT}
        and pins == {k: v["commit"] for k, v in matrix["branches"].items()}
        and matrix["branches"] == json.loads(versions)["branches"]
        and sha256(versions).hexdigest() == matrix["versions"]
        and matrix["batch"] == json.loads(versions)["batch"],
        f"{number}: incorrect source or version receipt",
    )
    groups = matrix["groups"]
    require(groups and groups.keys() <= set("ABCD"), f"{number}: unknown group")
    for item in groups.values():
        require(
            item["run"]
            and DIGEST.fullmatch(item["binarySha256"])
            and DIGEST.fullmatch(item["frontendSha256"]),
            f"{number}: incomplete artifact reference",
        )
    return pins["main"], matrix["batch"], set(groups), files


def tokens(value, key):
    items = value.split("|")
    require(all(items) and len(items) == len(set(items)), f"{key}: duplicate or missing item")
    return items


def declared(source):
    """Read the mapping clause only. A later comparison may refer to a different issue."""
    clause = source.split("|")[2] if source.startswith("|") else source.split("。", 1)[0]
    found = set(re.findall(r"(?<![A-Za-z0-9])[ET]\d{2}(?!\d)", clause))
    pattern = r"(?<![A-Za-z0-9])([FW]\d{2}-|H)(\d{3})((?:[、/～]\d{3})*)(?!\d)"
    for prefix, number, tail in re.findall(pattern, clause):
        prior = int(number)
        found.add(prefix + number)
        for separator, value in re.findall(r"([、/～])(\d{3})", tail):
            last = int(value)
            start = prior + 1 if separator == "～" else last
            require(start <= last, f"Invalid range in {clause}")
            found.update(f"{prefix}{n:03}" for n in range(start, last + 1))
            prior = last
    return found


def mappings(row, source, valid):
    key = row["编号"]
    stated = set()
    for column, allowed in valid.items():
        value = row[column]
        if value.startswith(("不适用，", "未映射，")):
            require(len(value.split("，", 1)[1].strip()) > 1, f"{key}: missing {column} reason")
            continue
        names = set(tokens(value, key))
        require(names <= allowed, f"{key}: invalid {column} {sorted(names - allowed)}")
        stated.update(names)
    required = declared(source)
    require(required <= stated, f"{key}: missing reported IDs {sorted(required - stated)}")


@cache
def evidence_file(number, name, kind):
    _, run, groups, files = batch(number)
    require(name in files, f"{number}: missing evidence {name}")
    data = read(SNAPSHOT, f"docs/acceptance/{number}/{name}")
    if kind == "md":
        require(data.strip(), "Empty report")
        return None
    if kind == "json":
        doc = json.loads(data)
        require(doc.get("matrix", doc.get("batch")) == run, f"{name}: wrong batch")
        return doc
    records = [json.loads(line) for line in data.splitlines()]
    require(
        records and all(r["batch"] == run and r["group"] in groups for r in records),
        f"{name}: unrelated run or group",
    )
    return records


def evidence(value, issue, original=None):
    files = set()
    cases = set()
    for ref in tokens(value, issue):
        match = REFERENCE.fullmatch(ref)
        require(match, f"{issue}: invalid evidence path {ref}")
        number, name, kind, selector = match.groups()
        require(not original or number == original, f"{issue}: first evidence from another batch")
        doc = evidence_file(number, name, kind)
        files.add(f"{number}/{name}")
        if kind == "jsonl":
            if selector:
                chosen = selector.split(",")
                actual = {r.get("case") for r in doc}
                require(
                    len(chosen) == len(set(chosen)) and set(chosen) <= actual,
                    f"{issue}: missing case {ref}",
                )
                cases.update(chosen)
            else:
                require(all("case" not in r for r in doc), f"{issue}: missing case selector")
        elif kind == "json" and selector:
            for part in selector.split("/"):
                require(isinstance(doc, dict) and part in doc, f"{issue}: missing JSON key {ref}")
                doc = doc[part]
            require(doc is not None, f"{issue}: empty record {ref}")
        else:
            require(not selector, f"{issue}: unexpected selector")
    require(any(f.endswith((".json", ".jsonl")) for f in files), f"{issue}: no machine evidence")
    return files, cases


def check_row(row, first, current):
    key = row["编号"]
    priority, number, source = current
    require((row["优先级"], row["快照行"]) == (priority, number), f"{key}: wrong snapshot entry")
    require((row["首报优先级"], row["首报提交"], row["首报行"]) == first, f"{key}: wrong first report")
    require(set(tokens(row["责任分支"], key)) <= {"main", FE, BE, INT}, f"{key}: unknown branch")
    require(row["归因边界"].startswith(("待核，", "待裁决，", "已定位，")), f"{key}: unclear attribution")
    require(row["修复提交"] == "未交付", f"{key}: initial report must not claim a delivered fix")
    original = row["原批次"]
    require(re.fullmatch(r"\d{3}", original), f"{key}: invalid batch")
    main, _, groups, _ = batch(original)
    mappings(row, source, inventory(main))
    for g in set("ABCD") - groups:
        require(row["首轮" + g] == "未执行", f"{key}: group {g} not built in {original}")
    files, cases = evidence(row["首轮证据"], key, original)
    retests = set()
    repeated = any(row["复测" + group] != "未复测" for group in "ABCD")
    require(repeated == (row["复测证据"] != "未复测"), f"{key}: inconsistent retest")
    if repeated:
        more, retests = evidence(row["复测证据"], key)
        files.update(more)
    cited = set(LINK.findall(source))
    require(not cited or cited & files, f"{key}: missing source evidence")
    if "无直接 W" in source:
        require(row["W"].startswith("不适用，"), f"{key}: no direct interaction in report")
    if source.startswith("|"):
        expected = set(source.split("|")[3].strip().split("，")[0].split("、"))
        if key == "INT-007":
            # The table reports the adapted check. Its original failure is in the shared prompts run.
            require(expected <= retests, f"{key}: missing adapted check")
            expected = {"prompts"}
        require(expected <= cases, f"{key}: missing first scenario")


def validate(text):
    keys, first, current = history()
    lines = text.splitlines()
    require(lines and lines[0].split("\t") == FIELDS, "Wrong handoff columns")
    rows = []
    for i, line in enumerate(lines[1:], 2):
        cells = line.split("\t")
        require(
            len(cells) == len(FIELDS)
            and all(c.strip() == c and c and c.isprintable() and c[0] not in "@+=-" for c in cells),
            f"Line {i}: empty, unsafe or malformed fields",
        )
        rows.append(dict(zip(FIELDS, cells, strict=True)))
    require([r["编号"] for r in rows] == keys, "Incomplete, reordered or duplicate issue IDs")
    for row in rows:
        key = row["编号"]
        check_row(row, first[key], current[key])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, nargs="?", default=TABLE)
    rows = validate(parser.parse_args().table.read_text(encoding="utf-8"))
    result = {field: Counter(r[field] for r in rows) for field in ("优先级", "首报优先级", "原批次")}
    print(json.dumps({"快照": SNAPSHOT, "问题数": len(rows), **result}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
