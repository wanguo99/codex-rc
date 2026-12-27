"""Reconcile individual transport expressions and the shared Python command path."""

import ast
from collections import defaultdict
from functools import lru_cache

from contracts import TOOLS, lines, require, short_names, validate_ref, source

ACTIONS = {
    "H053": ["archive", "unarchive", "delete"],
    "H072": ["plan_tool"],
    "H081": ["create"],
    "H082": ["delete"],
    "H083": ["archive"],
    "H089": ["goal"],
    "H092": ["interaction"],
    "H093": ["interrupt"],
    "H096": ["message"],
    "H100": ["plan_release"],
    "H104": ["rename"],
    "H105": ["resume"],
    "H107": ["settings", "permissions"],
    "H110": ["unarchive"],
}
SHARED = {
    "原生身份与代次": [
        "server/operation_execution:111-166",
        "usage:385-437",
        "usage:444-461",
        "server/operation_execution:339-368",
    ],
    "操作记录与并发": [
        "server/operation_journal:222-267",
        "server/operation_journal:268-333",
    ],
    "派发与结果归类": [
        "server/operation_execution:389-418",
        "server/operation_execution:440-511",
        "rpc:105-115",
        "rpc:209-223",
    ],
}
SUMMARY = {
    "原生身份与代次": "核对工作区、用户、目标与代次。Python 直接用 account/read，必要时用 accountSession/list 复核活动身份，不经过浏览器的 H050。明确无账号或 API Key 时限定本代记录，身份不可核实时禁止新写入。",
    "操作记录与并发": "按作用域、原操作号和请求指纹处理重复，检查未决冲突。每个目标同时至多四条 submitting。central_operations 留存发起设备、原代次与执行器，结束时按执行器回填。H096 的 followCurrent 等待上限另按会话计算。",
    "派发与结果归类": "进入执行器和真正发送分开核对。带 before_send 的原生写先做异步检查，再在发送锁里同步确认。失败要区分明确拒绝、从未派发与已发后结果不明。交互可能还要等待原生确认，异步题本地关闭不派发通用按键。",
}


def common_refs():
    return {
        name: ["backend/codex_rc/" + spec.replace(":", ".py:") for spec in files]
        for name, files in SHARED.items()
    }


def commands(original, links):
    path = "backend/codex_rc/server/controls.py"
    module = ast.parse((original / path).read_text())
    [annotation] = [
        child.annotation
        for node in ast.walk(module)
        if isinstance(node, ast.ClassDef) and node.name == "BatchBody"
        for child in node.body
        if isinstance(child, ast.AnnAssign) and ast.unparse(child.target) == "action"
    ]
    require(
        isinstance(annotation, ast.Subscript) and ast.unparse(annotation.value) == "Literal",
        "BatchBody.action",
    )
    batch_actions = list(ast.literal_eval(annotation.slice))
    dispatch = {}
    for func in ast.walk(module):
        if not isinstance(func, ast.AsyncFunctionDef) or not func.decorator_list:
            continue
        calls = [
            n
            for n in ast.walk(func)
            if isinstance(n, ast.Call) and ast.unparse(n.func) in {"execute", "run_batch"}
        ]
        if not calls:
            continue
        require(len(calls) == 1, func.name)
        call = calls[0]
        src = ast.unparse(call.func)
        if src == "run_batch":
            require(
                func.name == "batch"
                and any(
                    isinstance(n, ast.Attribute) and ast.unparse(n) == "body.action" for n in ast.walk(func)
                ),
                func.name,
            )
            actions = batch_actions
        elif isinstance(call.args[3], ast.Constant):
            actions = [call.args[3].value]
        else:
            require(ast.unparse(call.args[3]) == "action", func.name)
            actions = [
                ast.literal_eval(n.value)
                for n in ast.walk(func)
                if isinstance(n, ast.Assign) and any(ast.unparse(v) == "action" for v in n.targets)
            ]
        dispatch[func.name] = sorted(actions)
    checked = {}
    for code, item in links.items():
        follows = [
            dispatch[name]
            for ref, name in item["handlers"]
            if ref.startswith(path + ":") and name in dispatch
        ]
        if not follows:
            continue
        require(code in ACTIONS and follows == [sorted(ACTIONS[code])], (code, follows))
        checked[code] = follows[0]
        item["commands"] = ACTIONS[code]
        item["sharedPython"] = [
            "backend/codex_rc/server/controls.py:" + ("835-882" if code == "H053" else "490-497")
        ]
        item["sharedPython"].extend(r for refs in common_refs().values() for r in refs)
        for ref in item["sharedPython"]:
            validate_ref(original, ref)
    require(checked.keys() == ACTIONS.keys(), ("Command handlers changed", checked.keys() ^ ACTIONS.keys()))


