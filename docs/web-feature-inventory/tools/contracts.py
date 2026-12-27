"""Resolve browser sources, OpenAPI operations and the two event streams on the pinned tree."""

import ast
import json
import re
from functools import lru_cache
from pathlib import Path

from snapshot import BOOK as BOOK

NAMES = (
    "应用启动 登录认证 账户与找回 用户管理 设备登记 连接管理 工作台导航 会话发现 "
    "会话整理 会话生命周期 工作目录 消息阅读 消息渲染 执行记录 消息输入 附件与上传 "
    "消息执行 人工交互 计划与目标 模型与用量 操作核对 实时同步 独立终端 系统与扩展"
).split()
DOMAINS = {f"W{i:02d}": name for i, name in enumerate(NAMES, 1)}
LOCAL = "仅浏览器"
TOOLS = Path(__file__).resolve().parent


def require(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_text())


def lines(path):
    return [line for line in path.read_text().splitlines() if line and not line.startswith("#")]


@lru_cache(maxsize=None)
def source(path):
    return path.read_text().splitlines()


@lru_cache(maxsize=None)
def validate_ref(root, ref):
    path, sep, pos = ref.partition(":")
    require(
        sep
        and re.fullmatch(r"[\w./-]+", path)
        and re.fullmatch(r"[1-9]\d*(?:-[1-9]\d*)?", pos)
        and not set(path.split("/")) & {"", ".", ".."},
        ref,
    )
    raw = root / path
    require(raw.is_file() and raw.resolve() == raw, f"No such source {ref}")
    lo, _, hi = pos.partition("-")
    require(0 < int(lo) <= int(hi or lo) <= len(source(raw)), f"Outside source at {ref}")
    return path, int(lo), int(hi or lo)


def short_names(catalog):
    out = {}
    for path in catalog:
        if not path.startswith(("src/", "public/")) and path != "index.html":
            continue
        item = Path(path)
        if item.stem in out:
            raise ValueError("Ambiguous file name " + path)
        out[item.stem] = out[item.name] = "frontend/" + path
    return out


def expand(ref, files):
    name, pos = ref.split(":")
    return files[name] + ":" + pos


def handlers(original, events):
    result = {}
    for path in sorted((original / "backend/codex_rc/server").rglob("*.py")):
        for func in ast.walk(ast.parse(path.read_text())):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in func.decorator_list:
                if not isinstance(decorator, ast.Call):
                    continue
                target = ast.unparse(decorator.func)
                if not re.fullmatch(r"app\.(get|post|put|patch|delete|websocket)", target):
                    continue
                arg = decorator.args[0]
                route = events["x-path"] if ast.unparse(arg) == "EVENT_PATH" else ast.literal_eval(arg)
                method = target[4:].upper()
                key = f"{method} {route}"
                require(key not in result, f"Duplicate handler {key}")
                first = min(d.lineno for d in func.decorator_list)
                result[key] = (f"{path.relative_to(original)}:{first}-{func.end_lineno}", func.name)
    return result


def http_operations(contract):
    """Preserve previously published IDs even when OpenAPI inserts a new path."""
    actual = {
        method.upper() + " " + path: op["operationId"]
        for path, methods in contract["paths"].items()
        for method, op in methods.items()
    }
    pairs = [s.split(" ", 1) for s in lines(TOOLS / "http.txt")]
    require(
        len(pairs) == len(actual) == 114 and {op for _, op in pairs} == actual.keys(),
        "HTTP identifiers do not cover the current spec",
    )
    result = {}
    for n, (code, op) in enumerate(pairs, 1):
        require(code == f"H{n:03}", ("HTTP ID", code))
        result[code] = op, actual[op]
    return result


def mappings(original, catalog):
    files = short_names(catalog)
    contract = read(original / "docs/api-v2.json")
    events = read(original / "docs/events-v2.json")
    routes = handlers(original, events)
    operations = http_operations(contract)
    terminal = events["x-ssh-terminal"]
    identifiers = {key: [op] for key, (op, _) in operations.items()}
    for prefix, count, path in (("E", 10, events["x-path"]), ("T", 14, terminal["path"])):
        for i in range(count):
            identifiers[f"{prefix}{i:02d}"] = ["WEBSOCKET " + path]
    identifiers["P01"] = ["GET " + p for p in ("/", "/login", "/central/", "/central/login")]
    identifiers["P02"] = [
        "GET " + p for p in ("/manifest.webmanifest", "/icons/{name}", "/sw.js", "/central/sw.js")
    ]
    expected = {op for group in identifiers.values() for op in group}
    require(expected == routes.keys(), f"Python routes not aligned {expected ^ routes.keys()}")
    links = {}
    for raw in lines(TOOLS / "transport.txt"):
        code, front, back, detail = raw.split(" ", 3)
        if code.isdigit():
            code = "H" + code
        require(code not in links, f"Repeated mapping {code}")
        refs = [] if front == "-" else [expand(ref, files) for ref in front.lstrip("?!").split(",")]
        impl = []
        for spec in back.split(","):
            name, pos = spec.split(":")
            impl_path = (
                "scripts/" + name.removeprefix("tools/")
                if name.startswith("tools/")
                else "backend/codex_rc/" + name.replace("S/", "server/")
            )
            impl.append(impl_path + ".py:" + pos)
        for ref in refs + impl:
            validate_ref(original, ref)
        links[code] = dict(
            transport=identifiers[code],
            kind="保留适配器"
            if front.startswith("!")
            else "教程文本"
            if front.startswith("?")
            else ("已接入" if refs else "无页面调用"),
            browser=refs,
            handlers=list(dict.fromkeys(routes[op] for op in identifiers[code])),
            python=impl,
            behavior=detail,
        )
    require(links.keys() == identifiers.keys(), f"Missing mappings {identifiers.keys() ^ links.keys()}")
    for prefix, up, down in [
        (
            "E",
            events["x-client-message"]["discriminator"]["mapping"],
            [
                events["$defs"][ref["$ref"].split("/")[-1]]["properties"]["type"]["const"]
                for ref in events["anyOf"]
            ],
        ),
        ("T", [*terminal["control"], "binary"], [*terminal["server"], "binary"]),
    ]:
        expected = {"↑" + name for name in up} | {"↓" + name for name in down}
        actual = [
            info["behavior"].split()[0]
            for key, info in links.items()
            if key.startswith(prefix) and info["behavior"].startswith(("↑", "↓"))
        ]
        require(sorted(expected) == sorted(actual), f"{prefix} frames {actual} vs contract {expected}")
    return links
