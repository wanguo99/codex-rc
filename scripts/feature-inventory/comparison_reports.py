"""Offline review payload, two spreadsheet views and per-domain GitHub reading pages."""

from collections import Counter
from dataclasses import asdict
import json
import re

from catalog import DOMAINS, STATUS
from common import BASE, require
from comparison import ACTIONS, RELATIONS
from reports import md_table
from tables import csv_bytes, feature_rows, value

REVIEW_HEAD = [
    "编号",
    "功能域",
    "功能名",
    "Rust 状态",
    "迁移次序",
    "建议",
    "对照关系",
    "参考项目",
    "证据编号",
    "现有取舍",
    "推荐方案",
    "建议验证（未执行）",
    "参考做法与适用边界",
    "外部源码固定链接",
    "主线行为",
    "Rust 实现与差距",
    "前端定位",
    "主线后端及工具定位",
    "Rust 定位",
    "现有测试定位",
    "原验收条件",
]
SOURCE_HEAD = [
    "证据编号",
    "项目",
    "仓库",
    "固定提交",
    "主题",
    "源码事实",
    "适用边界",
    "相对路径与行段",
    "外部源码固定链接",
    "关联功能数",
    "关联编号",
]


def review_cell(v):
    if not isinstance(v, tuple):
        return value(v)
    # Only programmatically constructed links receive this treatment. The SHA and
    # surrounding path segments can otherwise trip the long-secret check.
    combined = "; ".join(v)
    require(len(combined) < 32767, "引用过长")
    for url in v:
        require(
            re.fullmatch(
                r"https://github\.com/[\w.-]+/[\w.-]+/blob/[a-f0-9]{40}/[\w/@%+.-]+#L[0-9]+-L[0-9]+", url
            ),
            "外链格式无效",
        )
        value(re.sub(r"/blob/[0-9a-f]{40}/", "/blob/#/", url))
    return combined


def recommendation_rows(r):
    c = r.comparison
    for row in feature_rows(r):
        key, name, title = row[:3]
        review = c.reviews[key]
        facts = []
        links = []
        for ref in review.refs:
            item = c.sources[ref]
            facts.append(f"{ref} {c.projects[item.project].name} · {item.title}｜{item.fact}｜{item.scope}")
            links.extend(c.urls(ref))
        yield [
            key,
            name,
            title,
            row[10],
            r.meta[key][3],
            review.action,
            review.relation,
            "、".join(c.projects[k].name for k in c.related[key]),
            ",".join(review.refs),
            review.assessment,
            review.proposal,
            review.test,
            " / ".join(facts),
            tuple(links),
            row[3],
            row[12],
            row[5],
            row[6],
            row[11],
            row[13],
            row[14],
        ]


def evidence_rows(c):
    for key, src in c.sources.items():
        p = c.projects[src.project]
        yield [
            key,
            p.name,
            p.repo,
            p.sha,
            src.title,
            src.fact,
            src.scope,
            "; ".join(map(str, src.spans)),
            tuple(c.urls(key)),
            len(c.uses[key]),
            ",".join(c.uses[key]),
        ]


def payload(c):
    return dict(
        head=REVIEW_HEAD,
        actions=ACTIONS,
        relations=RELATIONS,
        projects={k: asdict(p) for k, p in c.projects.items()},
        sources={
            key: {**asdict(item), "spans": [str(s) for s in item.spans]} for key, item in c.sources.items()
        },
        reviews={key: asdict(review) for key, review in c.reviews.items()},
        focus=c.focus,
        examples=c.examples,
    )


def counts(c, keys):
    return {label: sum(c.reviews[k].action == label for k in keys) for label in ACTIONS}


def statistics(c):
    return {
        "baseline": {key: BASE[key] for key in ("main", "rust")},
        "features": len(c.features),
        "actions": counts(c, c.features),
        "relations": {k: sum(v.relation == k for v in c.reviews.values()) for k in RELATIONS},
        "sources": len(c.sources),
        "spans": c.total_spans,
        "distinctSpans": sum(len(locations) for files in c.wanted.values() for locations in files.values()),
        "files": sum(len(used) for used in c.wanted.values()),
        "focusTopics": len(c.focus),
        "focusFeatures": len({key for item in c.focus for key in item["ids"]}),
        "projects": {
            key: dict(
                asdict(p),
                features=sum(key in aliases for aliases in c.related.values()),
                facts=sum(src.project == key for src in c.sources.values()),
                files=len(c.wanted[key]),
                spans=sum(len(src.spans) for src in c.sources.values() if src.project == key),
            )
            for key, p in c.projects.items()
        },
        "domains": {domain: counts(c, [k for k in c.features if k[:3] == domain]) for domain in DOMAINS},
        "byStatus": {
            status: counts(c, [k for k, v in c.features.items() if v[9] == status])
            for status in STATUS
            if any(row[9] == status for row in c.features.values())
        },
    }


