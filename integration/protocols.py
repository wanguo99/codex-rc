"""Bind 114 route and 66 channel rows to same-batch, side-specific service observations."""

import argparse
from collections import Counter
import csv
from itertools import product
import json
from pathlib import Path

from batch import BE, FE, INT, read_pins
import catalog_version
from channel_results import CASES
from paired import CLIENTS, EVENTS
from scripts.build.common import digest, require
from verify_matrix import checked, expect

WS_SHA = "414af1cafaf1a8e3d3b311a68295c92c1b2c00fd44f2eeb09b0a9bde9fa61267"
HTTP_SHA = "0dfc9642066725736e4dbebe3dde23fcf166b2d5c45a6bbda92c4db807cd4357"
CYCLES = {
    "creation-paths": ("H060", "W11-044", "FE11.creation.cursorMismatch", "timeout", 238),
    "activity-history": ("H109", "FE11.history.cycle", "FE11.history.cycle", "assertion", 35),
    "activity-earlier": ("H109", "FE11.earlier.cycle", "FE11.earlier.cycle", "assertion", 35),
}
UI_ADDED = {"activity-history": "INT.history.cycleAdded.90", "activity-earlier": "INT.earlier.cycleAdded.89"}
DIFFERENCES = {
    "H054": (
        "p0_routes",
        ("checked", "200"),
        ("rejected", "404"),
        "损坏批次，Python 仍展示，Rust 拒绝且不含成员",
    ),
    "H061": (
        "directory_admission",
        ("rejected", "409"),
        ("rejected", "422"),
        "不合规子目录名，两侧拒绝且没有新目录",
    ),
    "H101": (
        "project_boundary",
        ("error", "503"),
        ("rejected", "403"),
        "首段写入后设备注销，两侧均停止且目录无残留",
    ),
}

