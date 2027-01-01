"""Compare fixed product trees and the last published inventory. No network or branch state."""

from collections import Counter
from functools import lru_cache
import json

import changed_files
from book import TEXT_FIELDS, ranges
from contracts import DOMAINS, TOOLS, lines, require
from pages import esc, text
from snapshot import BASE, git

ORIGIN = "427337c0b49abecf028c422afda2b1af59576fa2"
# The last main commit only records deployment. Tests keep the exact checkout that ran.
UPSTREAM = "6b5d862248131275082fecf044dde9658d6fee20"
PREVIOUS = "3d136291fc6357bcd5a26fa5991c9026b8cdc5d4"
PREFIX = "docs/web-feature-inventory/"
MEANING = TEXT_FIELDS[1:] + ("transport", "requires", "examples", "scope", "boundary")
REFERENCES = ("sources", "checks")


@lru_cache(maxsize=None)
def previous(name):
    raw = git("show", PREVIOUS + ":" + PREFIX + name + ".jsonl")
    rows = [json.loads(line) for line in raw.splitlines()]
    result = {row["id"]: row for row in rows}
    require(len(result) == len(rows), name)
    return result


def compare(entries, api):
    old = previous("entries")
    before = previous("api-index")
    require(len(old) == 6046 and sum(k.startswith("H") for k in before) == 113, "Wrong prior inventory")
    ids = {v["id"] for v in entries}
    require(len(ids) == len(entries) and old.keys() <= ids, "Historical entry missing or duplicated")
    current = {v["id"]: v for v in api}
    require(len(current) == len(api) and before.keys() <= current.keys(), "Missing or duplicate API")
    for k in before:
        require(before[k]["transport"] == current[k]["transport"], ("Reused API number", k))
    require(
        current.keys() - before.keys() == {"H114"}
        and current["H114"]["transport"] == ["PATCH /api/v2/session-order"],
        "Unexpected new operation",
    )
    result = []
    for entry in entries:
        key = entry["id"]
        if key not in old:
            result.append(dict(id=key, kind="new"))
            continue
        prior = old[key]
        changes = {k: prior[k] for k in MEANING if prior[k] != entry[k]}
        refs = [k for k in REFERENCES if prior[k] != entry[k]]
        if changes or refs:
            result.append(dict(id=key, kind="revised" if changes else "refs", before=changes, refs=refs))
    return result


def jump(key):
    return f"[{key}](domains/{key[:3]}.md#{key.lower()})"


def checked_history(upstream):
    history = git("rev-list", "--reverse", ORIGIN + ".." + upstream).decode().splitlines()
    require(history and history[-1] == upstream and BASE in history, "Unexpected commit range")
    previous = BASE
    for revision in history[history.index(BASE) + 1 :]:
        changed = git("diff", "--no-renames", "--name-only", "-z", previous, revision).split(b"\0")
        require(
            changed == [b"docs/usr-local-deployment-handoff.md", b""], ("Product snapshot changed", revision)
        )
        previous = revision
    return history


def commits(index):
    """Require one reviewed row per intervening commit, in Git order."""
    versions = checked_history(UPSTREAM)
    notes = [line.split(" ", 4) for line in lines(TOOLS / "changes.txt")]
    require([r[0] for r in notes] == [ref[:8] for ref in versions], "Unreviewed or reordered commit")
    result = []
    for sha, category, areas, sample, detail in notes:
        keys = [] if sample == "-" else sample.split(",")
        groups = [] if areas == "-" else areas.split(",")
        require(set(groups) <= DOMAINS.keys() and set(keys) <= index.keys() and detail.strip(), sha)
        require(all(k[:3] in groups for k in keys), (sha, keys, groups))
        links = " ".join(jump(k) for k in keys) or "、".join(groups) or "—"
        result.append(f"| `{sha}` | {category} | {esc(detail)} | {links} |")
    return result


