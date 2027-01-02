"""Rebuild one full browser index and preserve both sides of each of its six pairings."""

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
import csv
from dataclasses import dataclass
import io
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from baseline_profiles import ENGINES, PAIR_DIGEST, joint_scope
from batch import ROOT, read_pins, require
import browser_matrix as browser
from coverage_index import table
from observations import NUMBERS, inputs_for
from scripts.build.common import digest
from verify_matrix import checked, expect

ORDER = browser.ORDER
PAIRS = tuple("".join(pair) for pair in combinations(ORDER, 2))
OUTCOMES = (
    "均通过",
    "左未通过",
    "右未通过",
    "均未通过",
    "仅左通过右未测",
    "仅左未过右未测",
    "左未测仅右通过",
    "左未测仅右未过",
    "均未测",
)
STATES = ("通过", *browser.FAILURES.values())
SCOPES = ("先导", "场景")
ISSUES = {
    "initial.tsv": "1aaa6e320f65093503abdba686602fedbedcbc6af7918a2964e206f0a42b3bfd",
    "followup.tsv": "16d7d39b9d31e761a54c179babbc5fd0c0aea633dc50433690820ce825fa4d56",
}

# These are reviewed links for the frozen 001 inputs only. The issue describes the scope
# to inspect, not a diagnosis for every row in it. No links are inferred from W labels.
CONDITIONS = """\
001 A report,timeout,early-end 14 追加等待和提前结束。已有清单的时序与首次清单等待分开
002 AC coalesced 14 旧索引与同键修订合并。普通退场后再次出现另见INT-047
003 AC history 12 旧脚本要求历史分页超时提示
003 AC history-spec 4 主线静默约定下的旧提示和细分检查
003 BD history-spec 2 新版提示与静默约定不一致，停在W08-121.silent
004 AC detached 14 未接入时的预览要求，入口条件与其他内容分列
005 AC receipts 12 跨目标自动读取。未覆盖全部调度条件
006 AC prompts,prompts-current,prompt-both,prompt-initial,prompt-reopen,prompt-review,prompt-server 41 编辑保护及独立诊断。初始读取中止的行未证明编辑丢失
007 D prompts 1 页面六项已达，旧版原生校验未过，不能按编辑丢失计
008 B uploads 1 W16-229联合断言。没有证据判断文件丢失
012 D search 1 Chromium模拟触摸搜索，未分解联合条件
021 CD archives-copy,archives-pins,appearance-settings,order-settings 26 旧版拒绝预期。当前成功契约单独验证
024 CD creation-paths 14 常用目录后继回环，不从末条成功标签判断超时原因
025 CD activity-earlier,activity-history,trace-activity-earlier,trace-activity-history 36 执行记录两类游标回环，附加界面观察限Chromium
028 AC goal-usage 14 有效目标读回后旧错误提示仍在
029 A uploads 2 WebKit附件布局终检，FE3.account.scope不证明身份失败
030 AC registry-deadline,registry-invitations,registry-recovery 18 两种核对结果提示文案，合成时限
031 AC registry-links 6 身份缺字段时的入口，与写入超时路径分列
032 D catalog-round 2 批量确认锁定，未核实末尾原生次数
033 D creation-receipts 1 创建与选择恢复联合检查
034 AC task-views-start 14 澄清后的等待。C桌面首轮没完成首条检查，另见细分诊断
035 AB blank-immediate 8 首消息立即刷新后的终检，含四条原样复查
037 CD ranks-temporary 12 首次取得身份与账号接替，另有撤回对照
039 AC ranks-session,ranks-gesture,ranks-live,ranks-point,ranks-sync 13 长按排序、重排落点与回读分开
040 CD ranks-receipt,ranks-reads 7 无效副本后重复读取。D只在计数轮中断
041 CD writes-button,writes-enter 24 上传中发送，缺有效回执。另测严格串行能力
044 BD goalcheck-permission 12 整体撤回管理范围后预览撤下。仅失去开工资格及重新进入分开
045 CD goalcheck-preflight,goalcheck-trace,goalcheck-transport 4 原请求超时与计数、传输诊断分开
047 A pending-dismissal 7 普通退场后同号问题再现。与合并事件共享W18-490
048 AC goalflow-early,goalinspect-early,goalretain-early 16 重接时目录回执晚到。无须撤权，与管理范围变化分开
- A retention 1 WebKit模拟触摸保留，在重接断言后停止
- B archives-pins 2 Firefox模拟触摸断言与WebKit第474行夹具异常，均未归为旧设置预期
- C panels-forms 1 首轮表单无有效报告
- C goalflow-reentry 1 WebKit模拟触摸未取得报告，未计入重接丢稿
- D interaction-popup 1 Chromium桌面无有效报告，另开服务复查"""

