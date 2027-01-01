"""离线查询固定主线的 Web 行为、源码核销、接口与实测位置。"""

import argparse
import json
from pathlib import Path
import sys

from snapshot import BOOK


def rows(name):
    with (BOOK / (name + ".jsonl")).open(encoding="utf8") as f:
        for line in f:
            yield json.loads(line)


def index(name):
    return {r["id"]: r for r in rows(name) if "id" in r}


def location(look):
    name, _, position = look.partition(":")
    lo, _, hi = position.partition("-")
    low = int(lo or 1)
    high = int(hi or lo or sys.maxsize)
    if low < 1 or high < low:
        raise ValueError("行号从 1 开始，结束行不能小于起始行")
    if not name or (position and not lo):
        raise ValueError("请指定文件和有效的行号")
    return name, low, high


def segments(look):
    name, low, high = location(look)
    group = None
    for item in rows("source-ledger"):
        path = Path(item["file"])
        candidates = (str(path), str(path.relative_to("frontend")))
        if "tests" not in path.parts:
            candidates += (path.stem, path.name)
        if name not in candidates:
            continue
        if item["record"] == "group":
            group = item
        elif item["record"] == "remove" and item["start"] <= high and item["end"] >= low:
            yield dict(
                file=item["file"],
                start=item["start"],
                end=item["end"],
                reason=group["reason"],
                support=group.get("supportReason"),
                domains=group["domains"],
                refs=item.get("refs", []),
            )


def directives(source, rule):
    name, low, high = location(source) if source else ("", 1, sys.maxsize)
    observations = {}
    for item in rows("control-evidence"):
        if not item.get("bindings"):
            continue
        file = item["source"].partition(":")[0]
        for a, b, selector, names in item["bindings"]:
            observations[file, a, b, selector] = {e: item["observed"][e] for e in names}
    for item in rows("source-ledger"):
        if item["record"] != "file":
            continue
        path = Path(item["file"])
        if name and name not in (str(path), path.stem, path.name, str(path.relative_to("frontend"))):
            continue
        for a, b, kind, ids, expression in item.get("bindings", []):
            selector = expression.split("=", 1)[0]
            if b < low or a > high or (rule is not None and selector != rule):
                continue
            yield dict(
                source=item["file"] + f":{a}-{b}",
                kind=kind,
                expression=expression,
                refs=ids,
                observed=observations.get((item["file"], a, b, selector)),
            )


def implementation(row, look):
    name, low, high = location(look)
    for ref in [p for p, _ in row["handlers"]] + list(row["symbols"]):
        path, a, b = location(ref)
        if (
            a <= high
            and b >= low
            and (
                path == name
                or path.endswith("/" + name)
                or Path(path).stem == name
                or name in row["symbols"].get(ref, ())
                or any(name == func for p, func in row["handlers"] if ref == p)
            )
        ):
            return True
    return False


def addresses(item):
    return list(dict.fromkeys(item["transport"] + item["requires"] + item["examples"]))


def related(item, key):
    return key in item["verification"]["tests"] or key in item["verification"]["python"]


def changed_files(name):
    """Look up exact changed paths and their old and new owners, including deletions."""
    hits = []
    for row in rows("changed-files"):
        path = row["file"]
        if path != name and not path.endswith("/" + name) and Path(path).stem != name:
            continue
        keys = {
            side: sorted({key for h in row["hunks"] if h[side] for key in h[side]["refs"]})
            for side in ("old", "new")
        }
        hits.append(dict(file=path, reason=row["reason"], **keys))
    if not hits:
        raise ValueError(f"两版改动对照中无此文件 {name}")
    return hits


def select(args):
    table = index("entries")
    changes = index("changes") if args.change else {}
    files = changed_files(args.changed_file) if args.changed_file else []
    owners = {k for row in files for side in ("old", "new") for k in row[side]}
    api = index("api-index")
    tests = index("test-evidence")
    for key, data in [(args.key, table), (args.api, api), (args.test, tests)]:
        if key and key not in data:
            raise ValueError(f"未找到编号 {key}")
    if args.domain and not any(key.startswith(args.domain + "-") for key in table):
        raise ValueError(f"未找到功能域 {args.domain}")
    cuts = list(segments(args.source)) if args.source and not args.binding else []
    bound = list(directives(args.source, args.binding)) if args.binding else []
    ref_ids = {ident for cut in cuts + bound for ident in cut["refs"]}
    implementations = [key for key, item in api.items() if args.python and implementation(item, args.python)]
    selected = []
    for key, item in table.items():
        if files and key not in owners and not any(k in owners for k in addresses(item)):
            continue
        if args.change and changes.get(key, {}).get("kind", "same") != args.change:
            continue
        if args.key and key != args.key:
            continue
        if args.domain and not key.startswith(args.domain + "-"):
            continue
        if args.api and args.api not in addresses(item):
            continue
        if args.relation:
            if args.api not in item[args.relation]:
                continue
            if args.relation == "requires" and args.api in item["transport"]:
                continue
        if args.test and not related(item, args.test):
            continue
        if (args.source or args.binding) and key not in ref_ids:
            continue
        if args.python and not any(k in implementations for k in addresses(item)):
            continue
        if args.search and not any(
            args.search.casefold() in txt.casefold() for txt in item.values() if isinstance(txt, str)
        ):
            continue
        selected.append(item)
    detail = bool(args.key or args.detail)
    codes = list(dict.fromkeys(k for item in selected for k in addresses(item))) if detail else []
    anchors = (
        list(
            dict.fromkeys(
                k for item in selected for k in item["verification"]["tests"] + item["verification"]["python"]
            )
        )
        if detail
        else []
    )
    for key in implementations:
        if key not in codes:
            codes.append(key)
    if args.api and args.api not in codes:
        codes.insert(0, args.api)
    if args.test:
        if args.test not in anchors:
            anchors.insert(0, args.test)
        for key in tests[args.test].get("routes", []):
            if key not in codes:
                codes.append(key)
    return dict(
        entries=selected,
        changedFiles=files,
        sections=cuts,
        bindings=bound,
        api=[api[k] for k in codes],
        tests=[tests[k] for k in anchors],
    )