def linked_ranges(keys):
    return "、".join("–".join(jump(v) for v in span.split("–")) for span in ranges(keys)) or "—"


def contracts(old, new, events, current_events):
    """Compare the complete documents after removing just the explicitly reviewed changes."""
    require(new["info"]["version"] == "0.0.5" and old["info"]["version"] == "0.0.5-rc.1", "Wrong versions")
    changes = {
        key for key in events.keys() | current_events.keys() if events.get(key) != current_events.get(key)
    }
    require(changes == {"x-mutes"}, ("Unexpected event change", changes))
    require(set(new["paths"]["/api/v2/session-order"]) == {"patch"}, "Unexpected order methods")
    clean = {**new, "info": {**new["info"], "version": old["info"]["version"]}}
    clean["paths"] = {key: spec for key, spec in new["paths"].items() if key != "/api/v2/session-order"}
    schemas = dict(new["components"]["schemas"])
    for name in ("SessionOrderWrite", "SessionOrderTarget"):
        require(name in schemas, name)
        del schemas[name]
    for name, additions in {
        "PreferenceView": {"manualRanks"},
        "GoalBody": {"replaceIfIdle"},
        "PersonalSettings": {"sessionMenuActions", "sessionMenuOrder"},
    }.items():
        fields = schemas[name]["properties"]
        require(additions <= fields.keys(), name)
        schemas[name] = {
            **schemas[name],
            "properties": {k: v for k, v in fields.items() if k not in additions},
        }
    clean["components"] = {**new["components"], "schemas": schemas}
    require(clean == old, "Unreviewed changes in the HTTP contract")


def contract_page():
    def source(key, path):
        return json.loads(git("show", key + ":docs/" + path + "-v2.json"))

    contracts(source(ORIGIN, "api"), source(BASE, "api"), source(ORIGIN, "events"), source(BASE, "events"))
    return [
        "## 接口变化",
        "",
        "对照 [HTTP 契约](../api-v2.json) 和 [事件契约](../events-v2.json)。"
        "HTTP 版本从 0.0.5-rc.1 更新到 0.0.5，操作从 113 增至 114，模型从 165 增至 167。"
        "去掉下表新增的路径、模型和字段并还原版本后，HTTP 契约与上一版逐项相同。"
        "事件契约只有 `x-mutes` 的说明变化，两条 WebSocket 通道的消息结构相同。",
        "",
        "| 接口 | 变化 | 核对重点 |",
        "|---|---|---|",
        "| [H114](api-mapping.md#h114) | 新增 `PATCH /api/v2/session-order` 和 `SessionOrderWrite`、`SessionOrderTarget` | "
        "提交置顶层及每个参与目标的连接代次、账号范围、修订和位置。所有目标一同成功或拒绝。 |",
        "| [H073](api-mapping.md#h073) · [H074](api-mapping.md#h074) | `PreferenceView.manualRanks` | "
        "服务端返回排名，浏览器提交换位用 H114。置顶变更只清理跨层行的原排名。 |",
        "| [H015](api-mapping.md#h015) · [H016](api-mapping.md#h016) · [E08](api-mapping.md#e08) | "
        "`PersonalSettings.sessionMenuActions`、`sessionMenuOrder` | "
        "常用列表可以清空。全部顺序包含 12 个不重复动作。省略字段保留已存值，通知只带修订。 |",
        "| [H089](api-mapping.md#h089) | `GoalBody.replaceIfIdle` | "
        "在重拟已激活目标时显式传 true。必须是带预期修订和更新时间的编辑，锁内核验空闲。 |",
        "",
    ]


def compare_lines(ledger, api):
    return changed_files.compare(ORIGIN, PREVIOUS, ledger, api, previous("api-index").values())