# One-based row after the header. The table digest binds each position to its complete definition.
# These are observed subsets, never full-contract verdicts.
NOTES = """
workspace_frames.valid+events.E00|新通道路径、目标首帧和正常订阅
workspace_frames.capacity|设备、用户和全局准入，记录升级前的 HTTP 拒绝
workspace_frames.restore|首个客户端业务帧前恢复已验证目标
workspace_frames.lifetime+live_scope.scope|会话失效、访问范围变化和清理
workspace_frames.valid+workspace_frames.invalid|合成客户端帧的接受、拒绝及关闭
workspace_frames.valid+events.E04|当前目标版本、连接代次、目录与偏好修订
-|未单独重放缺少附加版本号时的旧页面行为
workspace_frames.valid+events.E02|联网时单次心跳复用原连接
workspace_frames.valid+events.E02|服务响应匹配心跳序号
workspace_presence.visibility+events.E03|可见性切换和重连时的首次上报
workspace_presence.mutes|静音修订与观察端
workspace_events.lifecycle|隔离预备切换的通知与普通重启，未执行实际更新
workspace_events.feed+events.E01|初始选择和带代次的作用域
live_negotiation.cleared+live_scope.scope|取消选择和替换后订阅
live_negotiation.simultaneous+live_negotiation.renewed|两端不同的恢复协商和续订
workspace_frames.valid+events.E05|同一订阅的序号及作用域
live_predecessors.windows+live_projection.bounds|截断窗口、投影边界
live_delta.append+live_delta.rewrite+live_delta.snapshots|增量、覆盖和快照
live_projection.activity+live_projection.redaction|执行记录投影和隐藏字段
live_projection.collaboration|协作投影
live_predecessors.progress+events.E05|首次重置、后继及基础序号
live_predecessors.missing+live_predecessors.pressure+events.E05|缺少前驱、压力和初始重置
-|未在实际服务配对中单独证明页面收到损坏帧的处理
live_delta.burst|连续变化结果，未单测全部服务投递超时
workspace_frames.lifetime|失效后收到 1008
workspace_events.lifecycle+live_shutdown.shutdown|普通重启和预备切换的 1012
workspace_frames.limits|设备预算用尽后收到 1013
live_reconnect.reconnect+live_predecessors.reattach+events.E00|浏览器中断、再接入及新通道
live_scope.abrupt+workspace_frames.churn|断开清理与连接回收
terminal.enabled+terminal.disabled|开关和正常建连
terminal.enabled+terminal.disabled|握手拒绝为 HTTP 403，未将其记为浏览器收到 1008
terminal.enabled+terminal_input.managed|首帧、同一实例并发打开，未测满全局容量
terminal.enabled+terminal_input.retire|同一目标下独立连接与凭据变更
terminal.enabled+terminal_input.managed|临时和受管理终端的初次打开
terminal_slots.multi+terminal_slots.replacement|多槽位及原实例替换
terminal_transport.transport|临时终端与持久能力不可用时的明确结果
terminal.enabled+terminal_input.input_frames|实际就绪、尺寸和工作目录
terminal_input.input_frames|目录无法使用时的就绪信息与目录说明
terminal_poll.one_shot+terminal_browser.inspect|单次检查、面板只读检查
terminal_poll.one_shot+terminal_browser.replacement|清单刷新和旧实例替换后的再查
terminal_observations.overlapping+terminal_slots.replacement|实例变化、观测时刻与失败保留
terminal_poll.observe|活跃、空闲和不确定状态
terminal_input.input_frames+terminal_browser.paste|合成字节和粘贴确认，未用真实剪贴板
terminal_input.input_frames+terminal_transport.transport|回显与临时终端数据
terminal_input.input_frames|核对原 PTY 的调整后尺寸
-|未执行 29 分钟空闲告警，状态中的 idle 不能代替此消息
terminal.enabled+terminal_browser.replacement|显式关闭和旧桥接断开
terminal_slots.multi+terminal_browser.panes|仅结束选定实例
terminal_slots.multi+terminal_slots.eof|主动结束和输出结束后的确认
terminal_input.input_frames+terminal_input.retire|服务拒绝帧及凭据变化的错误类型
-|未独立观察终端容量错误
-|未在本对照中独立观察仅控制连接限制
-|未在该配对中观察 Windows 目标检查限制
terminal_input.retire+terminal_input.input_frames|授权或代次变化后的服务拒绝
terminal_input.retire|已撤销凭据不再用于新终端
-|未独立观察终端主机核验错误
terminal_transport.transport|目录标记异常
terminal_transport.transport|指定实例的持久能力不可用
terminal_slots.multi+terminal_input.managed|旧实例不匹配、尝试重复打开
terminal_transport.transport+terminal_browser.replacement|无法确认持久实例、失败状态和再次检查
terminal_slots.multi|明确结束后的结果未知
-|未执行 30 分钟空闲断开
-|未以浏览器连接错误代替该服务端业务错误码
terminal_input.input_frames+terminal.enabled|终端控制与输入的错误类型
-|未单独输入无效服务端数据
terminal.enabled+terminal_browser.replacement|关闭和实例变化后的旧桥接释放
""".strip().splitlines()


def source_rows(folder, name, expected):
    path = folder / (name + ".tsv")
    require(digest(path) == expected, "Review updated protocol index")
    with path.open() as src:
        return list(csv.DictReader(src, delimiter="\t"))


def samples(row):
    data = row.get("checked", {})
    require(
        data
        and all(isinstance(v, list) and v and k.isdecimal() and 200 <= int(k) < 300 for k, v in data.items()),
        "Need service-specific schema-checked success",
    )
    return "|".join(sorted(data)), "|".join(sorted(set().union(*data.values())))


