"""Reconcile the new checklist against the inventory on the merge's first parent."""

from collections import Counter, defaultdict
from functools import cache
import json

from catalog import DOMAINS, FIELDS, PREFIX, source
from common import BASE, DOC, ROOT, files, git, read, require
from diff import INVENTORY, continuity, git as git_bytes, id_diff, previous_rows
from ledger import group, table
from tables import csv_bytes

COMMIT_HEAD = ["提交", "类别", "摘要", "变化", "主要功能编号", "范围和限制", "完整提交"]
CHANGE_HEAD = [
    "路径",
    "状态",
    "分组",
    "主要功能编号",
    "文件变化",
    "审查结论及边界",
    "关联提交",
    "旧 Git blob",
    "新 Git blob",
]
DELTA_HEAD = [
    "编号",
    "变化类别",
    "功能名",
    "原 Rust 状态",
    "现 Rust 状态",
    "变动字段",
    "原流程",
    "现流程",
    "原验收条件",
    "现验收条件",
    "当前 Rust 判断",
    "编号连续性复核",
]
SUPPORT_HEAD = ["路径", "分类", "归类理由", "Git blob"]
CATEGORIES = ("新增", "Rust 判定变化", "行为或验收修订", "实现或评审修订", "依据变化", "仅行号变化")
SHEETS = {"backend": "后端及契约", "frontend": "前端及构建", "tests": "测试及探针", "docs": "文档及配图"}


def support_files(main, branch):
    """Keep every blob visible without recursively scanning the previous release of this report."""
    for p in sorted(branch.keys() - main.keys()):
        if not p.startswith(INVENTORY):
            continue
        if p.startswith("scripts/"):
            kind, why = "盘点工具", "构建或核查清单使用，不随 Rust 服务运行"
        elif p.endswith((".psv", ".json")) and not p.endswith("stats.json"):
            kind, why = "历史清单数据", "上版人工底稿或固定证据，保留用于增量复核"
        else:
            kind, why = "历史清单与说明", "前次清单及说明，不再次提取为产品功能"
        yield [p, kind, why, branch[p]]


def old_reviews(previous):
    data = {}
    for domain in DOMAINS:
        name = f"docs/feature-inventory/comparison/reviews/{domain}.psv"
        for line in git("show", f"{previous}:{name}").splitlines():
            key, *fields = line.split("|")
            require(key not in data and len(fields) == 6, f"旧评审重复或缺列 {key}")
            data[key] = fields
    return data


@cache
def old_files(sha):
    return files(sha)


@cache
def old_source(oid):
    return git_bytes(ROOT, "cat-file", "blob", oid).decode().splitlines()


def evidence_text(rows, old_base=None):
    for column, prefix in PREFIX.items():
        for ref in rows[column].split(";"):
            if ref == "-":
                continue
            name, num = ref.rsplit(":", 1)
            path = name[1:] if name.startswith("^") else prefix + name
            if old_base:
                # Test references may point to the Rust-only browser and SSH fixtures.
                oid = old_files(old_base["main"]).get(path) or old_files(old_base["rust"])[path]
                content = old_source(oid)
            else:
                content = source(path)
            yield column, path, content[int(num) - 1]


def feature_delta(report, previous, old_base):
    old = previous_rows(ROOT, previous)
    reviews = old_reviews(previous)
    checks = continuity(DOC, BASE)
    diff = id_diff(old, report.by_id, checks)
    require(
        not diff["blocked"] and checks.keys() == diff["reviewed"].keys(),
        "编号缺失、复核过期或存在未核实的编号变化",
    )
    require(old.keys() == reviews.keys(), "旧基线评审编号不完整")
    for key, new in report.by_id.items():
        before = old.get(key)
        here = report.comparison.reviews[key]
        now = [
            here.action,
            here.relation,
            ",".join(here.refs) or "-",
            here.assessment,
            here.proposal,
            here.test,
        ]
        revised = reviews.get(key) != now
        if before == new and not revised:
            continue
        if before is None:
            category = CATEGORIES[0]
            fields = "新增功能与评审"
            before = [""] * len(FIELDS)
        else:
            changed = {i for i in range(1, len(FIELDS)) if new[i] != before[i]}
            names = [FIELDS[i] for i in sorted(changed)]
            if revised:
                names.append("方案评审")
            fields = "、".join(names)
            if 9 in changed:
                category = CATEGORIES[1]
            elif changed & {1, 2, 3, 6, 7, 8, 13}:
                category = CATEGORIES[2]
            elif 11 in changed or revised:
                category = CATEGORIES[3]
            elif list(evidence_text(before, old_base)) != list(evidence_text(new)):
                category = CATEGORIES[4]
            else:
                category = CATEGORIES[5]
        yield [
            key,
            category,
            new[1],
            before[9],
            new[9],
            fields,
            before[2] if before[2] != new[2] else "",
            new[2],
            before[13] if before[13] != new[13] else "",
            new[13],
            new[11],
            diff["reviewed"].get(key, ""),
        ]


