"""Reconcile the 007 service pair receipts, public browser probes and immutable H/WS definitions."""

import argparse
from collections import Counter
from pathlib import Path

import protocols
from channel_results import CASES
from protocol_review_inputs import DEFINITIONS, PAIRS, SOURCE, Inputs, channel_inputs
from scripts.build.common import digest, require
from verify_matrix import expect

# The descriptions below refer to the reviewed excerpts of these exact supplemental runs.
SUPPLEMENTS = {
    "message-states": "4386f0b98c0d7147ca5a00cb72739318201844000bb39e8cc4bf2b5547f3f881",
    "terminal-states": "fbc424113961ff1cb39e297b3c513e67360243a129e91ee3b2d56cd16813376e",
    "preference-retention": "deb458a3f59188c4cd8f84c9d38eee2bd6d27e174d4c5cfd90f284b23005e79f",
    "batch-integrity": "14d6ac70ffacdfed80f9771b9a0b23da59373267b0cf831017909336ea38485a",
    "plan-apply": "4c66c0c432225390036b6820d18c945e22994b964cad8270142e3270c89e18eb",
    "restore-triggers": "d87ed3479b74b314d2211fdb6fc1d4f96064c61c96f2f298124d7545843c3caa",
    "delivery-switch": "95c10df460f7a7b7087f09525b899fe06c51c81a6fc36630639a28415a4deded",
    "upload-switch": "21b51df2d8e610638916c43df412e8836581293ead8e81b6758dc6fc4b96089a",
    "upload-switch-repeat": "801ef44fb6a3d89592a1c0f7ed720162258e9031a684b561b9eabd27bb164797",
    "models": "80b2940c74a3a00d8739db0c6b0dd37004a61b506d5acbcd7befc036d6454a4f",
}
HTTP_NOTES = {
    "H015": "四组 preference-retention.json，双设备逐步读回菜单和计划排序",
    "H016": "四组 preference-retention.json，旧形态保留、旧修订 409、非法值 422",
    "H020": "restore-triggers.json，C/D 自建正常，导入后已登录但未恢复目标，未手动 H075（INT-016）",
    "H054": "batch-integrity.json，四组 5 种副本，摘要不一致时 A/B 200、C/D 404，待定口径（INT-042）",
    "H060": "priority.jsonl 创建路径回环，A/B 拒绝，C/D 六个环境均超时（INT-024）",
    "H065": "models.json，四组普通及回环符合，空名称均保留一项（INT-036）",
    "H093": "仅 A delivery-switch.json，中断在受理前和回执前切换，各六种环境",
    "H096": "仅 A delivery-switch.json，发送和补充各在受理前和回执前切换，各六种环境",
    "H097": "models.json，四组普通及回环符合，空名称均保留一项（INT-036）",
    "H100": "四组 plan-apply.json，Chromium 桌面确认、拒绝、丢回执、未知与手动恢复",
    "H101": "仅 A upload-switch.json 5/6，WebKit 触摸原测与 upload-switch-repeat.json 均在末尾范围检查失败",
    "H109": "priority.jsonl 两种回环，C/D 均失败，见 cycles.jsonl 及 D 的 cycles-repeat.jsonl（INT-025）",
}
SIMULATED = {
    7: ("AB", "catalog-version.E04", "A/B 模拟旧版目标目录，Chromium 页面的补读、恢复及零写入"),
    23: ("A", "message-states.E05", "仅 A 三内核模拟旧帧，重新订阅、单次重置和草稿保留"),
    65: ("A", "message-states.T07", "仅 A 三内核模拟缺字段，保留已确认内容、重查及恢复"),
}
GROUPS = {"A": ("C", "Python"), "B": ("D", "Python"), "C": ("C", "Rust"), "D": ("D", "Rust")}


def model_checks(inputs):
    data = inputs.read("models")
    require(set(data["groups"]) == set(GROUPS), "Missing model test")
    for group, record in data["groups"].items():
        proof = inputs.groups[group]
        expect(record, binary=proof["binarySha256"], run=proof["run"])
        for case, variant in zip(record["cases"], ("normal", "empty", "cycle"), strict=True):
            expect(case, group=group, variant=variant, passed=variant != "empty")
            for op in ("H065", "H097"):
                result = case["models"][op]
                expect(result, native=2, status=409 if variant == "cycle" else 200)
                if variant != "cycle":
                    expect(result, empty=int(variant == "empty"))