def safe(text):
    # These are human descriptions and code identifiers, never user-authored markup.
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("[", r"\[")
        .replace("]", r"\]")
        .replace("*", r"\*")
        .replace("`", r"\`")
    )


def details_link(key):
    return f"[{key}](by-domain/{key[:3]}.md#{key.lower()})"


def section_links(c, ref, title=False):
    src = c.sources[ref]
    name = c.projects[src.project].name
    label = f"{name} · {src.title}" if title else name + " " + ref
    return " ".join(f"[{label if ix == 1 else ix}]({url})" for ix, url in enumerate(c.urls(ref), 1))


def as_sentence(s):
    return safe(s) if s.endswith(("。", "！", "？")) else safe(s) + "。"


def domain_markdown(r, domain):
    c = r.comparison
    keys = [k for k in c.reviews if k.startswith(domain + "-")]
    totals = Counter(c.reviews[k].action for k in keys)
    values = " · ".join(f"{label} {totals[label]}" for label in ACTIONS if totals[label])
    out = [
        f"# {domain}　{DOMAINS[domain]}",
        f"[返回方案对照](../README.md) · [离线筛选](../../index.html#review?domain={domain}) · [原始清单](../../domains/{domain}.psv) · [逐项评审数据](../reviews/{domain}.psv)",
        f"共 {len(keys)} 项，迁移分组 {r.priority[domain]}。{values}",
        f"固定主线 `{BASE['main'][:8]}`，Rust `{BASE['rust'][:8]}`。实现状态沿用原清单。建议验证是后续用例，文末的参考做法来自固定版本源码。",
    ]
    seen = set()
    for i, key in enumerate(keys, 1):
        row = c.features[key]
        entry = c.reviews[key]
        links = "、".join(f"[{ref}](#{ref.lower()})" for ref in entry.refs) or "按本项目边界独立判断"
        seen.update(entry.refs)
        out.extend(
            [
                f'<a id="{key.lower()}"></a>\n\n### {key}　{safe(row[1])}',
                f"**{entry.action}** · {entry.relation} · Rust {row[9]} · [原清单第 {i} 行](../../domains/{domain}.psv#L{i}) · {links}",
                f"**主线行为**　{as_sentence(row[2])}\n\n**Rust 现状**　{as_sentence(row[11])}",
                f"**取舍**　{as_sentence(entry.assessment)}\n\n**建议**　{as_sentence(entry.proposal)}\n\n**建议验证**　{as_sentence(entry.test)}",
            ]
        )
    if seen:
        out.append("## 参考做法与适用边界")
    for ref in sorted(seen):
        src = c.sources[ref]
        project = c.projects[src.project]
        links = " · ".join(f"[`{span}`]({span.url(project)})" for span in src.spans)
        out.extend(
            [
                f'<a id="{ref.lower()}"></a>\n\n### {ref}　{project.name} · {safe(src.title)}',
                as_sentence(src.fact) + " " + links,
                f"**适用边界**　{as_sentence(src.scope)}",
            ]
        )
    return "\n\n".join(out)