def show(data, detail):
    for item in data["changedFiles"]:
        print(item["file"], item["reason"], "旧侧关联", len(item["old"]), "新侧关联", len(item["new"]))
    for cut in data["sections"]:
        print(
            f"{cut['file']}:{cut['start']}-{cut['end']}",
            cut["reason"],
            " ".join(cut["refs"]) or "关联域 " + " ".join(cut["domains"]),
        )
        if cut["support"]:
            print("  ", cut["support"])
    for row in data["bindings"]:
        print(row["source"], row["expression"], *row["refs"])
        if row["observed"] is None:
            print("  组件传递")
        else:
            for event, suites in row["observed"].items():
                print("  DOM", event, *suites)
    for item in data["entries"]:
        print(item["id"], item["name"], "·", item["trigger"], "·", item["screen"])
        if not detail:
            continue
        for key, label in (
            ("when", "前提"),
            ("access", "权限"),
            ("result", "结果"),
            ("otherwise", "例外"),
            ("boundary", "限制"),
            ("sources", "源码"),
            ("transport", "处理"),
            ("requires", "上游"),
            ("examples", "示例"),
        ):
            value = item[key]
            if value:
                print(" ", label, " ".join(value) if isinstance(value, list) else value)
        proof = item["verification"]
        print(" ", proof["status"], *proof["tests"], *proof["python"])
    for line in data["api"]:
        print(line["id"], *line["transport"], line["kind"], line["behavior"])
        if line["browser"]:
            print("  前端", *line["browser"])
        if line.get("calls"):
            print("  调用表达式", *line["calls"])
        print("  路由", *[name + " " + source for source, name in line["handlers"]])
        if line.get("commands"):
            print("  写入动作", *line["commands"])
        for ref in line["python"] + line.get("sharedPython", []):
            print("  Python" if ref in line["python"] else "  共享检查", ref, *line["symbols"][ref])
        print("  进入处理函数的用例", *line["pythonTests"])
    for row in data["tests"]:
        print(row["id"], row["source"], row.get("case", ""))
        for file, line, name in row.get("handlers", []):
            print("  Python", f"backend/codex_rc/{file}:{line}", name)
        for suite, (hit, assertions) in row.get("runs", {}).items():
            print(
                " ",
                suite,
                "首个命中行",
                hit,
                "同步断言",
                " ".join(f"{a}行×{n}" for a, n in assertions) or "—",
            )
            if other := row.get("observed", {}).get(suite):
                print("  ", *[f"{a}行 {kind}" for a, kind in other])
    print(
        "匹配入口", len(data["entries"]), "· 源码段", len(data["sections"]), "· 绑定", len(data["bindings"])
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", nargs="?", type=str.upper, help="入口编号，如 W17-025")
    parser.add_argument("--domain", type=str.upper, help="功能域，如 W17")
    parser.add_argument("--api", type=str.upper, help="处理、上游或示例编号，如 H053、E01、T01、P01")
    parser.add_argument(
        "--change",
        choices=["new", "revised", "refs", "same"],
        help="按上版清单筛选新增编号、内容修订、仅定位变化或沿用记录",
    )
    parser.add_argument(
        "--changed-file", help="按两版差异行反查入口，接受路径、文件名或短名，如 session_order.py"
    )
    relations = parser.add_mutually_exclusive_group()
    for option, field, help_text in [
        ("--direct", "transport", "直接处理指定接口的记录"),
        ("--upstream", "requires", "仅依赖指定接口且不直接处理它的记录"),
        ("--example", "examples", "指定接口的教程和保留适配器"),
    ]:
        relations.add_argument(option, dest="relation", action="store_const", const=field, help=help_text)
    parser.add_argument("--source", help="源码短名或前端路径，可加原始行号或范围，如 SessionWorkspace:2514")
    parser.add_argument("--binding", help="精确匹配 Vue 指令，保留修饰符，如 @keydown.esc.stop、v-model")
    parser.add_argument("--python", help="Python 文件、行号范围或限定函数名，如 server/controls.py:618-633")
    parser.add_argument("--test", type=str.upper, help="直接关联的 V/Y 号，Y 号另展示实测路由")
    parser.add_argument("--search", help="入口正文或标题关键词")
    parser.add_argument("--detail", action="store_true", help="为每条匹配展示详情")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()
    if args.relation and not args.api:
        parser.error("按关系筛选时还需指定 --api")
    if not any(
        [
            args.key,
            args.domain,
            args.api,
            args.source,
            args.test,
            args.search,
            args.binding,
            args.python,
            args.change,
            args.changed_file,
        ]
    ):
        parser.error("请指定入口编号或筛选条件")
    try:
        result = select(args)
    except ValueError as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        show(result, args.detail or args.key)


if __name__ == "__main__":
    main()
