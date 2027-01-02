"""Build the 010 operation and message evidence without borrowing an older run."""

import argparse
from collections import defaultdict
from pathlib import Path

from batch import require
import channel_results
from browser_matrix import verdict
import candidate_contract_links
from candidate_methods import BOOK, TOOLS
import candidate_protocol_probes as probes
from candidate_review_inputs import Inputs, frozen
import candidate_transition_links
from candidate_units import separate
import candidate_upload_coverage as uploads
from joint import SUITES
import protocols
import protocol_review
from verify_matrix import expect

EXTRA = {
    "H015": "preference-retention.json，四组双设备核对菜单、计划排序及重启读回",
    "H016": "preference-retention.json，四组旧形态保留、旧修订拒绝 409、非法值拒绝 422",
    "H020": "restore-triggers.json，C/D 自建正常，导入副本登录后未恢复目标，未手动 H075（INT-016）",
    "H054": "batch-integrity.json，四组各五次。损坏清单时 A/B 200、C/D 404（INT-042）",
    "H060": "browser.tsv，A/B 拒绝路径游标回环，C/D 首轮与复测均超时（INT-024）",
    "H065": "models.json 和 model-attempts.json，四组两轮空名称均保留一项（INT-036）",
    "H066": "answer-uncertain.tsv 和 transitions.tsv，四组读回已核对旧记录与明确重试的新记录",
    "H067": "异步答题，四组核对结果未知的原操作及重连后的同一记录",
    "H068": "batch-integrity.json，四组在五种副本条件均 200。另测异步答题核对前按号查询",
    "H069": "异步答题，四组取消无写入，明确确认仅一次，未代答",
    "H070": "completion.tsv 的四组单待办释放，另核对异步题目重连恢复",
    "H052": "completion-groups.json，仅 C/D 两设备主动回读，待办与活动轮分别核对",
    "H086": "upload-destination.tsv，目录读数交付时序与 H101 最终落点分开核对。A 重新生成先读 H086",
    "H091": "completion.tsv 的四组单待办详情和撤去，另核对异步答题重连",
    "H092": "异步答题四组原号读回未知结果，未核对的新号拒绝 409，主动重试才增加原生次数",
    "H093": "delivery-switch.tsv 和 transitions.tsv，中断受理前后切换，三内核双视图",
    "H096": "delivery-switch.tsv 和 transitions.tsv，发送和补充受理前后切换。另见 regenerate-check.json，确认后 A 在清单送达前解锁（INT-001）",
    "H097": "models.json 和 model-attempts.json，四组两轮空名称均保留一项（INT-036）",
    "H100": "plan-apply.json，四组 Chromium 桌面，确认、复查、释放、重试及回执丢失",
    "H101": "upload-destination.tsv，页面先见变化时 B/D 停发，A/C 错写（INT-054）。晚变目录四组均见 201 错写（INT-055）。切换另查 transitions.tsv 和 upload-switch.tsv",
    "H073": "rank-confirm.tsv，B 末次排序后读回，首轮及复测未核实，另两次原样和一次诊断符合（INT-064）",
    "H109": "browser.tsv，两种回环 C/D 首轮与复测均未通过（INT-025）",
    "H114": "rank-confirm.tsv，B 首轮 11 秒未见最终写入回执，复测无报告，补充 3 次实际顺序符合（INT-064）",
}


def full_suite(inputs, name):
    records = inputs.lines(name)
    missing = SUITES[name].scope()
    for row in records:
        case = tuple(row[k] for k in ("group", "case", "engine", "view"))
        require(case in missing, "Duplicate or unapproved browser evidence")
        missing.remove(case)
        verdict(row, inputs.matrix)
    require(not missing, "Missing browser evidence")
    return records