def group_input(folder, matrix, pins, group):
    ref = {"C": "A", "D": "B"}[group]
    proof = matrix["groups"][group]
    reference = matrix["groups"][ref]
    service_path = folder / f"service-{group}.json"
    service = expect(
        checked(service_path),
        batch=matrix["batch"],
        group=group,
        run=proof["run"],
        binarySha256=proof["binarySha256"],
    )
    require(service["attempted"] == len(service["attempts"]) == 234, "Incomplete source suites")
    require(proof["frontendSha256"] == reference["frontendSha256"], "Web pair mismatch")
    channels = expect(
        checked(folder / f"channels-{group}.json"),
        group=group,
        reference=ref,
        batch=matrix["batch"],
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        run=proof["run"],
        referenceWeb=reference["run"],
        python=pins["main"],
        rust=pins[BE],
        service=digest(service_path),
    )
    require(channels["original"].keys() == CASES.keys(), "Incomplete comparison")
    for name, row in channels["original"].items():
        first = service["attempts"][name][0]
        expect(row, log=first["log"], exit=first["exit"])
        if not first["exit"]:
            require(row["cases"] == sorted(CASES[name].split()), "Missing one side")
    return service, channels


def event_checks(observations, group, run, batch):
    result = {}
    for item in observations:
        if item["case"] != "events" or item["group"] != group:
            continue
        expect(item, run=run, batch=batch, passed=True, assets=True, exit=0)
        k = item["engine"], item["view"]
        require(k not in result and (CLIENTS | EVENTS).issubset(item["checks"]), "Incomplete events")
        result[k] = item
    require(
        set(result) == {(e, v) for e in ("chromium", "firefox", "webkit") for v in ("desktop", "touch")},
        "Missing browser",
    )
    return sorted(set.intersection(*(set(it["checks"]) for it in result.values())))


def page_checks(rows, group, run, batch, traced=False):
    """Require all six ordinary runs and two independent UI probes before classifying a cycle."""
    scenarios = set(UI_ADDED if traced else CYCLES)
    prefix = "trace-" if traced else ""
    engines = ("chromium",) if traced else ("chromium", "firefox", "webkit")
    missing = set(product(scenarios, engines, ("desktop", "touch")))
    failures = set()
    for row in rows:
        case = row["case"].removeprefix(prefix)
        if row["group"] != group or case not in scenarios or row["case"] != prefix + case:
            continue
        key = case, row["engine"], row["view"]
        require(key in missing, "Repeated or unexpected cycle observation")
        missing.remove(key)
        operation, marker, failure, reason, line = CYCLES[case]
        expect(row, batch=batch, run=run, assets=True)
        if group in "AB":
            expect(row, passed=True, exit=0)
            require(marker in row["checks"], "Missing cycle rejection")
            continue
        expect(row, passed=False, exit=1, failure=failure, reason=reason, line=line)
        if case == "creation-paths":
            require(failure in row["checks"] and marker not in row["checks"], "Unreviewed path result")
        else:
            require(failure.replace(".cycle", ".page") in row["checks"], "No accepted page observed")
            if traced:
                require(UI_ADDED[case] in row["checks"], "Verify UI after cycle")
        failures.add(operation)
    require(not missing, "Missing cycle observations")
    return failures


def paired_difference(service, op):
    if op not in DIFFERENCES:
        return "—"
    suite, py, rs, description = DIFFERENCES[op]
    attempts = service["attempts"][suite]
    require(any(a["exit"] == 0 and a.get("capture") for a in attempts), "Unconfirmed service fixture")
    for side, (kind, status) in (("python", py), ("rust", rs)):
        require(suite in service["http"][op][side].get(kind, {}).get(status, []), "Review status evidence")
    return f"{suite} · {description} · {py[1]}/{rs[1]}"