# source, follow-up, association, case(s). Joined only on group, engine and viewport.
# '>' distinguishes changed input or instrumentation. No order between extra runs is asserted.
LINKS = """\
blank-other blank-ACD-repeat 复测 blank-immediate,blank-rendered
blank-other blank-B-repeat 复测 blank-immediate,blank-rendered
catalog-spec details 诊断 history-spec
competition details 诊断 prompts-current
competition prompt-detail 诊断 prompts-current
core control 复测 uploads
core details 诊断 coalesced,detached
core competition 校验调整 prompts>prompts-current
extended cycles 复测 activity-earlier,activity-history,creation-paths,interaction-popup
extended goal-clauses 诊断 goal-usage,pending-dismissal,task-views-start
extended recheck-forms 复测 panels-forms
extended-other extended-firefox-recheck 复测 catalog-round
extended-other recheck-catalog 复测 catalog-round
extended-touch touch-reread-D 复测 catalog-round,creation-receipts
goal-flows-other goal-flows-recheck 复测 goalflow-reentry
goal-flows goal-traces 诊断 goalflow-early>goalinspect-early,goalflow-synced>goalinspect-synced
goal-flows goal-retention 诊断 goalflow-early>goalretain-early,goalflow-synced>goalretain-synced
goals goals-recheck 复测 goalcheck-preflight
goals goals-trace 诊断 goalcheck-preflight>goalcheck-trace
goals goals-transport 诊断 goalcheck-preflight>goalcheck-transport
goals goals-dismiss 撤下观察 goalcheck-permission>goalcheck-dismissed
mobile search-retest 细分复测 search
other recheck-resize 复测 uploads
prompt-both prompt-again 复测 prompt-both
ranks ranks-c-recheck 复测 ranks-receipt,ranks-session
ranks ranks-explain 诊断 ranks-receipt,ranks-session
ranks ranks-reads 诊断 ranks-receipt>ranks-reads
ranks ranks-retired 条件对照 ranks-temporary>ranks-retired
retention recheck-pins 复测 archives-pins
retention recheck-retention 复测 retention
retention settings-current 契约对照 archives-copy>current-archives-copy,archives-pins>current-archives-pins
settings-legacy settings-current 契约对照 appearance-settings>current-appearance-settings,order-settings>current-order-settings
writes upload-serial 校验调整 writes-button>writes-serial-button,writes-enter>writes-serial-enter
cycles cycles-ui 诊断 activity-earlier>trace-activity-earlier,activity-history>trace-activity-history"""


@dataclass(frozen=True)
class Entry:
    file: str
    line: int
    profile: int
    row: dict
    state: str

    @property
    def location(self):
        return f"{self.file}:{self.line}"

    @property
    def key(self):
        return browser.identity(self.row)


def result(left, right):
    require(all(s is None or s in STATES for s in (left, right)), "Unknown observed state")
    if left is None:
        return OUTCOMES[8] if right is None else OUTCOMES[6 + (right != "通过")]
    if right is None:
        return OUTCOMES[4 + (left != "通过")]
    return OUTCOMES[(left != "通过") + 2 * (right != "通过")]


