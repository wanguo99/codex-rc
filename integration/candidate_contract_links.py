"""Map 010 protocol observations to exact owning F and expose the independent mainline definitions."""

from collections import Counter, defaultdict
import csv
import json

from batch import BE, FE, ROOT, git, require
from candidate_methods import BATCH, COMPARISON, PINS, TOOLS
from coverage_index import BOOK as INVENTORY, domains, index, jsonlines, latest
from feature_delta_sources import CANDIDATES
from historical_collectors import protocol_input
from observations import field
import protocol_review
from scripts.build.common import digest
from verify_matrix import checked, expect

HTTP_STATES = {"未通过", "部分验证", "无成功样本"}
FRAME_STATES = {"未通过", "部分验证", "仅模拟", "未测试", "阻塞"}
TABLES = frozenset(
    n + ".tsv"
    for n in (
        "http http-contracts http-samples websocket websocket-contracts channels channel-cases "
        "browser rank-confirm completion regeneration answer-uncertain delivery-switch transitions "
        "upload-callers upload-controls upload-destination upload-diagnostics upload-partial "
        "upload-switch upload-transport"
    ).split()
)
# These are literal hints in the authoritative condition, never inferred coverage.
HINTS = (
    "Linux",
    "x86_64",
    "Windows",
    "macOS",
    "Apple Silicon",
    "Android",
    "iOS",
    "浏览器",
    "桌面",
    "触摸",
    "手机",
)


def shapes(schema, models):
    if "$ref" in schema:
        name = schema["$ref"].removeprefix("#/components/schemas/")
        model = models[name]
        keys = model.get("properties", {})
        needed = set(model.get("required", []))
        require(needed <= keys.keys(), "Review different mandatory fields")
        return name + ("(" + ",".join(k + ("*" if k in needed else "") for k in keys) + ")" if keys else "")
    if "items" in schema:
        return "[" + shapes(schema["items"], models) + "]"
    for kind in ("oneOf", "anyOf"):
        if kind in schema:
            return kind + "(" + ",".join(shapes(s, models) for s in schema[kind]) + ")"
    require(schema == dict(type="string", format="binary"), "Unrecognized API shape")
    return "binary"


def bodies(record, models):
    return [media + " " + shapes(data["schema"], models) for media, data in record["content"].items()]


def contracts(inputs, http, frames):
    inputs.bind(TOOLS / "candidate_contract_links.py")
    api = json.loads(git(ROOT, "show", PINS["main"] + ":docs/api-v2.json"))
    docs = index(jsonlines(PINS["main"], INVENTORY + "/contracts/web.jsonl"), "web contracts")
    numbers = {k: i for i, k in enumerate(docs, 1)}
    methods = {
        method.upper() + " " + path: spec
        for path, verbs in api["paths"].items()
        for method, spec in verbs.items()
    }
    models = api["components"]["schemas"]
    output = []
    for r in http:
        op, key = r["操作"], r["传输"]
        contract = expect(docs[op], transport=[key])
        spec = methods.pop(key)
        params = [
            p["in"] + "." + p["name"] + ("*" if p["required"] else "") for p in spec.get("parameters", [])
        ]
        body = spec.get("requestBody")
        responses = spec["responses"]
        successes = [
            code + " " + ",".join(bodies(record, models))
            for code, record in responses.items()
            if code.startswith("2")
        ]
        errors = [code for code in responses if not code.startswith("2")]
        error_bodies = sorted({s for code in errors for s in bodies(responses[code], models)})
        credential = {0: "公开", 1: "会话", 2: "会话可选"}[len(spec["security"])]
        require(
            {"公开": [], "会话": [{"WebSession": []}], "会话可选": [{}, {"WebSession": []}]}[credential]
            == spec["security"],
            "Review authorization mode",
        )
        output.append(
            [
                op,
                key,
                r["主责F"],
                numbers[op],
                contract["kind"],
                credential,
                spec["x-authorization-scope"],
                params,
                ("必填" if body.get("required") else "可选") if body else "",
                bodies(body, models) if body else [],
                successes,
                errors,
                error_bodies,
                contract["behavior"],
                contract["python"],
                contract["browser"],
            ]
        )
    require(
        not methods and len(output) == 114 and len({row[0] for row in output}) == 114,
        "Incomplete HTTP definitions",
    )
    inputs.add(
        "http-contracts",
        "操作 传输 主责F 定义行 入口 会话要求 授权范围 参数 请求体要求 请求体 成功响应 声明错误码 错误响应 行为约束 主线服务定位 主线页面定位",
        output,
    )
    source = jsonlines(PINS["main"], INVENTORY + "/contracts/websocket.jsonl")
    sockets = []
    for n, (row, definition) in enumerate(zip(frames, source, strict=True), 1):
        expect(
            definition,
            通道=row["通道"],
            消息或控制=row["消息"],
            方向=row["方向"],
            行为与约束=row["行为与约束"],
        )
        require(definition["功能编号"].split(",") == field(row["归属F"]), "Different WS owners")
        sockets.append(
            [
                n,
                row["操作"],
                row["通道"],
                row["消息"],
                definition["类别"],
                row["方向"],
                row["归属F"],
                row["行为与约束"],
                definition["源码与契约位置"].split(";"),
            ]
        )
    require(len(sockets) == 66, "Incomplete WS definitions")
    inputs.add("websocket-contracts", "序号 操作 通道 消息 类别 方向 归属F 行为约束 主线定位", sockets)