def webkit_replacement(channels):
    extra = channels["extra"]
    tests = sorted(CASES["terminal_browser"].split())
    first = extra["webkit"]["terminal_browser"]
    if first["exit"] == 0:
        expect(first, cases=tests)
        return False
    before = {"Python": tests, "Rust": [k for k in tests if k != "replacement"]}
    for name in ("webkit", "webkit-repeat"):
        expect(
            extra[name]["terminal_browser"], exit=1, beforeFailure=before, lastStarted=["Rust", "replacement"]
        )
    for i in (1, 2):
        observed = expect(extra["webkit-close-" + str(i)]["terminal_browser"], exit=0, cases=tests)
        expect(observed["closeStatus"]["Python"], closed=True, clean=True, errors=0)
        expect(observed["closeStatus"]["Rust"], closed=True, clean=(i == 1), errors=i - 1)
    return True


def catalog_pages(path, matrix):
    """This E04 fixture replays Web resources only, without a paired product service."""
    require(path == path.resolve(), "Unresolved E04 evidence")
    if matrix["batch"] == catalog_version.MATRICES["007"][0]:
        require(
            digest(path) == "77a6e1b05711fd5c04d7b39e21cffc0f88185a33b5a6db5735ad2fedcca01127",
            "Review the new E04 page run",
        )
        data = json.loads(path.read_bytes())
        expect(
            data,
            script=catalog_version.SCRIPT,
            runner="308dab846735df73b5263414c985a16e4765fc9e7607b3ab9aa1ab4379bad5ce",
        )
    else:
        require(
            matrix["batch"] == catalog_version.BATCH
            and digest(path) == "d29b0b249d77a7b20ab3fb70432dcfa3bf0faf2ce3711f2478506e1351df1b06",
            "Review the new E04 page trials",
        )
        trials = json.loads(path.read_bytes())
        require([r["trial"] for r in trials] == ["first", "controlled", "verified"], "Missing page history")
        data = trials[-1]["report"]
    expect(
        data,
        batch=matrix["batch"],
        main=matrix["branches"]["main"]["commit"],
        frontend=matrix["branches"][FE]["commit"],
        engine="chromium",
    )
    require(set(data["groups"]) == {"A", "B"}, "Separate Web-only coverage")
    for group, page in data["groups"].items():
        proof = matrix["groups"][group]
        expect(page, run=proof["run"], webSha256=proof["frontendSha256"])
        require(tuple(row["name"] for row in page["cases"]) == catalog_version.CASES, "Missing case")
        for row in page["cases"]:
            expect(row, passed=True, exit=0, stages=catalog_version.expected(row["name"]))
    return set(data["groups"])


def service_refs(markers, channels, event_ids):
    if markers == "-":
        return "未测试"
    for marker in markers.split("+"):
        suite, case = marker.split(".")
        if suite == "events":
            require(any(k.startswith("INT." + case + ".") for k in event_ids), "Unobserved frame")
        else:
            original = channels["original"][suite]
            require(case in CASES[suite].split(), "Unknown service case")
            if case not in original.get("cases", []):
                return "阻塞"
    return "部分验证"


def write(output, rows):
    with output.open("x") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def browser_sources(batch):
    if batch == catalog_version.MATRICES["007"][0]:
        return "lifecycle.jsonl", "priority.jsonl", "cycles.jsonl"
    require(batch == catalog_version.BATCH, "Review new browser sources")
    return "events.jsonl", "cycles.jsonl", "cycles-ui.jsonl"