def page(entries, changes, changes_by_file):
    index = {e["id"]: e for e in entries}
    history = commits(index)
    files = (
        git("diff", "--name-only", "-z", "--no-renames", ORIGIN, UPSTREAM).decode().rstrip("\0").split("\0")
    )
    totals = Counter(row["kind"] for row in changes)
    unchanged = len(index) - len(changes)
    prior = len(index) - totals["new"]
    parts = [
        "# 主线变化与入口核对",
        "",
        "[完整清单](README.md) · [逐项增量](changes.jsonl) · [会话菜单入口](menu.md) · [接口对照](api-mapping.md) · [验证结果](verification.md)",
        "",
        f"主线从 `{ORIGIN}` 更新至 `{UPSTREAM}`，共 {len(history)} 次提交。"
        f"最后一笔只改部署交接文档。实际构建、验证与核销使用产品快照 `{BASE}`。"
        "生成时逐提交校验产品快照之后的文件变化。"
        f"两次快照间共 {len(files)} 条路径不同，其中前端 {sum(s.startswith('frontend/') for s in files)} 条、"
        f"Python 后端目录 {sum(s.startswith('backend/') for s in files)} 条。历史清单取自前端分支 `{PREVIOUS}`。",
        "",
        f"原有 **{prior:,}** 个编号全部保留。新增 **{totals['new']:,}** 个编号，"
        f"修订 **{totals['revised']:,}** 条旧记录，另有 **{totals['refs']:,}** 条只调整定位，"
        f"其余 **{unchanged:,}** 条沿用原内容和定位。合计 **{len(index):,}** 条。",
        "",
        "新增编号含新功能和补拆的既有入口。修订含名称、触发与异常、权限、接口关系或验证边界变化。"
        "只调整定位包括源码行迁移、测试行迁移和增加证据。统计不比较重新采集的 V、Y 测试编号和命中次数。",
        "",
        "## 主要行为",
        "",
        f"- **关闭计划浮窗**　{jump('W19-701')} 桌面点回复、{jump('W19-716')} 手机轻点消息区空白先关闭计划。"
        f"{jump('W19-751')} 同时有前置待办时保留提示，{jump('W18-954')} 下一次点按可收起提示，"
        f"{jump('W07-052')} 没有待办拦截才切换手机阅读。"
        f"{jump('W19-763')} 关窗可中止发送预检，{jump('W19-764')} 已派发的消息继续按原操作核对。",
        f"- **会话菜单**　{jump('W07-119')} 桌面全部操作默认最多显示四项，常用区不截断。{jump('W10-197')} 手机全屏直接列出适用动作。"
        f"编辑常用区与全部顺序各自保留另一区的配置。{jump('W07-287')} 同区远端冲突保留草稿并禁用保存。"
        "沿用 [H015](api-mapping.md#h015)、[H016](api-mapping.md#h016) 和 [E08](api-mapping.md#e08)。",
        f"- **会话排序**　新增 [H114](api-mapping.md#h114) `PATCH /api/v2/session-order`。"
        f"{jump('W09-199')} 同号行按设备区分。仅在同置顶层重排符合条件的可见行，"
        f"{jump('W09-208')} 保留筛掉的行已有的排名和顺序位置。{jump('W09-209')} 有参与账号使用临时偏好时整次只在本页预览。"
        f"{jump('W09-252')} 已读标记等排序写入成功后再核对账号与回复版本，"
        f"{jump('W09-254')} 和 {jump('W09-255')} 分别核对两端发起和同步。不会向原生会话发送任务。",
        f"- **计划与目标**　{jump('W19-523')} 工作计划和输入区共享模式状态。"
        f"{jump('W19-578')} 空闲目标可提交 `replaceIfIdle`，{jump('W19-571')} 另一端保留过期草稿。"
        f"同时核对 {jump('W19-585')} 目标计时、{jump('W19-608')} 延迟复查、{jump('W19-624')} 分区间返回和 {jump('W19-634')} 根层返回。",
        f"- **手机终端**　{jump('W23-367')} 会话菜单可核对槽位。{jump('W23-397')} 管理按钮显示编号并在无障碍名称中标注。"
        f"{jump('W23-410')} 阅读、命令键与系统输入分开，{jump('W23-649')} 异步粘贴要核对当前输入状态。"
        "独立终端仍须主动打开，消息通道不变。",
        f"- **阅读与状态**　{jump('W12-276')} 翻页失败不靠滚动反复读取同一游标。"
        f"{jump('W16-099')} 图片解码限制到声明的格式。{jump('W22-220')} 更新、网络及恢复状态随主题及窄屏布局变化。"
        f"{jump('W15-096')} 回到会话先等输入框可用再验草稿。",
        "",
        "## 容易混淆的操作",
        "",
        f"- {jump('W09-214')} 拖动时列表发生变化且仍有落点才提示重新拖动，{jump('W09-268')} 移出全部位置再松开不写入。"
        f"{jump('W09-243')} 一次请求最多 128 个目标、2,000 行。{jump('W09-244')} 已保存的排名与旧顺序还要分别核对容量。",
        f"- {jump('W19-552')} 重拟时裁剪新稿后再与原文比对。{jump('W19-699')} 原目标带首尾空白时，仅去掉空白也可能允许确认。"
        f"{jump('W19-700')} 静默补读成功后仍可能显示此前的错误提示。",
        f"- {jump('W23-671')} 手机用管理按钮收起面板会让在途恢复失效。{jump('W23-672')} 只点显示区收起时，"
        f"条件仍满足则继续此前的恢复。{jump('W23-674')} 从只读快照返回后才显示已展开的管理区。",
        "",
        "下方提供[按功能域核对](#按功能域核对)、[从改动行反查](#从改动行反查)和[关联的 Python 变化](#python-改动与工作台的关系)。",
        "",
        *contract_page(),
        "## 逐提交对照",
        "",
        "最后一列给出代表入口，记录、打包与部署提交只说明影响。整域编号和精确差分见下表。",
        "",
        "| 提交 | 类别 | 对工作台的影响 | 入口或相关域 |",
        "|---|---|---|---|",
        *history,
        "",
        "## 按功能域核对",
        "",
        "| 功能域 | 旧版 | 新增编号 | 内容修订 | 仅定位变化 | 现版 | 新编号范围 |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for area, title in DOMAINS.items():
        subset = [r for r in changes if r["id"].startswith(area + "-")]
        counts = Counter(r["kind"] for r in subset)
        n = sum(key.startswith(area + "-") for key in index)
        added = linked_ranges([v["id"] for v in subset if v["kind"] == "new"])
        parts.append(
            f"| [{area} {title}](domains/{area}.md) | {n - counts['new']} | {counts['new']} | "
            f"{counts['revised']} | {counts['refs']} | {n} | {added} |"
        )
    parts += [
        "",
        "## 追溯旧编号",
        "",
        "下面保留内容修订的原编号。点击连续区间任一端可到清单原位。"
        "`changes.jsonl` 的 `id` 与 `entries.jsonl` 一一关联，`before` 记录有修改的旧字段，"
        "`refs` 列出发生变动的源码或测试引用字段。`new` 为新编号，`revised` 为修订，`refs` 为仅定位变化。"
        "本表不会把新增的键盘入口、兼容性检查或测试拆分重复计为独立的主线产品改动。",
        "",
    ]
    for area, title in DOMAINS.items():
        affected = [v["id"] for v in changes if v["kind"] == "revised" and v["id"].startswith(area + "-")]
        if affected:
            parts += [f"- **{area} {title}**　{linked_ranges(affected)}"]
    parts += [
        "",
        "在仓库根目录用 `git diff --stat " + ORIGIN[:8] + " " + UPSTREAM[:8] + "` 可核对树差异。"
        "生成与校验增量时需保留上述 Git 对象和中间主线历史。阅读 Markdown、离线版与查询已生成的清单无需 Git。",
    ]
    parts += changed_files.page(changes_by_file)
    return text(parts)
