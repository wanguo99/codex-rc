"""Build source units from pinned trees. Raw parser output stays under .local."""

import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess

from common import BASE, HERE, WORK, read, require, snapshot, write_json

JS = {".js", ".mjs", ".cjs", ".ts", ".vue", ".css", ".html"}
HTTP = {"get", "put", "post", "delete", "patch", "options", "head", "trace"}
OPS = re.compile(r"^[a-zA-Z][\w.-]*/[\w.-]+(?:/[\w.-]+){0,4}$")
SQL = re.compile(
    r"(?i)\b((?:CREATE|ALTER|DROP)\s+(?:(?:UNIQUE|TEMP)\s+)?(?:TABLE|INDEX|TRIGGER|VIEW))\s+(?:IF\s+(?:NOT\s+)?EXISTS\s+)?([a-z0-9_]+)"
)
REPOSITORY = "backend/codex_rc/server/repository.py"
CLI = "backend/codex_rc/cli.py"
COMMAND_FILES = {"Makefile", "scripts/codex-rc", "packaging/builder/Dockerfile", "frontend/package.json"}
ROOT_CLASSES = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
EVENT_PATH = "/api/v2/events"


def string(expr):
    return expr.value if isinstance(expr, ast.Constant) and isinstance(expr.value, str) else ""


def simple(expr):
    if expr is None:
        return ""
    return re.sub(r"\s+", " ", ast.unparse(expr))[:150]


def python(path, text):
    units = []
    tests = path.startswith("tests/") or path.startswith("scripts/")

    def walk(n, owner=""):
        def add(kind, name, detail=""):
            units.append([path, kind, n.lineno, n.end_lineno, owner, str(name)[:170], str(detail)[:170]])

        child = owner
        if isinstance(n, ROOT_CLASSES):
            child = (owner + "." if owner else "") + n.name
            add(
                "type"
                if isinstance(n, ast.ClassDef)
                else "test"
                if tests and n.name.startswith("test_")
                else "fn",
                child,
            )
            for d in n.decorator_list:
                if not isinstance(d, ast.Call) or not isinstance(d.func, ast.Attribute) or not d.args:
                    continue
                verb = d.func.attr
                if verb not in HTTP | {"websocket"}:
                    continue
                url = string(d.args[0]) or (EVENT_PATH if simple(d.args[0]) == "EVENT_PATH" else "")
                if simple(d.func.value) not in {"app", "router"}:
                    continue
                require(url and url.startswith("/"), f"Resolve {path}:{d.lineno}")
                method = "WS" if verb == "websocket" else verb.upper()
                units.append([path, "route", d.lineno, d.end_lineno, child, method + " " + url, ""])
        elif isinstance(
            n, (ast.If, ast.IfExp, ast.Match, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.BoolOp)
        ):
            add(
                "branch",
                type(n).__name__,
                "" if tests else simple(getattr(n, "test", getattr(n, "subject", getattr(n, "type", None)))),
            )
        elif isinstance(n, ast.Lambda):
            add("lambda", "lambda")
        elif isinstance(n, ast.Assert):
            add("assert", "assert")
        elif isinstance(n, ast.AnnAssign):
            add("field", simple(n.target))
        elif isinstance(n, ast.Assign):
            name = simple(n.targets[0])
            if not owner:
                add("binding", name)
            if path == REPOSITORY and name == "MIGRATIONS":
                for key, value in zip(n.value.keys, n.value.values, strict=True):
                    units.append(
                        [path, "migration", key.lineno, value.end_lineno, "MIGRATIONS", simple(key), ""]
                    )
            if path == CLI and name == "provisioning":
                for v in n.value.elts:
                    units.append([path, "option", v.lineno, v.end_lineno, owner, string(v), "provision"])
        elif isinstance(n, ast.Compare) and path == CLI and simple(n.left) == "argv[0]":
            for v in n.comparators:
                for s in v.elts if isinstance(v, ast.Set) else [v]:
                    if string(s):
                        units.append([path, "dispatch", s.lineno, s.end_lineno, owner, string(s), ""])
        elif (
            isinstance(n, ast.Compare) and path == "backend/codex_rc/domain.py" and simple(n.left) == "method"
        ):
            for v in n.comparators:
                if string(v) == "error":
                    units.append([path, "rpc", v.lineno, v.end_lineno, owner, "error", ""])
        elif isinstance(n, ast.Call):
            name = simple(n.func)
            word = name.rsplit(".", 1)[-1]
            first = string(n.args[0]) if n.args else ""
            if word.startswith("assert") or word in {"raises", "fail"}:
                add("assert", word)
            elif word in {
                "create_task",
                "ensure_future",
                "call_later",
                "start_soon",
                "add_done_callback",
                "create_subprocess_exec",
                "start_server",
                "add_middleware",
                "mount",
                "add_route",
                "add_exception_handler",
            }:
                add("hook", name, simple(n.args[0]) if n.args and not tests else "")
            elif word in {
                "to_thread",
                "run_in_executor",
                "Thread",
                "add_task",
                "call_soon",
                "call_soon_threadsafe",
                "ThreadPoolExecutor",
                "TaskGroup",
            }:
                add("worker", name, simple(n.args[0]) if n.args and not tests else "")
            elif word in {"add_argument", "add_parser", "add_subparsers"}:
                add("cli", " ".join(string(x) for x in n.args), owner)
                for arg in n.keywords:
                    if arg.arg == "choices" and isinstance(arg.value, (ast.List, ast.Tuple, ast.Set)):
                        for opt in arg.value.elts:
                            if string(opt):
                                units.append(
                                    [path, "option", opt.lineno, opt.end_lineno, owner, string(opt), first]
                                )
            elif word in {"getenv", "env", "_env"} or (first.startswith("CODEX_RC_") and word == "get"):
                add("config", first or name)
            else:
                add("call", name)
        elif (
            isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and (not tests or path == "scripts/verify-protocol.py")
        ):
            v = n.value
            if v.startswith("CODEX_RC_") and v.isidentifier():
                add("config-key", v)
            if OPS.fullmatch(v) and v.split("/")[0] in {
                "account",
                "thread",
                "turn",
                "item",
                "serverRequest",
                "model",
                "models",
                "fs",
                "config",
                "app",
                "mcpServer",
                "tool",
                "command",
                "fileChange",
                "permissions",
                "process",
                "skills",
                "session",
                "collaborationMode",
                "experimentalFeature",
                "appServer",
                "accountLogin",
                "error",
                "permissionProfile",
                "rateLimits",
                "plan",
                "accountSession",
                "agentMessage",
            }:
                add("rpc", v)
            if v in {"initialize", "initialized"}:
                add("rpc", v)
            for m in SQL.finditer(v):
                add("sql", m[2], m[1].lower())
            if (
                v.startswith(
                    ("workbench.", "transcript.", "targets.", "service.", "mutes.", "notifications.")
                )
                and len(v) < 64
            ):
                add("event-name", v)
        for c in ast.iter_child_nodes(n):
            walk(c, child)

    walk(ast.parse(text, filename=path))
    return units