def protocol_rows(inputs):
    location = COMPARISON / "protocols"
    summary = expect(
        checked(inputs.bind(location / "summary.json")),
        batch=BATCH,
        pins=PINS,
        groups={g: r["run"] for g, r in inputs.groups.items()},
        missing=[],
    )
    for key, expected in summary["inputs"].items():
        source = ROOT / key
        expected = protocol_input(key, expected)
        require(
            source.resolve().is_relative_to(ROOT) and digest(inputs.bind(source)) == expected,
            "Review upstream protocol changes: " + key,
        )
    require(summary["tables"].keys() == TABLES, "Missing 010 protocol evidence")
    for key, record in summary["tables"].items():
        source = inputs.bind(location / key)
        with source.open("rb") as stream:
            n = sum(1 for _ in stream) - 1
        require(n > 0, "Empty protocol evidence: " + key)
        expect(record, rows=n, sha256=digest(source))
    output = []
    for name, count in (("http", 114), ("websocket", 66)):
        path = location / (name + ".tsv")
        with path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        require(
            len(rows) == count
            and all(Counter(r[g] for r in rows) == summary["counts"][name][g] for g in "ABCD"),
            "Protocol status counts changed",
        )
        output.append(rows)
    return output


def owners(definitions, observed):
    """Mainline ownership only. Extra declared dependencies do not transfer a protocol outcome."""
    status = defaultdict(lambda: defaultdict(list))
    for idx, (registry, items) in enumerate(zip(definitions, observed, strict=True)):
        keys = ("操作", "通道", "消息", "归属F") if idx else ("操作", "传输", "主责F")
        for n, (r, row) in enumerate(zip(registry, items, strict=True), 1):
            expect(row, **{k: r[k] for k in keys})
            label = r["操作"]
            if idx:
                expect(row, 序号=str(n))
                label = f"WS{n:02d}." + label
            for g in "ABCD":
                value = row[g]
                require(
                    value in (FRAME_STATES if idx else HTTP_STATES),
                    "A protocol result must be explicit and partial",
                )
                for f in field(r[keys[-1]]):
                    status[f][g].append(label + "=" + value)
    return status


def links(inputs, entries):
    inputs.bind(TOOLS / "candidate_contract_links.py")
    inputs.bind(TOOLS / "protocol_review.py")
    definitions = protocol_review.definitions(inputs)
    status = owners(definitions, protocol_rows(inputs))
    features = index(domains(PINS["main"], "features", "F"), "features")
    raw = index(jsonlines(PINS[FE], CANDIDATES), "FE13")
    fe = {k: (i, r) for i, (k, r) in enumerate(raw.items(), 1) if k.startswith("F")}
    backend = index(jsonlines(PINS[BE], "docs/progress/backend.jsonl"), "BE")
    be = {k: (i, latest(r)) for i, (k, r) in enumerate(backend.items(), 1)}
    ops = index(jsonlines(PINS["main"], INVENTORY + "/mappings/operations.jsonl"), "operations")
    no_web = index(jsonlines(PINS["main"], INVENTORY + "/mappings/independent.jsonl"), "standalone")
    main = defaultdict(set)
    for key, row in ops.items():
        for f in row["owners"]:
            main[f].add(key)
    require(
        fe.keys() == be.keys() == features.keys() == {r["F"] for r in entries}
        and len(entries) == 1442
        and status.keys() <= features.keys()
        and len(main) == 704
        and len(no_web) == 500,
        "Incomplete F registry",
    )
    rows = []
    renamed = []
    for row in entries:
        f = row["F"]
        primary = main.get(f, set())
        expect(features[f], name=row["名称"])
        source = features[f]
        fe_line, candidate = fe[f]
        be_line, current = be[f]
        expect(candidate, definition=f"features/{f[:3]}.jsonl:{int(f[4:])}")
        require(
            set(field(row["主责操作"])) == primary
            and set(field(row["生效W"])) == set(candidate["activeW"])
            and (f in no_web) == (not candidate["activeW"]),
            "Changed ownership",
        )
        if source["name"] != candidate["name"]:
            renamed.append(f)
        for group in "ABCD":
            observed = {v.split("=")[0].split(".")[-1] for v in status[f][group]}
            require(observed == {k for k in primary if not k.startswith("P")}, "Unaccounted owner")
        responsibility = (
            candidate["independent"]["owners"]
            if f in no_web
            else ["前端", "后端"]
            if source["backend"]
            else ["前端"]
        )
        rows.append(
            [
                f,
                row["名称"],
                source.get("revision", ""),
                candidate["definition"],
                source["when"],
                [hint for hint in HINTS if hint in source["when"]],
                row["验收入口"],
                responsibility,
                source["frontend"],
                source["backend"],
                fe_line,
                candidate.get("rustReviewed", []),
                candidate.get("rustCandidates", []),
                be_line,
                current["locations"],
                row["主责操作"],
                *(status[f][g] for g in "ABCD"),
            ]
        )
    require(renamed == ["F24-094"], "Review FE13 name differences")
    inputs.add(
        "protocol-links",
        "F 名称 定义修订 主线定位 前置条件 条件中出现的平台词 验收入口 核对方 主线Web 主线服务或工具 FE13行 FE13复核位置 FE13候选 BE行 BE记录位置 主责操作 A B C D",
        rows,
    )
