"""Join authoritative product IDs to their pinned evidence, keeping upstream status separate from our runs."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re

from batch import BE, FE, ROOT, git, read_pins, require, validate

BOOK = "docs/product-inventory"
RELATIONS = ("transport", "requires", "examples")


def index(rows, label):
    result = {}
    for row in rows:
        name = row["id"]
        require(name not in result, f"Duplicate {label}: {name}")
        result[name] = row
    require(result, f"Empty {label}")
    return result


def exact(reference, actual, label):
    missing, extra = sorted(set(reference) - set(actual)), sorted(set(actual) - set(reference))
    require(not missing and not extra, f"{label}: missing={missing[:8]}, extra={extra[:8]}")


def terminals(name, rows, path=()):
    require(name in rows and name not in path, f"Missing or cyclic successor: {name}")
    row = rows[name]
    if "life" not in row:
        return {name}
    require(row["life"] == "已替换" and row.get("successors"), f"Unresolved lifecycle: {name}")
    return {end for key in row["successors"] for end in terminals(key, rows, (*path, name))}


def jsonlines(sha, path):
    return map(json.loads, git(ROOT, "show", f"{sha}:{path}").splitlines())


def domains(sha, section, prefix):
    folder = f"{BOOK}/{section}"
    names = git(ROOT, "ls-tree", "--name-only", sha + ":" + folder).decode().splitlines()
    for name in sorted(names):
        if re.fullmatch(prefix + r"\d\d\.jsonl", name):
            yield from jsonlines(sha, f"{folder}/{name}")


def latest(row):
    return (row["updates"] or [row["implementation"]])[-1]


def refs(row):
    delta = row.get("delta")
    if isinstance(delta, dict):
        delta = delta["evidence"]
    return [
        field + ":" + value
        for field in (
            "rust",
            "skipped",
            "conditions",
            "unconfirmed",
            "supplement",
            "follow",
            "assertions",
            "driver",
            "relatedPython",
            "unit",
            "scripts",
            "relatedRuns",
            "handlers",
            "suites",
        )
        for value in row.get(field, [])
    ] + (["delta:" + delta] if delta else [])


def cell(value):
    text = "|".join(value) if isinstance(value, list) else value
    if not text:
        return "—"
    return "'" + text if text.lstrip().startswith(("@", "=", "+", "-")) else text


def table(path, fields, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(fields.split())
        for row in rows:
            require(len(row) == len(fields.split()), f"Column mismatch for {path.name}")
            writer.writerow([cell(v) for v in row])


def protocols(api, web, ops, ws, features):
    paths = {
        method.upper() + " " + path
        for path, methods in api["paths"].items()
        for method in methods
        if method.lower() in {"get", "put", "post", "patch", "delete", "head", "options", "trace"}
    }
    http = [name for op, item in web.items() if op.startswith("H") for name in item["transport"]]
    require(len(http) == len(set(http)), "Duplicate HTTP route")
    exact(paths, http, "OpenAPI")
    messages = {}
    for op, item in ops.items():
        require(
            item["owners"] and set(item["owners"] + item["alsoDeclaredBy"]) <= features.keys(),
            f"Unknown owner: {op}",
        )
        if op[0] not in "ET":
            continue
        channel = {"E": "events", "T": "terminal"}[op[0]]
        require(web[op]["transport"] == ["WEBSOCKET /api/v2/" + channel], f"Unexpected channel: {op}")
        for message in item["messages"]:
            key = channel, message
            require(key not in messages, f"Duplicate WS mapping: {key}")
            messages[key] = op
    extracted = []
    for row in ws:
        key = row["通道"], row["消息或控制"]
        related = row["功能编号"].split(",")
        require(key in messages and set(related) <= features.keys(), f"Unknown WS binding: {key}")
        extracted.append([messages.pop(key), *key, row["方向"], related, row["行为与约束"]])
    require(not messages, "Unaccounted WebSocket messages")
    return len(http), extracted


def build(pins, dest):
    validate(pins)
    base = pins["main"]

    def book(path):
        return index(jsonlines(base, f"{BOOK}/{path}.jsonl"), path)

    features = index(domains(base, "features", "F"), "features")
    ui = index(domains(base, "interactions", "W"), "interactions")
    links = book("mappings/interaction-feature")
    web, ops = book("contracts/web"), book("mappings/operations")
    fa, wa, oa = (book("acceptance/" + v) for v in ("feature", "interaction", "operations"))
    fe = index(jsonlines(pins[FE], "docs/progress/frontend.jsonl"), "FE")
    be = index(jsonlines(pins[BE], "docs/progress/backend.jsonl"), "BE")
    for original, source, tag in (
        (features, fa, "F tests"),
        (ui, wa, "W tests"),
        (web, oa, "operation tests"),
        (web, ops, "operations"),
        (features, be, "BE"),
        (ui, fe, "FE"),
        (ui, links, "W→F"),
    ):
        exact(original, source, tag)
    api = json.loads(git(ROOT, "show", f"{base}:docs/api-v2.json"))
    http, frames = protocols(api, web, ops, jsonlines(base, f"{BOOK}/contracts/websocket.jsonl"), features)
    active = {k for k, v in ui.items() if "life" not in v}
    by_feature, by_op, by_owner = defaultdict(list), defaultdict(list), defaultdict(list)
    rows = []
    frontend = Counter()
    for name, item in sorted(ui.items()):
        owners = links[name]["features"]
        require(bool(owners) and set(owners) <= features.keys(), f"Unmapped: {name}")
        exact(owners, fe[name]["features"], name)
        live = name in active
        require((fe[name]["life"] == "生效") == live, f"Lifecycle mismatch: {name}")
        successors = [] if live else sorted(terminals(name, ui))
        for field in RELATIONS:
            require(set(item.get(field, [])) <= ops.keys(), f"Unknown {field} on {name}")
        state = latest(fe[name])
        if live:
            frontend[state["status"]] += 1
            for f in owners:
                by_feature[f].append(name)
            for op in item["transport"]:
                by_op[op].append(name)
        rows.append(
            [
                name,
                item["name"],
                owners,
                *(item.get(k, []) for k in RELATIONS),
                successors,
                wa[name]["scope"],
                refs(wa[name]),
                state["status"],
                state.get("commit"),
                state.get("evidence", {}).get("references", []),
            ]
        )
    for op, item in sorted(ops.items()):
        for f in item["owners"]:
            by_owner[f].append(op)
    queue = {name for name, row in be.items() if row["queue"]} | {"F21-140", "F21-141"}
    require(queue <= features.keys(), "Unknown BE task")
    backend = Counter(latest(be[name])["status"] for name in queue)
    independent = Counter()
    func = []
    for name, item in sorted(features.items()):
        state = latest(be[name])
        channel = (
            "交互"
            if by_feature[name]
            else (
                "前端与服务"
                if item["frontend"] and item["backend"]
                else "前端"
                if item["frontend"]
                else "服务或运维"
            )
        )
        if not by_feature[name]:
            independent[channel] += 1
        func.append(
            [
                name,
                item["name"],
                channel,
                by_feature[name],
                by_owner[name],
                fa[name]["scope"],
                refs(fa[name]),
                item["accept"] if not by_feature[name] or not refs(fa[name]) else "",
                be[name]["priority"],
                "队列" if name in queue else "其他",
                state["status"],
                state.get("commit"),
                state.get("evidence", {}).get("source", ""),
            ]
        )
    operations = [
        [op, web[op]["transport"], v["owners"], v["alsoDeclaredBy"], by_op[op], v["messages"], refs(oa[op])]
        for op, v in sorted(ops.items())
    ]
    summary = dict(
        pins=pins,
        features=len(features),
        active=len(active),
        replaced=len(ui) - len(active),
        independent=dict(independent),
        missingDirectTests=[name for name, record in sorted(fa.items()) if record["scope"] == "待补直接用例"],
        operations=len(ops),
        http=http,
        wsChannels=sorted({r[1] for r in frames}),
        wsRows=len(frames),
        frontend=dict(frontend),
        backendQueue=dict(backend),
        backendAll=dict(Counter(latest(row)["status"] for row in be.values())),
    )
    dest.mkdir(parents=True, exist_ok=False)
    table(
        dest / "features.tsv",
        "F 名称 验收入口 生效W 主责操作 主线证据类型 主线证据 无直接交互或用例时的验收条件 优先级 Rust任务 Rust记录 来源提交 后端证据",
        func,
    )
    table(
        dest / "interactions.tsv",
        "W 名称 归属F 直接操作 前置 示例 替换终点 主线证据类型 主线证据 前端记录 来源提交 前端证据",
        rows,
    )
    table(dest / "operations.tsv", "操作 传输 主责F 其他声明 直接W 消息 原版用例", operations)
    table(dest / "websocket.tsv", "操作 通道 消息 方向 归属F 行为与约束", frames)
    (dest / "counts.json").write_text(
        json.dumps(summary, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    )
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pins", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    print(json.dumps(build(read_pins(args.pins), args.output), ensure_ascii=False, indent=2))