def line_units(path, text):
    ext = Path(path).suffix
    units = []
    owner = ""
    parent = ""
    lines = text.splitlines()
    for i, s in enumerate(lines, 1):

        def add(kind, name, detail=""):
            units.append([path, kind, i, i, owner, name[:170], detail[:170]])

        if ext == ".rs":
            if m := re.match(
                r"\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(fn|struct|enum|trait|impl|mod|type)\s+(\w+)", s
            ):
                if not s.startswith(" "):
                    parent = m[2] if m[1] == "impl" else ""
                owner = (parent + "." if parent and m[1] == "fn" else "") + m[2]
                test = m[1] == "fn" and any(
                    re.fullmatch(r"\s*#\[(?:tokio::)?test(?:\(.*\))?\]", l)
                    for l in lines[max(0, i - 4) : i - 1]
                )
                add("test" if test else "fn" if m[1] == "fn" else "type", owner)
                # rustfmt puts the closing brace of a nonempty function at the same indent.
                if m[1] == "fn" and not s.rstrip().endswith((";", "}")):
                    close = s[: len(s) - len(s.lstrip())] + "}"
                    units[-1][3] = next((j for j in range(i + 1, len(lines) + 1) if lines[j - 1] == close), i)
            if re.search(r"\b(?:assert(?:_eq|_ne)?|matches)!\(", s):
                add("assert" if "assert" in s else "branch", "macro")
            if re.search(r"\b(if|match|else|while|for)\b", s) and not s.strip().startswith(("//", "//!")):
                add("branch", "control")
            for term in re.finditer(
                r'"((?:account|thread|turn|item|fs|serverRequest|config|model|accountSession|agentMessage|collaborationMode|permissionProfile|mcpServer)/[\w./-]+|initialize|initialized)"',
                s,
            ):
                add("rpc", term[1])
            if m := re.search(r'\(Method::(\w+),\s*"([^"]+)"', s):
                add("stub", m[1] + " /api/v2" + m[2])
            if m := re.search(
                r'"(/(?:admin/|targets|auth/|enroll|events|account|health/|prompts|appearance|deployment|ssh-host|approved-bindings)[^"]*)"',
                s,
            ):
                add("path", m[1])
        elif ext == ".md" and (m := re.match(r"^(#{1,5}) (.+)", s)):
            add("heading", m[2], m[1])
        elif ext in {".toml", ".service"} and (m := re.match(r"^\s*#?\s*([a-zA-Z0-9_.-]+)\s*=", s)):
            add(
                "config" if path.startswith("examples/") else "manifest",
                m[1],
                "示例注释" if s.lstrip().startswith("#") else "声明",
            )
        elif path == "frontend/package.json":
            if m := re.match(r'    "([\w:-]+)"\s*:', s):
                if m[1] in json.loads(text)["scripts"]:
                    add("npm", m[1])
        elif path.startswith(".github/workflows/"):
            if m := re.match(r"^\s*(?:- )?(uses|name|run|if|workflow_dispatch|push|pull_request):", s):
                add("workflow", m[1])
        elif ext in {".sh", ".ps1", ".iss"} or path in COMMAND_FILES:
            if path.startswith("scripts/") and i == 1:
                add("entry", Path(path).name)
            for var in re.findall(r"\$\{([A-Z][A-Z0-9_]+)(?:[:}])", s):
                add("environment", var)
            if path == "Makefile" and (m := re.match(r"^([a-z ]+):", s)):
                for target in m[1].split():
                    add("make", target)
            if m := re.match(
                r"^\s*(?:function\s+)?((?!(?:try|catch|else|finally|do)\b)[A-Za-z_][-\w]*)\s*(?:\(\)\s*\{|:(?![=])|\{)",
                s,
            ):
                owner = m[1]
                add("fn", owner)
            elif re.match(r"^\s*(if\b|elif\b|case\b|while\b|for\b|try\b|catch\b|finally\b)", s):
                add("branch", s.strip().split()[0])
        elif ext == ".sql":
            for m in SQL.finditer(s):
                add("sql", m[2], m[1].lower())
    return units