def overview(r, stats):
    c = r.comparison
    how_many = stats["features"]
    own = stats["relations"]["独立"]
    chosen = stats["actions"]
    names = md_table(
        ["建议", "项数", "含义"],
        ([label, chosen[label], explanation] for label, explanation in ACTIONS.items()),
    )
    relation = md_table(
        ["对照关系", "项数", "证据能说明什么"],
        ([label, stats["relations"][label], explanation] for label, explanation in RELATIONS.items()),
    )
    statuses = md_table(
        ["原 Rust 状态", *ACTIONS, "合计"],
        ([status, *row.values(), sum(row.values())] for status, row in stats["byStatus"].items()),
    )
    domain_table = md_table(
        ["逐项阅读", "次序", *ACTIONS, "合计"],
        (
            [
                f"[{domain} · {DOMAINS[domain]}](by-domain/{domain}.md)",
                r.priority[domain],
                *row.values(),
                sum(row.values()),
            ]
            for domain, row in stats["domains"].items()
        ),
    )
    examples = md_table(
        ["已实现但仍建议复核的行为", "建议", "需要确认的事情"],
        (
            [details_link(key) + " " + c.features[key][1], item.action, as_sentence(item.assessment)]
            for key, item in c.reviews.items()
            if c.features[key][9] == "已实现" and item.action != "保留"
        ),
    )
    examples_by_project = md_table(
        ["项目与源码", "具体做法", "用于 RC 时的取舍", "对应功能"],
        (
            [section_links(c, x["ref"]), x["idea"], x["fit"], details_link(x["id"])]
            for x in c.examples.values()
        ),
    )
    projects = md_table(
        ["参考项目与固定版本", "主要对照内容", "关联功能", "证据", "文件", "行段"],
        (
            [
                f"[{p.repo} `{p.sha[:8]}`]({p.url})",
                p.scope,
                info["features"],
                info["facts"],
                info["files"],
                info["spans"],
            ]
            for key, p in c.projects.items()
            for info in [stats["projects"][key]]
        ),
    )
    out = [
        f"""# Codex RC 逐项方案对照

[离线交互清单](../index.html#review) · [逐项建议 CSV](recommendations.csv) · [证据与反查 CSV](evidence.csv) · [统计数据](stats.json) · [原差距报告](../gaps.md)

**建议先让 Rust 对齐现有工作台，在会改变用户任务的地方单独核对原生语义。** 多设备与终端并行是 RC 的关键约束。先确保“谁能看、谁能写、发到了哪一轮、结果能否核对”，再考虑改前端或引入后台任务。当前建议保留共享工作台、官方 App Server 和按所有者独立认证的 SSH 连接。

本次比较以主线 `{BASE["main"][:8]}`、Rust `{BASE["rust"][:8]}` 和下表固定版本为准。{how_many:,} 项逐项评审中，{how_many - own:,} 项引用外部实现，{own} 项独立判断。参考项目中标作“测试”的内容指源码中的用例或断言。本次没有运行这些项目，没有对其性能、兼容性或生产可靠性作实测背书。RC 原先的[验证记录与限制](../crosscheck.md)单独保留。

## 建议先看的四个问题

1. **发送和追加**　已加载不一定允许直接输入。终端先开轮时，原生启动也可能落入正在执行的轮次。先处理 {details_link("F12-005")} 与 {details_link("F12-001")}。[原生能力字段]({c.urls("B040")[0]}) · [活动轮竞争用例]({c.urls("B038")[-1]})
2. **Mac 共享会话**　借用 Gateway 的双用户协作与移除一方主机测试，分别验证 Web 授权和服务账号例外。参见 {details_link("F05-029")} 和 {details_link("F24-107")}。[双账号接入]({c.urls("A052")[0]}) · [移除一方后的连续输出]({c.urls("D106")[-1]})
3. **主线自身的差异**　{details_link("F19-030")} 不能只凭百分比判断额度恢复。{details_link("F18-034")} 应区分保存目标与启动任务。[额度许可字段]({c.urls("B085")[0]}) · [新目标缺省状态]({c.urls("C074")[0]})
4. **原版前端兼容**　{details_link("F21-030")} 和 {details_link("F21-031")} 统一调用的排序方法在 Rust 返回 405。核对 {details_link("F21-128")} 的整组事务、{details_link("F21-129")} 的隐藏位置与 {details_link("F21-133")} 的通知时机。{details_link("F21-001")} 的外观保存仍返回 422，还需兼容完整菜单请求和字段省略。见[主线增量与复现结果](../updates/{BASE["main"][:8]}.md)、[提交后再发布配置]({c.urls("D005")[0]})及[按用户通知]({c.urls("D013")[0]})。
5. **空闲重拟与跨端协作**　{details_link("F18-106")} 需要在最后写入前复查原生事件，{details_link("F18-107")} 仅提交一次目标编辑。{details_link("F18-090")} 的目标统计独立于普通消息和页面计时。针对菜单、目标和回执的跨端用例见 {details_link("F24-107")}。

## 24 个功能域

点击领域即可按原编号逐条查看现有行为、判断、建议、待执行用例与源码出处。`P0–P6` 继承[原迁移顺序](../gaps.md)，仅表示依赖关系，具体风险需逐项评估。每项只计一次，不按条数估工期。GitHub 直接查看下表中的 Markdown，下载单文件 HTML 后可离线组合筛选、查完整路径、导出全部命中行。

{domain_table}

## 如何理解建议

{names}

{relation}

“保留”只针对所述选择，原有缺口仍以功能清单为准。“暂缓”包含首期明确不做的桌面窗口、旧库接管和正式发布等项目。“试验”列出采用条件，不把预期收益写成实测结论。各项目的关联数可重叠，按项目筛选时任一直接引用命中即保留该功能。

{statuses}

{examples}

## 参考项目

{projects}

共 {stats["sources"]} 条证据，引用 {stats["files"]} 个源码文件中的行段 {stats["spans"]} 次。按仓库、提交、路径及行号去重后为 {stats["distinctSpans"]} 个不同区间。点击项目名可查看固定提交。下方的项目链接直达具体代码，同一条证据旁的数字表示补充位置。单项的完整用途、限制与关联编号见[证据表](evidence.csv)。锁定清单只包含定位、对象标识、行数和校验值。重新核验步骤见[维护说明](../AUTHORING.md)。

## 各项目最值得先看的做法

每个项目选一项作为阅读入口。点击项目名查看实际实现或用例，点击编号查看该功能的现状和验证条件。离线页选择项目后，建议计数会随当前条件更新。

{examples_by_project}

## 宿主与目标的验证范围

沿用独立新目录、合成或授权测试账号。首期仅交付 CLI 加原版 Web 工作台。Windows 本机只接入启动 RC 的当前 Windows 用户，Apple Silicon Mac 需要多系统账号和多 Web 账号。普通账号可独立认证后共享原生会话，服务运行账号仅允许指定 Web 所有者。均经 SSH 认证。Intel Mac、桌面安装器、旧库接管与生产切换不计入本期。

下表列出验收任务。Linux 现有隔离与模拟结果只证明其覆盖的路径，其余需要真实宿主记录。不得以静态阅读、交叉编译或容器模拟代替真机结论。

| RC 宿主 | Linux 目标 | Windows 目标 | Apple Silicon Mac 目标 |
| --- | --- | --- | --- |
| Linux | 已有隔离证据，补并发与故障复核 | 验固定代理及标准后台 | 验多账号与分别撤权 |
| Windows | 验 StreamLocal 和路径显示 | 验本机启动用户及固定代理 | 验 Mac 多用户与断线恢复 |
| Apple Silicon Mac | 验授权 Socket 与目录 | 验 npm 和独立 CLI | 验本机多账号、共享及服务账号归属 |

每格都要核对已运行会话发现、状态同步、发送与指定轮次追加、审批与问答、历史手动恢复和受权目录新建。记录实际二进制、工作台摘要、原生命令版本与系统架构。每次退出 RC 后，原终端应仍可操作。未明确授权时不向真实会话发送消息或审批，永久删除只做模拟。

## {stats["focusTopics"]} 个优先核对的跨功能问题

以下选取 {stats["focusFeatures"]} 个不同编号。它们是便于联调的阅读顺序，原来的分期计划和实现状态不变。"""
    ]
    previous = ""
    for i, topic in enumerate(c.focus, 1):
        stage = topic["stage"]
        if stage != previous:
            out.append("### " + stage)
            previous = stage
        refs = " · ".join(section_links(c, ref, True) for ref in topic["refs"])
        keys = " · ".join(map(details_link, topic["ids"]))
        out.extend(
            [
                f"#### {i}. {topic['title']}",
                keys,
                as_sentence(topic["why"]) + " " + refs,
                "**建议**　" + as_sentence(topic["how"]),
                "**验证办法**　" + as_sentence(topic["test"]),
            ]
        )
    return "\n\n".join(out)


def artifacts(r):
    c = r.comparison
    stats = statistics(c)
    yield "comparison/recommendations.csv", csv_bytes(REVIEW_HEAD, recommendation_rows(r), cell=review_cell)
    yield "comparison/evidence.csv", csv_bytes(SOURCE_HEAD, evidence_rows(c), cell=review_cell)
    yield "comparison/stats.json", (json.dumps(stats, ensure_ascii=False, indent=2) + "\n").encode()
    yield "comparison/README.md", (overview(r, stats).rstrip() + "\n").encode()
    for domain in DOMAINS:
        yield f"comparison/by-domain/{domain}.md", (domain_markdown(r, domain).rstrip() + "\n").encode()