def report(args):
    args.folder = args.folder.absolute()
    pins = read_pins(args.pins)
    matrix = checked(args.folder / "matrix.json")
    for k in (BE, FE, INT, "main"):
        expect(matrix["branches"][k], commit=pins[k])
    ws = source_rows(args.index, "websocket", WS_SHA)
    http = [r for r in source_rows(args.index, "operations", HTTP_SHA) if r["操作"].startswith("H")]
    require(len(ws) == len(NOTES) == 66 and len(http) == 114, "Review protocol rows")
    events, cycles, trace = browser_sources(matrix["batch"])
    inputs = ["matrix.json", events, cycles, trace]
    observations = {}
    for name in inputs[1:]:
        with (args.folder / name).open() as f:
            observations[name] = list(map(json.loads, f))
    pages = set()
    page_path = args.folder / "catalog-version.json"
    if page_path.exists():
        pages = catalog_pages(page_path, matrix)
        inputs.append(page_path.name)
    groups = {}
    require(len(set(args.pairs)) == len(args.pairs), "Repeated pair")
    failures, replacement = {}, {}
    for pair in args.pairs:
        inputs.extend([f"service-{pair}.json", f"channels-{pair}.json"])
        service, channels = group_input(args.folder, matrix, pins, pair)
        replacement[pair] = webkit_replacement(channels)
        for g, side in ((channels["reference"], "python"), (pair, "rust")):
            source = g, matrix["groups"][g]["run"], matrix["batch"]
            ids = event_checks(observations[events], *source)
            failures[g] = page_checks(observations[cycles], *source)
            require(
                page_checks(observations[trace], *source, traced=True) == failures[g] & {"H109"},
                "Conflicting trace",
            )
            groups[g] = pair, side, service, channels, ids
    routes = []
    for r in http:
        k = r["操作"]
        row = {"操作": k, "传输": r["传输"], "主责F": r["主责F"]}
        for g, (pair, side, service, _, _) in sorted(groups.items()):
            row["专项差异（Python/Rust）"] = paired_difference(service, k)
            row["回环检查"] = {
                "H060": f"{cycles} · INT-024",
                "H109": f"{cycles} + {trace} · INT-025",
            }.get(k, "—")
            facts = service["http"][k][side]
            codes, tests = samples(facts)
            others = sorted(
                {code for kind, by_code in facts.items() if kind != "checked" for code in by_code}
            )
            row.update(
                {
                    g: "未通过" if k in failures[g] else "部分验证",
                    g + "成功码": codes,
                    g + "成功样本套件": tests,
                    g + "其余码": "|".join(others) or "—",
                    g + "证据": f"service-{pair}.json#http.{k}.{side}",
                }
            )
        routes.append(row)
    sockets = []
    for n, (r, raw) in enumerate(zip(ws, NOTES, strict=True), 1):
        marker, detail = raw.split("|")
        row = {
            "序号": n,
            "操作": r["操作"],
            "通道": r["通道"],
            "消息": r["消息"],
            "归属F": r["归属F"],
            "证据键": marker if marker != "-" else "—",
            "实测范围和缺口": detail,
        }
        if n == 7 and pages:
            require(r["操作"] == "E04" and marker == "-", "Unexpected E04 entry")
            row["证据键"] = "catalog-version.E04"
            row["实测范围和缺口"] = "A、B 页面模拟四种目标版本，核对补读、恢复及零写入。未测真实服务和 C、D"
        for g, (_, _, _, channels, ids) in sorted(groups.items()):
            state = service_refs(marker, channels, ids)
            if n == 7 and g in pages:
                state = "部分验证"
            if replacement.get(g) and n in (47, 66):
                state = "未通过"
            row[g] = state
        sockets.append(row)
    args.out.mkdir()
    summary = {
        "batch": matrix["batch"],
        "sources": pins,
        "inputs": {f: digest(args.folder / f) for f in inputs},
        "definitions": {"operations.tsv": HTTP_SHA, "websocket.tsv": WS_SHA},
        "groups": {g: matrix["groups"][g]["run"] for g in sorted(groups)},
        "results": {},
    }
    for name, data in (("websocket", sockets), ("http", routes)):
        write(args.out / (name + ".tsv"), data)
        counts = {g: dict(Counter(r[g] for r in data)) for g in sorted(groups)}
        summary["results"][name] = dict(counts=counts, sha256=digest(args.out / (name + ".tsv")))
        print(name, counts)
    (args.out / "protocols.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("pins", "folder", "index", "out"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--pairs", choices=("C", "D"), nargs="+", default=["C", "D"])
    report(cli.parse_args())
