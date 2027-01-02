"""Join HTTP method + path shape. Names of Axum placeholders vary by module."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
from common import BASE, WORK, ROOT, require
from catalog import WS, index, source
from scan import http_contract

RUST_STUB = "rust/src/stubs.rs"
STUB = re.compile(r'\(Method::([A-Z]+),\s*"([^"]+)",\s*(\w+)\)')
ROUTE = re.compile(r'\.route\(\s*"(/[^"]+)",\s*')
METHOD = re.compile(r"(?:axum::routing::)?(get|post|delete|patch|put)\(\s*([\w:]+|\|)")
EXTRA = "POST /api/v2/enroll-macos-ssh"
MISSING_HTTP = {"PATCH /api/v2/session-order"}


def shape(key):
    return re.sub(r"\{[^{}]*\}", "{}", key)


def stock():
    http, _ = http_contract(WORK / BASE["main"])
    return {shape(k): k for k in sorted(http | WS)}


def rust_routes():
    standard = stock()
    found = {}

    def put(key, path, n, handler, kind="注册"):
        if key == "GET /api/v2/events":
            key = "WS /api/v2/events"
        full = standard.get(shape(key), key)
        require(full not in found, f"重复注册 {key}")
        found[full] = [path, n, handler, kind]

    raw = "\n".join(source(RUST_STUB))
    stubs = []
    for n, line in enumerate(raw.splitlines(), 1):
        if m := STUB.search(line):
            verb, path, reply = m.groups()
            key = verb + " /api/v2" + path
            put(key, RUST_STUB, n, reply, "明确拒绝" if reply == "Refuse" else "占位响应")
            stubs.append(
                {
                    "method": verb,
                    "path": "/api/v2" + path,
                    "reply": re.sub("([a-z])([A-Z])", r"\1_\2", reply).lower(),
                }
            )
    for filename in ("auth", "connections", "catalog", "operations", "directories", "preferences", "web"):
        path = f"rust/src/{filename}.rs"
        src = "\n".join(source(path))
        for m in ROUTE.finditer(src):
            n = src.count("\n", 0, m.start()) + 1
            at = m.end()
            count = 0
            while hit := METHOD.match(src, at):
                verb, handler = hit.groups()
                put(verb.upper() + " /api/v2" + m[1], path, n, handler if handler != "|" else "内联处理")
                count += 1
                if handler == "|":
                    break
                at = hit.end() + 1
                if src[at : at + 1] != ".":
                    break
                at += 1
            require(count, f"未识别路由 {path}:{n}")
    decoder = json.JSONDecoder()
    data = {"apiVersion": 2, "routes": stubs}
    for part in ("partial", "websocket"):
        start = raw.index("[", raw.index('"' + part + '":'))
        data[part] = decoder.raw_decode(raw[start:])[0]
    for entry in data["partial"]:
        key = standard[shape(entry["method"] + " " + entry["path"])]
        require(found[key][3] == "注册", f"异常部分实现 {key}")
        found[key][3] = "显式部分"
    expected = set(standard.values()) - {"WS /api/v2/terminal"}
    missing = expected - found.keys()
    extra = found.keys() - expected
    require(
        missing == MISSING_HTTP and extra == {EXTRA},
        f"Rust 路由集合变化，请检查注册表和声明。未注册 {sorted(missing)}，扩展 {sorted(extra)}",
    )
    require(EXTRA in found, "缺少独立 Mac 扩展")
    return found, data


def audit(binary=None):
    registered, data = rust_routes()
    main = {u[5]: u for u in index("main") if u[0].startswith("backend/") and u[1] == "route"}
    require(set(stock().values()) <= main.keys(), "主线路由与声明不符")
    if binary:
        actual = json.loads(
            subprocess.check_output(
                [str(Path(binary).resolve(strict=True)), "--list-stubs"], cwd=ROOT, timeout=15
            )
        )
        require(data == actual, "编译后路由清单与源码不一致")
    counts = Counter(v[3] for k, v in registered.items() if k not in WS and k != EXTRA)
    counts["未注册"] = len(MISSING_HTTP)
    require(counts.total() == BASE["operations"], "Rust 路由分类数量不符")
    print(counts)
    print(
        len(main), "main route decorators including public entry points", len(data["websocket"]), "WS records"
    )
    return main, registered, data


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", help="Trusted local binary built from the pinned Rust revision.")
    audit(ap.parse_args().binary)