def tsv(file):
    with file.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def sources(number, draft):
    directory = ROOT / "docs/acceptance" / number
    location = ROOT / "docs/comparison" / number / "pairs"
    pins = ROOT / "integration/batches" / f"{number}.json"
    frozen = read_pins(pins)
    matrix, _ = inputs_for(directory, frozen)
    expect(matrix, batch=NUMBERS[number], versions=digest(directory / "versions.json"))
    with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
        dest = Path(tmp) / "pairs"
        browser.run(frozen, directory, dest)
        for name in ("summary.json", "profiles.tsv"):
            require(digest(dest / name) == digest(location / name), "Stale published browser index: " + name)
    files = [pins, directory / "versions.json", location / "profiles.tsv", location / "summary.json"]
    source = checked(location / "summary.json")
    if number == "001":
        require(digest(location / "summary.json") == PAIR_DIGEST, "Review changed 001 receipts")
    actual = {"matrix.json": digest(directory / "matrix.json")}
    reports = {name: list(rows) for name, rows in browser.read(directory, actual)}
    expect(source, inputs=actual, pins=frozen, batch=matrix["batch"])
    files.extend(directory / x for x in actual)
    if number != "001":
        files.extend(ROOT / "docs/acceptance/001" / name for name in ("matrix.json", "versions.json"))
    scope = joint_scope() if number != "001" else {}
    missing = check_scope(reports, scope, draft)
    return matrix, source, reports, tsv(location / "profiles.tsv"), files, scope, missing


def check_scope(reports, scope, draft):
    missing = sorted(scope.keys() - reports.keys())
    require(not missing or draft, "Missing official reports: " + ", ".join(missing))
    for name in reports.keys() & scope.keys():
        rows = reports[name]
        require(
            len(rows) == len(scope[name]) and set(map(browser.identity, rows)) == scope[name],
            "Changed official scope: " + name,
        )
    return missing


def entries(matrix, reports, profiles):
    loc = {}
    by_row = defaultdict(dict)
    for p, item in enumerate(profiles, 2):
        file = item["来源"]
        require(
            item["已测组"] and item["已测组"] == "".join(g for g in ORDER if g in item["已测组"]),
            "Bad group list",
        )
        for g in ORDER:
            if g not in item["已测组"]:
                require(
                    all(item[g + k] == "—" for k in ("行", "结果", "标签")), "Unobserved side has an outcome"
                )
                continue
            number = int(item[g + "行"])
            require(0 < number <= len(reports[file]), "Invalid raw pointer")
            row = reports[file][number - 1]
            state = browser.verdict(row, matrix)
            group, case, engine, view = browser.identity(row)
            require(
                (g, item["场景"], item["内核"], item["视口"]) == (group, case, engine, view)
                and item[g + "标签"] == row.get("failure", "—")
                and item[g + "结果"] == state,
                "Bad browser index pointer",
            )
            require(
                row.get("browser") == ENGINES[engine] or (row.get("browser") is None and not row["passed"]),
                "Unknown reported browser",
            )
            entry = Entry(file, number, p, row, state)
            require(entry.location not in loc, "Reused observation")
            loc[entry.location] = by_row[p][g] = entry
        failed = "".join(g for g, e in by_row[p].items() if e.state != "通过")
        require(item["未通过组"] == (failed or "—"), "Wrong failed side")
    require(len(loc) == sum(map(len, reports.values())), "Unindexed observations")
    return loc, by_row


def index_issues(paths):
    issues = {}
    for name, checksum in ISSUES.items():
        path = ROOT / "docs/issues" / name
        require(digest(path) == checksum, "Review changed issue scope")
        paths.append(path)
        for line, row in enumerate(tsv(path), 2):
            if row["原批次"] == "001":
                key = row["编号"]
                require(key not in issues, "Duplicate issue")
                issues[key] = (f"docs/issues/{name}:{line}", row)
    return issues