def supplements(inputs):
    pages = protocols.catalog_pages(inputs.bind(SOURCE / "catalog-version.json"), inputs.matrix)
    require(pages == set("AB"), "Wrong E04 coverage")
    for name, checksum in SUPPLEMENTS.items():
        path = inputs.bind(SOURCE / (name + ".json"))
        require(digest(path) == checksum, "Reassess probe results: " + name)
        data = inputs.read(name)
        if "pins" in data:
            expect(data, pins=inputs.pins)
        if "group" in data:
            expect(data, group="A", run=inputs.groups["A"]["run"])
        for key in ("groups", "programs"):
            if key in data:
                require(set(data[key]) == set("ABCD" if key == "groups" else "CD"), "Missing group")
                for g, row in data[key].items():
                    expect(row, run=inputs.groups[g]["run"])
    model_checks(inputs)
    simulations = dict(SIMULATED)
    for case in inputs.read("terminal-states")["cases"].values():
        expect(case, status="ok")
        simulations[case["row"]] = (
            "A",
            f"terminal-states.{case['operation']}.{case['label']}",
            "仅 A 的 Python ASGI 模拟控制、时钟及状态，无实际终端或真实时长",
        )
    require(len(simulations) == 10, "Missing simulated cases")
    return simulations


def definitions(inputs):
    rows = []
    for name, sha in (("operations", protocols.HTTP_SHA), ("websocket", protocols.WS_SHA)):
        path = inputs.bind(DEFINITIONS / (name + ".tsv"))
        require(inputs.ledger["tables"][path.name] == sha, "Changed 007 protocol definitions")
        rows.append(protocols.source_rows(DEFINITIONS, name, sha))
    http = [r for r in rows[0] if r["操作"].startswith("H")]
    require(len(http) == 114 and len(rows[1]) == len(protocols.NOTES) == 66, "Review definitions")
    return http, rows[1]


def pages(inputs):
    records = inputs.lines("lifecycle")
    cycles = inputs.lines("priority")
    traces = inputs.lines("cycles")
    events, failures = {}, {}
    for group, proof in inputs.groups.items():
        identity = group, proof["run"], inputs.matrix["batch"]
        events[group] = protocols.event_checks(records, *identity)
        failures[group] = protocols.page_checks(cycles, *identity)
        evidence = protocols.page_checks(traces, *identity, traced=True)
        require(evidence == failures[group] & {"H109"}, "Trace disagrees with original")
        failures[group].update({"H065", "H097"})
        if group in "CD":
            failures[group].add("H020")
    repeat = [r for r in inputs.lines("cycles-repeat") if r["case"].startswith("trace-")]
    require({r["case"] for r in repeat} == {"trace-" + k for k in protocols.UI_ADDED}, "Missing retry")
    for r in repeat:
        case = r["case"].removeprefix("trace-")
        expect(
            r,
            batch=inputs.matrix["batch"],
            group="D",
            run=inputs.groups["D"]["run"],
            view="touch",
            engine="chromium",
            passed=False,
            exit=1,
            failure=protocols.CYCLES[case][2],
        )
        require(protocols.UI_ADDED[case] in r["checks"], "Changed trace")
    return events, failures


def http_rows(http, services, failures):
    result, samples = [], []
    for row in http:
        op = row["操作"]
        item = [op, row["传输"], row["主责F"], HTTP_NOTES.get(op, "")]
        for pair in PAIRS:
            if pair not in services:
                item.append("")
                continue
            service = services[pair]
            if op in protocols.DIFFERENCES:
                name = protocols.DIFFERENCES[op][0]
                difference = (
                    name + " 专项未完成"
                    if service["attempts"][name][-1]["exit"]
                    else protocols.paired_difference(service, op)
                )
                item.append(difference)
            else:
                item.append("")
            for side, kinds in sorted(service["http"][op].items()):
                for kind, codes in sorted(kinds.items()):
                    for status, suites in sorted(codes.items()):
                        for suite in suites:
                            trials = service["attempts"][suite]
                            samples.append([op, pair, side, kind, status, suite, history(trials)])
        for g, (pair, side) in GROUPS.items():
            data = services[pair]["http"][op].get(side.lower(), {}) if pair in services else {}
            successes, names = protocols.samples(data) if data.get("checked") else ("", "")
            rest = [
                kind + "." + code for kind in sorted(data) if kind != "checked" for code in sorted(data[kind])
            ]
            if op in failures[g]:
                state = "未通过"
            elif successes:
                state = "部分验证"
            else:
                state = "无成功样本" if pair in services else "待核对"
            item.extend([state, successes, names, rest])
        result.append(item)
    return result, samples


def history(rows):
    return [f"{r['mode']}={r['exit']}" for r in rows]


def channel_history(channels):
    for pair, data in sorted(channels.items()):
        for name, row in sorted(data["original"].items()):
            yield pair, name, "initial", row
            for i, later in enumerate(data.get("repeats", {}).get(name, []), 1):
                yield pair, name, f"repeat-{i}", later
        for label, tests in sorted(data["extra"].items()):
            for name, row in sorted(tests.items()):
                yield pair, name, label, row