class Upgrade:
    def __init__(self, report):
        self.key = BASE["main"][:8]
        folder = f"updates/{self.key}"
        parents = git("show", "-s", "--format=%P", BASE["rust"]).split()
        require(
            len(parents) == 2 and parents[1] == BASE["main"],
            "请核对合并方向，第一父提交应为原后端，第二父提交应为主线",
        )
        parent = parents[0]
        old_base = json.loads(git("show", f"{parent}:docs/feature-inventory/baseline.json"))
        old = old_base["main"]
        require(
            old == report.proof.results["portableUpgrade"]["previousCommit"], "上轮基线与旧资源验证不一致"
        )
        main, branch, prior = files(BASE["main"]), files(BASE["rust"]), files(old)
        self.support = list(support_files(main, branch))
        require(
            set(report.ledger.files) == branch.keys() - {r[0] for r in self.support}, "分支文件统计不闭合"
        )
        self.commits = []
        touched = defaultdict(list)
        history = git("rev-list", "--reverse", "--topo-order", old + ".." + BASE["main"]).splitlines()
        for sha, row in zip(history, table(f"{folder}/commits.psv", 6), strict=True):
            group(row[4], report.by_id.keys())
            require(row[0] == sha[:8], f"提交顺序或摘要缺失 {sha}")
            self.commits.append([*row, sha])
            for p in git("diff", "--name-only", "--no-renames", sha + "^1", sha).splitlines():
                touched[p].append(row[0])
        entries = {}
        for sheet, label in SHEETS.items():
            for path, refs, change, note in table(f"{folder}/{sheet}.psv", 4):
                group(refs, report.by_id.keys())
                require(
                    path not in entries and len(change) > 5 and len(note) > 5,
                    f"逐文件审核重复或说明不完整 {path}",
                )
                flag = "新增" if path not in prior else "删除" if path not in main else "修改"
                entries[path] = [
                    path,
                    flag,
                    label,
                    refs,
                    change,
                    note,
                    ",".join(touched[path]),
                    prior.get(path, ""),
                    main.get(path, ""),
                ]
        changed = {p for p in main.keys() | prior.keys() if main.get(p) != prior.get(p)}
        require(changed == entries.keys(), f"文件差异与审核表不符 {changed ^ entries.keys()}")
        require(all(entries[p][6] for p in entries), "变动文件未关联提交")
        self.changes = [entries[p] for p in sorted(entries)]
        self.delta = list(feature_delta(report, parent, old_base))
        counts = Counter(row[1] for row in self.delta)
        self.stats = {
            "previousMain": old,
            "previousInventory": parent,
            "previousRust": old_base["rust"],
            "commits": len(history),
            "files": dict(Counter(r[1] for r in self.changes)),
            "groups": dict(Counter(r[2] for r in self.changes)),
            "categories": {key: counts[key] for key in CATEGORIES},
            "unchanged": len(report.rows) - len(self.delta),
            "support": len(self.support),
            "reviews": sum(bool(r[11]) for r in self.delta),
            "newStatus": dict(Counter(r[4] for r in self.delta if r[1] == "新增")),
        }
        article = read(DOC / f"{folder}.md")
        require(all(f"`{sha[:8]}`" in article for sha in history), "未在增量说明中逐一核对提交")

    def artifacts(self):
        for suffix, head, rows in (
            ("commits", COMMIT_HEAD, self.commits),
            ("files", CHANGE_HEAD, self.changes),
            ("features", DELTA_HEAD, self.delta),
        ):
            yield f"updates/{self.key}-{suffix}.csv", csv_bytes(head, rows)
        yield "support-files.csv", csv_bytes(SUPPORT_HEAD, self.support)