def resolve_requests(original, catalog, links):
    """Require exact dispatch lists even when several branches use a single call."""
    names = short_names(catalog)
    wanted = {}
    for row in lines(TOOLS / "requests.txt"):
        site, keys, *explanation = row.split(" ")
        stem, n = site.split(":")
        key = names[stem], int(n)
        require(key not in wanted and (bool(explanation) == (keys == "-")), row)
        wanted[key] = ([] if keys == "-" else keys.split(","), " ".join(explanation))
    positions = defaultdict(list)
    for code, item in links.items():
        if code.startswith(("T", "E")) and code[1:] != "00":
            continue
        for ref in item["browser"]:
            path, a, b = validate_ref(original, ref)
            positions[path].append((a, b, code))
    used = set()
    records = defaultdict(list)
    for name, item in catalog.items():
        path = "frontend/" + name
        for a, b, kind, _ in item["nodes"]:
            if kind not in {"network", "WebSocket"}:
                continue
            require((path, a) in wanted, ("Unreviewed network expression", path, a))
            labels, note = wanted.pop((path, a))
            found = sorted({code for lo, hi, code in positions[path] if lo <= b and hi >= a})
            require(found == labels, ("Browser anchors disagree", path, a, labels, found))
            records[path].append([a, b, labels, note])
            for code in labels:
                used.add(code)
                ref = path + f":{a}-{b}"
                require(any(s.strip() for s in source(original / path)[a - 1 : b]), ref)
    targets = {
        k
        for k, v in links.items()
        if v["kind"] in {"已接入", "保留适配器"} and (k[0] in "HP" or k in {"E00", "T00"})
    }
    require(not wanted and targets == used, ("Request mismatch", wanted, targets ^ used))
    return records


@lru_cache(maxsize=None)
def definitions(path):
    """Collect fully qualified classes and functions, including nested route functions."""
    found = []

    def visit(node, parents):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            parents = (*parents, node.name)
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            found.append((start, node.end_lineno, ".".join(parents)))
        for sub in ast.iter_child_nodes(node):
            visit(sub, parents)

    visit(ast.parse(path.read_text()), ())
    return found


def symbols(original, ref):
    """Name the innermost definitions intersecting this implementation slice."""
    path, lo, hi = validate_ref(original, ref)
    matches = [(a, b, name) for a, b, name in definitions(original / path) if b >= lo and a <= hi]
    # A class is implied by its methods. Drop outer functions if the entire
    # requested interval is inside a more specific definition.
    return [
        name
        for a, b, name in matches
        if not any(
            n.startswith(name + ".") and start <= max(lo, a) and end >= min(hi, b)
            for start, end, n in matches
        )
    ]


def detailed_links(original, catalog, links):
    table = {k: v.copy() for k, v in links.items()}
    for path, calls in resolve_requests(original, catalog, table).items():
        for a, b, labels, _ in calls:
            for code in labels:
                table[code].setdefault("calls", []).append(f"{path}:{a}-{b}")
    commands(original, table)
    for item in table.values():
        item["symbols"] = {
            ref: symbols(original, ref) for ref in item["python"] + item.get("sharedPython", [])
        }
    return table