def completed(row, side):
    return row["beforeFailure"][side] if row["exit"] else row["cases"]


def attempts_table(channels):
    rows = []
    for pair, name, label, row in channel_history(channels):
        line = [pair, name, label, row["exit"], row.get("lastStarted", [])]
        for side in ("Python", "Rust"):
            result = row.get("closeStatus", {}).get(side, {})
            closing = [f"{k}={result[k]}" for k in sorted(result)]
            line.extend([completed(row, side), closing])
        rows.append([*line, row["log"]])
    return rows


def ws_state(n, marker, group, channels, event_ids, simulations):
    if n in simulations:
        require(marker == "-", "Simulated row overlaps paired marker")
        return "仅模拟" if group in simulations[n][0] else "未测试"
    pair, side = GROUPS[group]
    require(marker != "-", "Missing scope decision")
    found = True
    for key in marker.split("+"):
        suite, case = key.split(".")
        if suite == "events":
            require(any(k.startswith("INT." + case + ".") for k in event_ids), "Missing browser event")
            continue
        require(case in CASES[suite].split(), "Unknown channel assertion")
        if pair not in channels:
            found = False
        else:
            data = channels[pair]
            cases = [data["original"][suite], *data.get("repeats", {}).get(suite, [])]
            if not any(case in completed(r, side) for r in cases):
                found = False
    if n == 3 and group in "CD":
        return "未通过"
    if n in (47, 66) and pair in channels:
        for engine, tests in channels[pair]["extra"].items():
            row = tests.get("terminal_browser", {})
            if engine.startswith("webkit") and row.get("lastStarted") == [side, "replacement"]:
                return "未通过"
            closing = row.get("closeStatus", {}).get(side)
            if closing and (not closing["clean"] or not closing["closed"] or closing["errors"]):
                return "未通过"
    return "部分验证" if found else "阻塞" if pair in channels else "待核对"


def ws_rows(ws, channels, events, simulations):
    result = []
    for n, (row, description) in enumerate(zip(ws, protocols.NOTES, strict=True), 1):
        marker, detail = description.split("|")
        display = marker
        if n in simulations:
            _, display, detail = simulations[n]
        if n == 3:
            detail += "。restore-triggers.json 导入副本 C/D 两次 E00 收到 pong 仍未恢复（INT-016）"
        if n in (47, 66):
            detail += "。另核 channels.tsv 的 WebKit replacement 与原关闭状态，不用后续成功抵消"
        states = [ws_state(n, marker, g, channels, events[g], simulations) for g in GROUPS]
        result.append([n, row["操作"], row["通道"], row["消息"], row["归属F"], display, detail, *states])
    return result


def report(dest, pending=False):
    inputs = Inputs(pending)
    inputs.bind(Path(__file__).with_name("protocols.py").absolute())
    channels = channel_inputs(inputs)
    http, ws = definitions(inputs)
    simulations = supplements(inputs)
    events, failures = pages(inputs)
    sockets = ws_rows(ws, channels, events, simulations)
    routes, samples = http_rows(http, inputs.services, failures)
    groups = " ".join(f"{g} {g}成功码 {g}成功专项 {g}其他样本" for g in GROUPS)
    tables = {
        "http": ("操作 传输 主责F 专项范围和差异 C配对差异 D配对差异 " + groups, routes),
        "websocket": ("序号 操作 通道 消息 归属F 证据键 范围和缺口 A B C D", sockets),
    }
    if samples:
        tables["http-samples"] = ("操作 配对 服务侧 类型 状态码 专项 历次退出", samples)
    if channels:
        fields = "配对 专项 轮次 退出 中断位置 Python完成 Python关闭 Rust完成 Rust关闭 日志摘要"
        tables["channels"] = (fields, attempts_table(channels))
    counts = {
        "http": {g: Counter(r[6 + 4 * i] for r in routes) for i, g in enumerate(GROUPS)},
        "websocket": {g: Counter(r[7 + i] for r in sockets) for i, g in enumerate(GROUPS)},
        "extras": {g: sorted(data["extra"]) for g, data in channels.items()},
        "service": {
            g: {
                key: len(row[key])
                for key in ("initialFailures", "remainingFailures", "adaptedPasses", "noHttpSamples")
            }
            | {"both": len(row["coverage"]["both"])}
            for g, row in inputs.services.items()
        },
    }
    return inputs.publish(dest, tables, counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--pending", action="store_true", help="Permit missing service receipts in draft only"
    )
    args = parser.parse_args()
    report(args.out, args.pending)