def labels(entries, issues):
    """Match only reviewed issue contexts. A reported failure can predate any product check."""
    context = {}
    for line in CONDITIONS.splitlines():
        number, groups, names, expected, limit = line.split(" ", 4)
        issue = "INT-" + number if number != "-" else ""
        cases = names.split(",")
        count = 0
        for key, entry in entries.items():
            group, case, _, _ = entry.key
            if entry.state == "通过" or group not in groups or case not in cases:
                continue
            require(key not in context, "Ambiguous failure reference")
            origin, role = "", ""
            if issue:
                origin, detail = issues[issue]
                for phase in ("首轮", "复测"):
                    for ref in detail[phase + "证据"].split("|"):
                        source, _, named_cases = ref.partition("#")
                        if source == "001/" + entry.file and case in named_cases.split(","):
                            role = "问题表" + phase + "输入"
            else:
                origin = {
                    "interaction-popup": "docs/acceptance/001/browser-gaps.md:26",
                    "goalflow-reentry": "docs/issues/INT-048.md:37",
                }.get(case, "docs/acceptance/001/browser-gaps.md:28")
            context[key] = (issue, origin, role or ("相关场景" if issue else "单列"), limit)
            count += 1
        require(count == int(expected), "Review issue classification " + names)
    require(
        set(context) == {k for k, e in entries.items() if e.state != "通过"}, "Unclassified 001 exception"
    )
    return context


def relation(left, right, kind):
    a, _, x, y = left.key
    b, _, u, v = right.key
    require((a, x, y) == (b, u, v) and left.file != right.file, "Mismatched group, browser or view")
    require("clients" not in (left.key[1], right.key[1]), "Pilot must remain separate")
    if kind in ("复测", "细分复测"):
        require(left.key == right.key, "A different scenario cannot count as a repeat")
    return left, right, kind


def associations(number, entries, official):
    keyed = defaultdict(dict)
    for e in entries.values():
        if e.key[1] != "clients":
            keyed[e.key][e.file] = e
    links = []
    confirmed = set()
    if number == "001":
        for line in LINKS.splitlines():
            first, next_file, kind, cases = line.split()
            for term in cases.split(","):
                name, _, follow = term.partition(">")
                n = len(links)
                for (g, c, en, v), candidates in keyed.items():
                    if name != c or first + ".jsonl" not in candidates:
                        continue
                    target = keyed.get((g, follow or c, en, v), {}).get(next_file + ".jsonl")
                    if target:
                        source = candidates[first + ".jsonl"]
                        pair = frozenset((source.location, target.location))
                        require(pair not in confirmed, "Repeated association")
                        links.append(relation(source, target, kind))
                        confirmed.add(pair)
                require(len(links) > n, "Missing reviewed link: " + term)
    for records in keyed.values():
        for a, b in combinations(records.values(), 2):
            if frozenset((a.location, b.location)) in confirmed:
                continue
            if a.file not in official and b.file in official:
                a, b = b, a
            label = "同名另收"
            if number != "001" and (a.file in official) != (b.file in official):
                label = "正式与附加同名"
            links.append(relation(a, b, label))
    links.sort(key=lambda t: (t[0].profile, t[0].key[0], t[1].profile))
    return links


def linked(links, exceptions, hashes):
    rows = []
    refs = defaultdict(list)
    copies = defaultdict(list)
    for file, sha in hashes.items():
        copies[sha].append(file)
    for i, (first, follow, kind) in enumerate(links, 2):
        for record in (first, follow):
            refs[record.location].append(str(i))
        g, _, en, view = first.key
        row = [kind, g, en, view]
        for e in (first, follow):
            row.extend([e.key[1], e.location, e.profile, e.state, exceptions.get(e.location, "")])
        other = sorted({f for x in (first, follow) for f in copies[hashes[x.file]] if f != x.file})
        rows.append([*row, other, "是" if first.row == follow.row else "否"])
    return rows, refs


def counts(groups):
    measured = defaultdict(Counter)
    for e in groups:
        measured[e.key][e.state] += 1
    outcomes = Counter(e.state for e in groups)
    signals = Counter()
    for item in measured.values():
        signals["重复"] += sum(item.values()) > 1
        signals["均过" if len(item) == 1 and "通过" in item else "混合" if "通过" in item else "均未过"] += 1
    return [
        len(groups),
        *(outcomes[v] for v in STATES),
        len(measured),
        *(signals[n] for n in ("重复", "均过", "混合", "均未过")),
    ]


def counters(groups):
    sides = {g: groups[g].state if g in groups else None for g in ORDER}
    return {p: result(sides[p[0]], sides[p[1]]) for p in PAIRS}


