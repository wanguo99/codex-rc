"""The only editable source for behavior descriptions is domains/Fxx.psv."""

import argparse
from collections import defaultdict
from functools import cache
import json
import re

from common import DOC, WORK, BASE, read, require
from scan import http_contract

FIELDS = "编号 功能名 触发与实际流程 条件与适用范围 前端实现 Python及工具实现 接口与协议 数据依赖 失败与保护 Rust状态 Rust实现 Rust结论及差距 测试依据 验收条件".split()
STATUS = ("已实现", "部分实现", "占位实现", "未实现", "前端直接复用", "不适用", "待核实")
DOMAINS = json.loads(read(DOC / "domains.json"))
PREFIX = {4: "frontend/src/", 5: "backend/codex_rc/", 10: "rust/src/", 12: ""}
REFERENCE = re.compile(r"(\^?[\w./@+-]+):([1-9]\d*)$")
ROUTE = re.compile(r"(GET|HEAD|POST|PUT|OPTIONS|PATCH|DELETE|WS) (/\S*)$")
WS = {"WS /api/v2/events", "WS /api/v2/terminal"}


def index(side):
    with (WORK / f"{side}.jsonl").open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


@cache
def paths():
    db = json.loads(read(WORK / "unassigned.json"))
    return {p: "main" for p in db["main"]} | {p: "rust" for p in db["rust"]}


@cache
def source(path):
    return read(WORK / BASE[paths()[path]] / path).splitlines()


def locations(col, value):
    if value == "-":
        return
    for loc in value.split(";"):
        m = REFERENCE.fullmatch(loc)
        require(m, f"位置格式 {loc}")
        key, num = m.groups()
        path = key[1:] if key.startswith("^") else PREFIX[col] + key
        require(path in paths(), f"没有文件 {path}")
        i = int(num)
        require(i <= len(source(path)) and source(path)[i - 1].strip(), f"空白或超出文件 {path}:{i}")
        yield path, i


def routes(row):
    for part in row[6].split(";"):
        if ROUTE.fullmatch(part.strip()):
            yield part.strip()


def mapping(rows):
    by_route = defaultdict(set)
    anchors = defaultdict(lambda: defaultdict(set))
    for row in rows:
        for route in routes(row):
            by_route[route].add(row[0])
        for col in PREFIX:
            for p, i in locations(col, row[col]):
                anchors[p][i].add(row[0])
    return anchors, by_route


def load(draft=False):
    rows = []
    errors = []
    file_set = {p.stem for p in (DOC / "domains").glob("*.psv")}
    if not draft:
        require(file_set == DOMAINS.keys(), f"领域文件 {file_set ^ DOMAINS.keys()}")
    for domain in sorted(file_set):
        last = 0
        for line, raw in enumerate(read(DOC / f"domains/{domain}.psv").splitlines(), 1):
            row = raw.split("|")
            try:
                require(len(row) == len(FIELDS), f"字段 {len(row)}")
                require(all(x.strip() == x and x and "\t" not in x for x in row), "空字段或多余空白")
                require(re.fullmatch(domain + r"-\d{3,}", row[0]), "编号格式")
                number = int(row[0][4:])
                require(number > last, "编号重复或乱序")
                last = number
                require(row[9] in STATUS, f"状态 {row[9]}")
                require(row[4] != "-" or row[5] != "-", "缺主线依据")
                if row[9] in STATUS[:3]:
                    require(row[10] != "-", "缺 Rust 对照位置")
                if row[9] == STATUS[4]:
                    require(row[4] != "-", "复用需有界面位置")
                for col in PREFIX:
                    for path, i in locations(col, row[col]):
                        if col == 10 and not path.startswith(
                            ("scripts/", "rust/", ".github/", "packaging/", "docs/", "frontend/")
                        ):
                            raise ValueError(f"复查 Rust 位置 {path}")
                rows.append(row)
            except ValueError as err:
                errors.append(f"{domain}:{line} {err}")
    _, by_route = mapping(rows)
    spec, _ = http_contract(WORK / BASE["main"])
    missing = (spec | WS) - by_route.keys()
    invalid = {s for s in by_route.keys() - spec - WS if " /api/v2/" in s}
    if draft:
        print(len(rows), "rows", len(errors), "errors", len(spec & by_route.keys()), "HTTP")
        print(*errors, sep="\n")
        print("unmatched", sorted(invalid))
        print("remaining", *sorted(missing), sep="\n")
    else:
        require(not errors, "\n".join(errors))
        require(set(DOMAINS) >= {f"F{i:02d}" for i in range(1, 25)}, "初始功能域缺失")
        require(set(DOMAINS) == {r[0][:3] for r in rows}, "存在空白领域")
        require(len({r[1] for r in rows}) == len(rows), "功能重名，请核对是否重复或完善标题")
        ids = {r[0] for r in rows}
        for r in rows:
            mentioned = set(re.findall(r"F\d\d-\d{3,}", " ".join(r[1:])))
            require(mentioned <= ids, f"{r[0]} 无效的关联编号 {mentioned - ids}")
        require(not missing and not invalid, f"缺失 {sorted(missing)}，额外 {sorted(invalid)}")
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--draft", action="store_true")
    print(len(load(p.parse_args().draft)), "items")