def trace_rows(inputs, names):
    """Preserve each observation and match the row number of every repeated failing case."""
    rows = []
    for name, data in names.items():
        again = inputs.retests(name, data)
        refs = {r["line"]: r["first"] for r in again["compared"]}
        require(
            all(r["key"][1] == "clients" and r["passed"] for r in again["extra"]),
            "Unexpected retest controls",
        )
        for repeat, records in enumerate((data, again["repeat"])):
            if repeat and name in ("priority", "cycles"):
                for group in "CD":
                    protocols.page_checks(
                        records,
                        group,
                        inputs.groups[group]["run"],
                        inputs.matrix["batch"],
                        traced=name == "cycles",
                    )
            for number, row in enumerate(records, 1):
                key = row["case"].removeprefix("trace-")
                if key == "events":
                    marker = "WSS"
                elif key in protocols.CYCLES:
                    marker = protocols.CYCLES[key][0]
                else:
                    continue
                if repeat:
                    require(
                        number in refs and row["group"] in "CD" and not row["passed"],
                        "Different browser retest",
                    )
                rows.append(
                    [
                        f"retests/{name}.json" if repeat else name + ".jsonl",
                        number,
                        refs[number] if repeat else number,
                        marker,
                        row["group"],
                        row["case"],
                        row["engine"],
                        row["view"],
                        verdict(row, inputs.matrix),
                        row.get("failure", ""),
                        row.get("checks", []),
                    ]
                )
    require(
        len(rows) == 156 and sum(r[0].startswith("retests/") for r in rows) == 44, "Unexpected profile count"
    )
    inputs.add("browser", "回执 本次条目 首轮行 协议 组别 输入 内核 视图 结果 停止位置 已达断言", rows)


def ranks(inputs):
    """Keep non-diagnostic 010 B failures separate from later instrumented results."""
    import rank_confirm
    from candidate_review_inputs import approved
    from verify_matrix import checked

    for script in ("rank_confirm", "rank_confirm_run", "rank_confirm_probe", "current_order"):
        inputs.bind(TOOLS / (script + ".py"))
    data = checked(
        approved(
            inputs, "rank-confirm.json", "dfab511936ab01cc17f52320feef892fa461d60028a306a6e74f720c1afec1f9"
        )
    )
    rank_confirm.check(data)
    rows = []
    for name in rank_confirm.FOLDERS:
        pair = data["attempts"][name]
        entry = pair[rank_confirm.CASE]
        row = entry["row"]
        expect(row, group="B", batch=inputs.matrix["batch"], run=inputs.groups["B"]["run"])
        trace = entry["trace"]
        diagnostic = trace["control"] if trace else {}
        rows.append(
            [
                name,
                pair["clients"]["row"]["exit"],
                row["exit"],
                entry["phase"],
                entry["bytes"],
                row.get("line", ""),
                row["checks"],
                diagnostic.get("requests", ""),
                diagnostic.get("fetchedStatus", ""),
                diagnostic.get("requestFailed", ""),
                [str(r["scopedLists"]) for r in trace["native"]] if trace else [],
                [str(r["writes"]) for r in trace["native"]] if trace else [],
                entry["stdout"],
                entry["stderr"],
            ]
        )
    inputs.add(
        "rank-confirm",
        "B轮次 先导退出 主体退出 位置 报告字节 行号 已达断言 末次请求数 H114状态 丢回执事件 范围读取 原生五类写入 结果摘要 错误摘要",
        rows,
    )


def pages(inputs):
    names = {name: full_suite(inputs, name) for name in ("lifecycle", "priority", "cycles")}
    events, failures = {}, {}
    for group, proof in inputs.groups.items():
        identity = group, proof["run"], inputs.matrix["batch"]
        events[group] = protocols.event_checks(names["lifecycle"], *identity)
        failures[group] = protocols.page_checks(names["priority"], *identity)
        traced = protocols.page_checks(names["cycles"], *identity, traced=True)
        require(traced == failures[group] & {"H109"}, "Cycle trace differs from first run")
        failures[group].update({"H065", "H097"})
        if group in "CD":
            failures[group].add("H020")
        if group in inputs.misplaced:
            failures[group].add("H101")
    trace_rows(inputs, names)
    ranks(inputs)
    return events, failures


def supplements(inputs):
    probes.maintenance(inputs)
    probes.plan(inputs)
    probes.completion(inputs)
    probes.answer(inputs)
    candidate_transition_links.attach(inputs)
    probes.delivery(inputs)
    uploads.in_flight(inputs)
    inputs.misplaced = uploads.destination(inputs)
    return probes.simulations(inputs)