def totals(rows):
    both = sum(rows[k] for k in OUTCOMES[:4])
    either = both - rows[OUTCOMES[0]]
    held = rows.total() - rows[OUTCOMES[-1]]
    require(held >= both >= either >= 0, "Contradictory pair counts")
    return [rows.total(), held, both, either, *(rows[k] for k in OUTCOMES)]


def details(exceptions, review, links, positions, scope):
    rows = []
    for e in exceptions:
        group, case, engine, view = e.key
        role = "正式" if e.file in scope else "附加" if scope else "001"
        checks = e.row["checks"]
        extra = review.get(e.location, ["", "", "未按本批逐项判定", "仅本批观察"])
        rows.append(
            [
                group,
                e.location,
                e.profile,
                positions[e.profile],
                role,
                case,
                engine,
                view,
                e.state,
                e.row["exit"],
                e.row["failure"],
                e.row.get("line", ""),
                len(checks),
                checks[-1] if checks else "",
                *extra,
                links.get(e.location, []),
                e.row.get("browser", ""),
                "是" if e.row["assets"] else "否",
                "是" if e.row["failure"] in checks else "否",
            ]
        )
    return rows


def tables(number, profiles, entries, by_row, context, hashes, scope):
    exceptions = sorted(
        (e for e in entries.values() if e.state != "通过"), key=lambda e: (e.key[0], e.profile)
    )
    indices = {e.location: str(i) for i, e in enumerate(exceptions, 2)}
    links, refs = linked(associations(number, entries, scope), indices, hashes)
    positions = {}
    tables = {}
    pair_counts = []
    group_counts = []
    head = (
        "profiles行 来源 场景 内核 视口 范围 已测组 "
        + " ".join(f"{g}行 {g}结果 {g}异常行 {g}关联行" for g in ORDER)
        + " "
        + " ".join(PAIRS)
    )
    for lane, name in zip(SCOPES, ("clients", "cases"), strict=True):
        rows = []
        blocks = defaultdict(list)
        for line, profile in enumerate(profiles, 2):
            if (profile["场景"] == "clients") != (lane == "先导"):
                continue
            current = by_row[line]
            result = counters(current)
            tier = "正式" if profile["来源"] in scope else "附加" if scope else "001"
            positions[line] = name + ".tsv:" + str(len(rows) + 2)
            row = [
                line,
                profile["来源"],
                profile["场景"],
                profile["内核"],
                profile["视口"],
                tier,
                profile["已测组"],
            ]
            for g in ORDER:
                e = current.get(g)
                row.extend(
                    [e.line, e.state, indices.get(e.location, ""), refs.get(e.location, [])]
                    if e
                    else [""] * 4
                )
            rows.append([*row, *result.values()])
            for label in ("全部", "四组齐全" if len(current) == 4 else "缺组"):
                blocks[label].append((current, result))
            if scope:
                blocks[tier].append((current, result))
        if rows:
            tables[name] = (head, rows)
        for block, values in blocks.items():
            for pair in PAIRS:
                counts_by_pair = Counter(row[pair] for _, row in values)
                pair_counts.append([lane, block, pair, *totals(counts_by_pair)])
            for g in ORDER:
                population = [by_group[g] for by_group, _ in values if g in by_group]
                group_counts.append([lane, block, g, *counts(population)])
    tables["pairs"] = ("类别 范围 配对 全部 至少一侧 双侧 双侧有未通过 " + " ".join(OUTCOMES), pair_counts)
    tables["groups"] = (
        "类别 范围 组别 记录 "
        + " ".join(STATES)
        + " 同名输入种数 重复种数 记录均通过 两种结果并存 记录均未通过",
        group_counts,
    )
    if links:
        tables["links"] = (
            "关系 组 内核 视口 场景一 原行一 profiles行一 结果一 异常行一 场景二 原行二 profiles行二 结果二 异常行二 同摘要其他文件 两行公开字段相同",
            links,
        )
    if exceptions:
        tables["exceptions"] = (
            "组 原行 profiles行 对照行 范围 场景 内核 视口 结果 退出 标签 脚本行 已达数 末个已达 问题范围 定位 引用方式 判定边界 关联行 浏览器版本 资源已核 标签已达",
            details(exceptions, context, refs, positions, scope),
        )
    return tables