def tree_index(root, tree):
    result = []
    js_files = []
    for path in tree:
        ext = Path(path).suffix
        if (
            path.startswith("scripts/")
            and ext in JS | {".py"}
            and (ext == ".cjs" or re.search(r"(?m)^if __name__ == ['\"]__main__['\"]|^#!", read(root / path)))
        ):
            result.append([path, "entry", 1, 1, "", Path(path).name, ""])
        if ext in JS:
            js_files.append(path)
        elif ext == ".py":
            result.extend(python(path, read(root / path)))
        elif (
            ext in {".md", ".toml", ".service", ".yml", ".sh", ".ps1", ".iss", ".rs", ".sql"}
            or path in COMMAND_FILES
        ):
            result.extend(line_units(path, read(root / path)))
    if js_files:
        out = subprocess.check_output(
            ["node", str(HERE / "web-scan.mjs"), str(root)], input=json.dumps(js_files).encode()
        )
        for line in out.splitlines():
            result.extend(json.loads(line))
    return sorted(result, key=lambda r: (r[0], r[2], -r[3], r[1], r[5]))


def http_contract(root):
    spec = json.loads(read(root / "docs/api-v2.json"))
    paths = spec["paths"]
    keys = {f"{m.upper()} {p}" for p, ops in paths.items() for m in ops if m in HTTP}
    return keys, paths


CACHE = WORK / "index-check.json"


def checksum():
    files = [
        HERE / "common.py",
        HERE / "scan.py",
        HERE / "web-scan.mjs",
        WORK / "unassigned.json",
        WORK / "main.jsonl",
        WORK / "rust.jsonl",
    ]
    return {"baseline": BASE, "sha256": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}


def ensure_scan(force=False):
    if not force and CACHE.is_file():
        try:
            usable = checksum() == json.loads(read(CACHE))
        except (OSError, json.JSONDecodeError):
            usable = False
        if usable:
            snapshot("main")
            snapshot("rust")
            return
    scan()


def scan():
    main, db = snapshot("main")
    rust, other = snapshot("rust")
    require(len(db) == BASE["files"], "Main changed. Audit all file deltas before repinning.")
    for p in set(db) | set(other):
        if p.startswith(("backend/", "tests/", "frontend/")) or p in {
            "docs/api-v2.json",
            "docs/events-v2.json",
        }:
            require(p in db and db[p] == other.get(p), f"Shared tree drift: {p}")
    keys, paths = http_contract(main)
    require((len(keys), len(paths)) == (BASE["operations"], BASE["paths"]), "OpenAPI baseline drift")
    units = tree_index(main, db)
    # Prior reports and their tools are tracked separately from the Rust product.
    extra = {
        p
        for p in other.keys() - db.keys()
        if not p.startswith(("scripts/feature-inventory/", "docs/feature-inventory/"))
    }
    require(not db.keys() - other.keys(), "有主线文件从 Rust 树消失，必须显式审核")
    rs = tree_index(rust, extra)
    actual = Counter(
        r[5] for r in units if r[1] == "route" and " /api/v2/" in r[5] and not r[5].startswith("WS ")
    )
    require(actual == Counter(keys), f"Routes vs OpenAPI: {actual - Counter(keys)}, {Counter(keys) - actual}")
    for side, items in (("main", units), ("rust", rs)):
        with (WORK / f"{side}.jsonl").open("w", encoding="utf-8") as f:
            for u in items:
                f.write(json.dumps(u, ensure_ascii=False) + "\n")
        print(side, len(items), dict(Counter(x[1] for x in items)))
    write_json(
        WORK / "unassigned.json",
        {"main": list(db), "rust": sorted(extra), "initialUnits": len(units) + len(rs), "http": sorted(keys)},
    )
    write_json(CACHE, checksum())
    print(len(db), "files", len(keys), "HTTP operations", len(paths), "paths verified")


if __name__ == "__main__":
    scan()