def include_repeats(data):
    """A Firefox native repeat is additional evidence. Synthetic paste remains separate."""
    extra = data["extra"].copy()
    repeated = data.get("extraRepeats", {})
    require(set(repeated) <= {"firefox"}, "Unapproved browser repeat")
    channel_results.check_engines(extra, "firefox" in repeated, "webkit-repeat" in extra)
    if repeated:
        rows = repeated["firefox"]
        require(set(rows) == {"terminal_browser"} and "firefox-repeat" not in extra, "Wrong Firefox rerun")
        row = rows["terminal_browser"]
        frozen.check_attempt(row)
        frozen.check_transcript("terminal_browser", row)
        expect(row, script=extra["firefox"]["terminal_browser"]["script"])
        require("closeStatus" not in row, "Unexpected close instrumentation")
        extra["firefox-repeat"] = rows
    return dict(data, extra=extra)


def channel_cases(data):
    """A stopped Python probe can leave the paired Rust case unobserved, and vice versa."""
    markers = defaultdict(list)
    for n, note in enumerate(protocols.NOTES, 1):
        for key in note.split("|", 1)[0].split("+"):
            if key != "-" and not key.startswith("events."):
                markers[key].append(str(n))
    matrix = {suite + "." + case for suite, cases in channel_results.CASES.items() for case in cases.split()}
    require(
        len(matrix) == 58 and len(markers) == 47 and markers.keys() <= matrix, "Review WS source associations"
    )
    output = []
    for pair, suite, attempt, row in protocol_review.channel_history(data):
        for g, (cohort, side) in protocol_review.GROUPS.items():
            if pair != cohort:
                continue
            completed = set(protocol_review.completed(row, side))
            for case in channel_results.CASES[suite].split():
                started = row.get("lastStarted") == [side, case]
                require(not (started and case in completed), "A stopped case cannot be counted twice")
                state = "已完成" if case in completed else "开始后中止" if started else "无完成记录"
                output.append(
                    [
                        pair,
                        g,
                        side,
                        suite,
                        case,
                        attempt,
                        row["exit"],
                        state,
                        markers.get(suite + "." + case, []),
                        row["log"],
                    ]
                )
    return output


def channels(inputs):
    records = frozen.channel_inputs(inputs)
    data = {pair: include_repeats(data) for pair, data in records.items()}
    if data:
        inputs.add(
            "channel-cases", "配对 组别 服务侧 专项 用例 轮次 退出 进展 消息行 日志摘要", channel_cases(data)
        )
    return data


def review(inputs):
    for name in (
        "protocol_review",
        "candidate_protocols",
        "candidate_protocol_probes",
        "candidate_upload_coverage",
        "channel_results",
    ):
        inputs.bind(TOOLS / (name + ".py"))
    driver = separate("protocol_review")
    original = driver.definitions

    def definitions(i):
        http, frames = original(i)
        candidate_contract_links.contracts(i, http, frames)
        return http, frames

    driver.definitions = definitions
    driver.Inputs = lambda pending: inputs
    driver.channel_inputs = channels
    driver.supplements = supplements
    driver.pages = pages
    driver.HTTP_NOTES = dict(EXTRA)
    return driver


def preliminary():
    inputs = Inputs(True)
    driver = review(inputs)
    channels = driver.channel_inputs(inputs)
    http, frames = driver.definitions(inputs)
    simulations = driver.supplements(inputs)
    missing = [
        n + ".jsonl" for n in ("lifecycle", "priority", "cycles") if not (BOOK / (n + ".jsonl")).is_file()
    ]
    if missing:
        inputs.missing.extend(missing)
    else:
        driver.pages(inputs)
    print(
        {
            "http": len(http),
            "messages": len(frames),
            "simulations": len(simulations),
            "channels": sorted(channels),
            "observations": {k: len(rows) for k, (_, rows) in inputs.extra_tables.items()},
            "awaiting": inputs.missing,
        }
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path, nargs="?")
    args = cli.parse_args()
    if args.output:
        data = Inputs()
        review(data).report(args.output.absolute())
    else:
        preliminary()