def check_counts(data, parent):
    """Each original row is counted once per side and three times across its pairings."""
    for lane in SCOPES:
        actual = {g: summary[lane] for g, summary in parent["results"].items() if lane in summary}
        expected_rows = sum(parent["profiles"].get(lane, {}).values())
        totals = {r[2]: r[3:] for r in data["groups"][1] if r[:2] == [lane, "全部"]}
        for g, counts in actual.items():
            require(
                totals[g][:6] == [sum(counts.values()), *(counts.get(k, 0) for k in STATES)],
                "Lost grouped results",
            )
        matched = 0
        for row in data["pairs"][1]:
            if row[:2] != [lane, "全部"]:
                continue
            n, held, both, either, *states = row[3:]
            require(
                n == expected_rows == sum(states) and held + states[-1] == n and either + states[0] == both,
                "Lost pair rows",
            )
            left, right = row[2]
            for side, good, bad in ((left, (0, 2, 4), (1, 3, 5)), (right, (0, 1, 6), (2, 3, 7))):
                cases = actual.get(side, {})
                passed = cases.get("通过", 0)
                require(
                    sum(states[i] for i in good) == passed
                    and sum(states[i] for i in bad) == sum(cases.values()) - passed,
                    "Pair results disagree with the observed side",
                )
            matched += held + both
        require(matched == 3 * sum(sum(d.values()) for d in actual.values()), "Lost a measured side")


def build(number, draft=False):
    matrix, source, files, profiles, paths, scope, missing = sources(number, draft)
    records, index = entries(matrix, files, profiles)
    explanations = {}
    if number == "001":
        explanations = labels(records, index_issues(paths))
        for key in ("docs/issues/INT-048.md", "docs/acceptance/001/browser-gaps.md"):
            paths.append(ROOT / key)
    data = tables(number, profiles, records, index, explanations, source["inputs"], scope)
    check_counts(data, source)
    copies = defaultdict(list)
    for name, checksum in source["inputs"].items():
        if name.endswith(".jsonl"):
            copies[checksum].append(name)
    files = {str(f.relative_to(ROOT)): digest(f) for f in paths}
    require(
        all(files["docs/acceptance/" + number + "/" + name] == sha for name, sha in source["inputs"].items()),
        "Receipt changed during review",
    )
    result = dict(
        number=number,
        batch=matrix["batch"],
        sources=source["pins"],
        groups={k: v["run"] for k, v in matrix["groups"].items()},
        draft=draft,
        missing=missing,
        inputs=files,
        uniqueRawPointers=len(records),
        profiles=len(profiles),
        identicalFiles={sha: sorted(v) for sha, v in copies.items() if len(v) > 1},
        relationTypes=Counter(r[0] for r in data.get("links", ("", []))[1]),
        failedByGroup={
            g: Counter(row[14] or "未分派" for row in data.get("exceptions", ("", []))[1] if row[0] == g)
            for g in ORDER
        },
    )
    return data, result


def plain(value):
    if isinstance(value, list):
        return value
    return str(value)


def report(number, dest, draft=False):
    require(number in ("001", "007", "010"), "Unsupported matrix")
    require(not dest.exists() and not dest.is_symlink(), "Output already exists")
    require(not draft or not dest.resolve().is_relative_to(ROOT), "Keep drafts outside the repository")
    tables, summary = build(number, draft)
    dest.mkdir(mode=0o700)
    hashes = {}
    for name, (header, rows) in tables.items():
        path = dest / (name + ".tsv")
        table(path, header, [[plain(v) for v in row] for row in rows])
        hashes[path.name] = dict(rows=len(rows), sha256=digest(path))
    summary["tables"] = hashes
    (dest / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    print(
        number,
        summary["uniqueRawPointers"],
        "observations",
        summary["profiles"],
        "profiles",
        len(summary["missing"]),
        "missing",
    )
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("number", choices=("001", "007", "010"))
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--draft", action="store_true", help="Allow missing full suites for external review only"
    )
    args = cli.parse_args()
    report(args.number, args.output, args.draft)
