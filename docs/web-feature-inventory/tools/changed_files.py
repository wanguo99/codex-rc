"""Trace the two sides of every edited Web line back to its original inventory."""

from collections import defaultdict
import json
import re

from contracts import TOOLS, lines, require
from ledger import CATEGORIES
from pages import esc
from snapshot import BASE, git


def spans(path, patch, before, after):
    """Half-open slices internally, inclusive original coordinates for readers."""
    cursors = [0, 0]
    rows = []
    for match in re.finditer(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", patch, re.M):
        slices = []
        for side, source in enumerate((before, after)):
            n = int(match[2 * side + 2] or b"1")
            start = int(match[2 * side + 1]) - int(n != 0)
            require(cursors[side] <= start <= start + n <= len(source), ("Invalid edit", path))
            slices.append((start, start + n))
        (a, b), (x, y) = slices
        require(before[cursors[0] : a] == after[cursors[1] : x], ("Gap in diff", path))
        rows.append((a, b, x, y))
        cursors = [b, y]
    require(rows and before[cursors[0] :] == after[cursors[1] :], ("Unaccounted lines", path))
    return rows


def owners(ledger, api, files):
    table = defaultdict(list)
    info = {}
    for row in ledger:
        path = row["file"]
        if path not in files:
            continue
        if row["record"] == "file":
            info[path] = row
        if row["record"] == "remove":
            table[path].append((row["start"], row["end"], row["group"], row.get("refs", [])))
    for item in api:
        for addr in item["python"] + item.get("sharedPython", []):
            path, coord = addr.split(":")
            if path in files:
                start, _, end = coord.partition("-")
                table[path].append((int(start), int(end or start), None, [item["id"]]))
    return info, table


def location(start, stop, ranges, frontend):
    if start == stop:
        return None
    covered = set()
    labels = set()
    refs = set()
    for a, b, group, keys in ranges:
        if b <= start or a > stop:
            continue
        if group is not None:
            labels.add(group)
        refs.update(keys)
        covered.update(range(max(start + 1, a), min(stop, b) + 1))
    if frontend:
        require(labels and len(covered) == stop - start, ("Edited segment without ownership", start, stop))
    return dict(start=start + 1, end=stop, groups=sorted(labels), refs=sorted(refs))


def compare(origin, previous, ledger, api, earlier_api):
    flags = [
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--no-color",
        "--no-indent-heuristic",
        "--diff-algorithm=myers",
        "--inter-hunk-context=0",
    ]
    target = [origin, BASE, "--", "frontend/", "backend/codex_rc/"]
    patch = git("diff", *flags, "--src-prefix=a/", "--dst-prefix=b/", "--unified=0", *target)
    parts = re.split(rb"^diff --git a/(\S+) b/\1\n", patch, flags=re.M)
    require(not parts[0] and len(parts) > 1, "Unrecognized changed paths")
    patches = {path.decode(): body for path, body in zip(parts[1::2], parts[2::2], strict=True)}
    stats = {}
    for row in git("diff", *flags, "--numstat", *target).decode().splitlines():
        plus, minus, path = row.split("\t")
        stats[path] = (int(plus), int(minus))
    require(patches.keys() == stats.keys(), "Missing difference or duplicate path")
    old = git("show", previous + ":docs/web-feature-inventory/source-ledger.jsonl")
    before, prior = owners((json.loads(raw) for raw in old.splitlines()), earlier_api, stats)
    after, current = owners(ledger, api, stats)
    backend = {}
    for row in lines(TOOLS / "changed-python.txt"):
        name, reason = row.split(" ", 1)
        require("backend/codex_rc/" + name not in backend and len(reason) > 10, row)
        backend["backend/codex_rc/" + name] = reason
    result = []
    for path in sorted(stats):
        front = path.startswith("frontend/")
        moved = []
        if front:
            kind = (after.get(path) or before[path])["kind"]
            note = CATEGORIES[kind]
        else:
            kind = "python"
            require(path in backend, ("Unreviewed Python change", path))
            note = backend.pop(path)
        trees = []
        hashes = []
        for base, source in [(origin, before), (BASE, after)]:
            blob = git("ls-tree", base, "--", path).split()
            oid = blob[2].decode() if blob else None
            if front:
                require(oid == source.get(path, {}).get("blob"), ("Wrong snapshot", path))
            hashes.append(oid)
            trees.append(git("cat-file", "blob", oid).splitlines(keepends=True) if oid else [])
        changes = spans(path, patches[path], *trees)
        added, removed = stats[path]
        require(
            added == sum(y - x for _, _, x, y in changes) and removed == sum(b - a for a, b, _, _ in changes),
            path,
        )
        for a, b, x, y in changes:
            moved.append(
                dict(old=location(a, b, prior[path], front), new=location(x, y, current[path], front))
            )
        result.append(
            dict(
                file=path,
                kind=kind,
                reason=note,
                oldBlob=hashes[0],
                newBlob=hashes[1],
                removed=removed,
                added=added,
                hunks=moved,
            )
        )
    require(not backend, ("Obsolete Python notes", sorted(backend)))
    return result


def refs(file, side):
    return {k for h in file["hunks"] if h[side] for k in h[side]["refs"]}


def page(files):
    frontend = [row for row in files if row["kind"] != "python"]
    backend = [row for row in files if row["kind"] == "python"]
    content = [
        "",
        "## 从改动行反查",
        "",
        f"[两版源码行对照](changed-files.jsonl)记录 {len(frontend)} 个前端文件和 {len(backend)} 个 Python 文件的 {sum(len(row['hunks']) for row in files):,} 段变化。"
        "用两个 Git blob 核对改动前后的未变区间，再逐文件比对增加与删除的总行数。"
        "`old`、`new` 均按各自快照从 1 起算，含首尾行，空侧表示插入或移除。",
        "",
        "前端 `groups` 是各版 [source-ledger.jsonl](source-ledger.jsonl) 的职责段首行，"
        "`refs` 是与改动行直接相交的入口编号。旧侧对应上版核销表。测试文件按清单引用的检查区间相交，含触发、等待和断言行。"
        "同一行可服务多项操作。空集合表示应查看共享职责段、测试包装说明或非运行文件分类。"
        "行相交不能单独证明行为改变。",
        "",
        "| 前端文件 | 分类 | 增行 | 减行 | 旧侧涉及编号数 | 新侧涉及编号数 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in frontend:
        file = row["file"].removeprefix("frontend/")
        content.append(
            f"| `{file}` | {row['reason']} | {row['added']} | {row['removed']} | "
            f"{len(refs(row, 'old'))} | {len(refs(row, 'new'))} |"
        )
    content += [
        "",
        "## Python 改动与工作台的关系",
        "",
        "Python 的 `refs` 是 [接口实现](api-mapping.md)中直接或共用的服务端源码区间与变动行的交集。"
        "表内说明另行区分间接影响、构建运维与接口变化。CLI 及服务内部能力不另编 Web 入口。",
        "",
        "| 文件（相对 `backend/codex_rc/`） | 影响 | 新侧相交的接口 |",
        "|---|---|---|",
    ]
    for row in backend:
        file = row["file"].removeprefix("backend/codex_rc/")
        keys = sorted(refs(row, "new"))
        codes = " ".join(f"[{c}](api-mapping.md#{c.lower()})" for c in keys) or "—"
        content.append(f"| `{file}` | {esc(row['reason'])} | {codes} |")
    return content
