"""Reconcile the current Rust queue or replay the P6-10 and BASE audits from Git."""

import argparse
from collections import Counter, defaultdict
from functools import cache, partial
from graphlib import TopologicalSorter
import json
from pathlib import Path
import re
import subprocess
import sys

if __package__:
    from .rust_baseline import BACKEND, INITIAL, INITIAL_REVIEW, LEGACY, LEGACY_PRODUCT, MAIN
    from .rust_baseline import INITIAL_MERGE, REFRESH, REFRESH_MERGE, RULES_MERGE, RULES_PARENT
    from .rust_baseline import LATEST, LATEST_MERGE, LATEST_PARENT, MAIN_MERGE, MAIN_PARENT, RULES
else:
    from rust_baseline import BACKEND, INITIAL, INITIAL_REVIEW, LEGACY, LEGACY_PRODUCT, MAIN
    from rust_baseline import INITIAL_MERGE, REFRESH, REFRESH_MERGE, RULES_MERGE, RULES_PARENT
    from rust_baseline import LATEST, LATEST_MERGE, LATEST_PARENT, MAIN_MERGE, MAIN_PARENT, RULES


ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "docs/product-inventory"
PROGRESS = "docs/progress/backend.jsonl"
PRODUCT = CATALOG = LATEST
BASELINES = {
    "current": LATEST,
    MAIN[:8]: MAIN,
    RULES[:8]: RULES,
    REFRESH[:8]: REFRESH,
    INITIAL[:8]: INITIAL,
    "p6-10": LEGACY,
}
FROZEN = {
    LEGACY: BACKEND,
    INITIAL: INITIAL_REVIEW,
    REFRESH: RULES_PARENT,
    RULES: MAIN_PARENT,
    MAIN: LATEST_PARENT,
}
PENDING = "待复核"
START = "e568f091a83bd7744edd09370b0be072faf288f8"
HANDOFF = "7f405113e5cddbf356ef4c842f0776856b3dd5c5"
EXTRA = {"F21-140", "F21-141"}
GAPS = {"部分实现", "占位实现", "未实现"}
STATES = GAPS | {"已实现", "前端直接复用", "不适用"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def catalog_for(legacy, baseline):
    require(not legacy or baseline == "current", "不能同时选择两个历史版本")
    return BASELINES["p6-10" if legacy else baseline]


def product_for(catalog):
    return LEGACY_PRODUCT if catalog == LEGACY else catalog


def check_baseline():
    # baseline.json.main remains the original full census. Upstream explicitly
    # layers subsequent changes onto it without replacing that field.
    require(json.loads((INVENTORY / "baseline.json").read_bytes())["main"] == LEGACY_PRODUCT, "全量基线变化")
    paths = [
        "frontend",
        "backend",
        "tests",
        "scripts/build",
        "devtool",
        "devtool.sha256",
        ".github/workflows",
        "docs/api-v2.json",
        "docs/events-v2.json",
        "docs/product-inventory",
    ]
    # Main also owns standalone probes outside scripts/build. Rust tools can
    # add files alongside them but must not change a tracked upstream script.
    paths.extend(git("ls-tree", "-r", "--name-only", LATEST, "--", "scripts").decode().splitlines())
    changed = git("diff", "--name-only", LATEST, "--", *paths)
    staged = git("diff", "--cached", "--name-only", LATEST, "--", *paths)
    extra = git("ls-files", "--others", "--exclude-standard", "--", *paths)
    require(not (changed or staged or extra), f"{LATEST} 基线变化，检查 {', '.join(paths)}")
    git("merge-base", "--is-ancestor", LATEST_MERGE, "HEAD")


def index(rows, source):
    result = {}
    for row in rows:
        key = row["id"]
        require(key not in result, f"{source} 重复编号 {key}")
        result[key] = row
    return result


def read(pattern):
    def rows():
        for path in sorted(INVENTORY.glob(pattern)):
            with path.open(encoding="utf-8") as source:
                yield from map(json.loads, source)

    return index(rows(), pattern)


@cache
def archived(pattern, catalog=LEGACY):
    """Read a pinned catalog without swapping checkout files or running old code."""
    directory = INVENTORY.relative_to(ROOT)
    sources = git("ls-tree", "-r", "--name-only", catalog, "--", str(directory)).decode().splitlines()
    paths = [p for p in sources if Path(p).relative_to(directory).match(pattern)]
    require(paths, f"旧清单缺少 {pattern}")
    return index(
        (json.loads(line) for path in paths for line in git("show", f"{catalog}:{path}").splitlines()),
        pattern,
    )


def reader_for(catalog):
    return read if catalog == CATALOG else partial(archived, catalog=catalog)


@cache
def revisions_between(start, end):
    # This log can contain several revisions of the same ID. Do not index by ID.
    path = "docs/product-inventory/changes/definitions.jsonl"
    before = git("show", f"{start}:{path}")
    after = git("show", f"{end}:{path}")
    added = after[len(before) :].splitlines()
    require(after.startswith(before) and added, "增量修订历史不符")
    return tuple(map(json.loads, added))


def revision_between(start, end):
    rows = revisions_between(start, end)
    require(len(rows) == 1, "应只有一次修订")
    return rows[0]


def reverse_links(records, field, features):
    links = defaultdict(set)
    for key, record in records.items():
        for owner in record[field]:
            require(owner in features, f"{key} 关联未知功能 {owner}")
            links[owner].add(key)
    return links


def check_history(original, current, catalog=CATALOG):
    # Earlier observations, including the two extra plans, stay intact even
    # when a later implementation update carries no scheduling information.
    require(list(original) == list(current), "进度编号或顺序与起始版本不一致")
    for key, row in current.items():
        previous = original[key]
        updates = row["updates"]
        count = len(previous["updates"])
        require({**row, "updates": updates[:count]} == previous, f"{key} 修改了导入字段或历史记录")
        # The frozen prefix has already been checked against its own predecessor.
        # At the first boundary also check the 28 records imported at START.
        for update in updates[0 if catalog == LEGACY else count :]:
            require(update["inventoryCommit"] == catalog, f"{key} 清单版本不匹配")
            require(re.fullmatch("[0-9a-f]{40}", update["commit"]), f"{key} 实现提交格式错误")
            require(update["status"] in STATES, f"{key} 未知实施状态")
            require(update["date"] and update["evidence"] and update["difference"], f"{key} 进度缺少依据")
            require("locations" in update and "remaining" in update, f"{key} 进度缺少定位或剩余项")


def progress_at(revision):
    return index(map(json.loads, git("show", f"{revision}:{PROGRESS}").splitlines()), revision)


def implementation_commits(start, end):
    paths = ("rust", "scripts", "configs/build")
    revisions = git("rev-list", "--first-parent", "--no-merges", f"{start}..{end}", "--", *paths)
    return set(revisions.decode().splitlines())


def ledger(legacy=False, *, baseline="current"):
    catalog = catalog_for(legacy, baseline)
    original = progress_at(START)
    frozen = progress_at(BACKEND)
    check_history(original, frozen, LEGACY)
    if catalog == LEGACY:
        return original, frozen
    initial = progress_at(INITIAL_REVIEW)
    check_history(frozen, initial, INITIAL)
    check_reviews(frozen, initial, implementation_commits(INITIAL_MERGE, INITIAL_REVIEW), INITIAL)
    if catalog == INITIAL:
        return original, initial
    refresh = progress_at(RULES_PARENT)
    check_history(initial, refresh, REFRESH)
    check_reviews(initial, refresh, implementation_commits(REFRESH_MERGE, RULES_PARENT), REFRESH)
    if catalog == REFRESH:
        return original, refresh
    rules = progress_at(MAIN_PARENT)
    check_history(refresh, rules, RULES)
    check_reviews(refresh, rules, implementation_commits(RULES_MERGE, MAIN_PARENT), RULES)
    if catalog == RULES:
        return original, rules
    previous = progress_at(LATEST_PARENT)
    check_history(rules, previous, MAIN)
    check_reviews(rules, previous, implementation_commits(MAIN_MERGE, LATEST_PARENT), MAIN)
    if catalog == MAIN:
        return original, previous
    with (ROOT / PROGRESS).open(encoding="utf-8") as source:
        current = index(map(json.loads, source), PROGRESS)
    check_history(previous, current)
    check_reviews(previous, current, implementation_commits(LATEST_MERGE, "HEAD"))
    return original, current


def check_reviews(frozen, current, revisions, catalog=CATALOG):
    """An upstream revision or a documentation-only commit cannot implement a review."""
    for key, row in current.items():
        seen = {entry["commit"] for entry in frozen[key]["updates"]}
        for update in row["updates"][len(frozen[key]["updates"]) :]:
            require(
                update["commit"] in revisions
                and update["commit"] not in seen
                and "supplement" not in update
                and update["evidence"].get("web") == catalog
                and update["evidence"].get("reference") == catalog
                and re.fullmatch("BASE-[0-9]{2}", update["plan"]["batch"]),
                f"{key} 新记录缺少预演后实现提交、批次或主线依据",
            )
            seen.add(update["commit"])


def supplemented(key, records, archived):
    """Resolve line or Web omissions and schedule transcription errors without rewriting the old proof.

    Only a subsequent record can supply a correction. It must refer to the
    original, unchanged handoff record. Existing evidence, operation, status,
    actual delivery batch and file list remain bound to the recorded revision.
    All resulting references go through the ordinary dependency and Git checks.
    """
    entries = {}
    fixed = set()
    for item in records:
        if "supplement" in item:
            patch = item["supplement"]
            target = patch["commit"]
            old = entries.get(target)
            require(old and target not in fixed and old in archived, f"{key} 未找到原始交接记录或重复补证")
            fields = set(patch) - {"commit"}
            require(fields and fields <= {"wave", "depends", "locations", "web"}, f"{key} 非法补证字段")
            merged = {**old, "plan": dict(old["plan"])}
            if "locations" in patch:
                paths = old["locations"]
                lines = patch["locations"]
                require(
                    paths
                    and all(":" not in name for name in paths)
                    and [loc.rsplit(":", 1)[0] for loc in lines] == paths
                    and all(re.fullmatch(r"[^:]+:[1-9][0-9]*(?:-[1-9][0-9]*)?", loc) for loc in lines),
                    f"{key} 只能按原顺序补齐缺失行号",
                )
                merged["locations"] = lines
            if "web" in patch:
                # Resolve only a missing source anchor. The unchanged historical
                # result must never gain a new assertion or a different baseline.
                require(
                    "web" not in old["evidence"]
                    and patch["web"] == LEGACY_PRODUCT
                    and re.fullmatch("[0-9a-f]{40}", target)
                    and git("rev-parse", f"{target}:frontend")
                    == git("rev-parse", f"{LEGACY_PRODUCT}:frontend"),
                    f"{key} 前端补证缺少相同的源码树或试图改写原锚点",
                )
                merged["evidence"] = {**old["evidence"], "web": LEGACY_PRODUCT}
            for field in fields - {"locations", "web"}:
                require(patch[field] != old["plan"][field], f"{key} 重复排期")
                merged["plan"][field] = patch[field]
            entries[target] = merged
            fixed.add(target)
        require(item["commit"] not in entries, f"{key} 实现提交重复")
        entries[item["commit"]] = item
    return entries.values()


def review_status(latest, catalog, changed):
    if changed and latest.get("inventoryCommit") != catalog:
        return PENDING
    return latest["status"]


def audit_through(queue, phase, *, legacy=False, baseline="current"):
    """Check evidence references at their recorded revisions. No tests run here."""
    catalog = catalog_for(legacy, baseline)
    original, progress = ledger(legacy, baseline=baseline)
    path = Path(PROGRESS).with_suffix(".md")
    document = (
        git("show", f"{FROZEN[catalog]}:{path}").decode()
        if catalog in FROZEN
        else (ROOT / path).read_text(encoding="utf-8")
    )
    anchors = Counter(re.findall(r'<a id="([^"]+)"></a>', document))
    if catalog in (RULES, MAIN, LATEST):
        current = migration_queue(progress, reader_for(catalog)("gaps/tasks.jsonl"))
        changed = set(delta(current, catalog)["affected"])
    elif catalog == REFRESH:
        changed = {revision_between(INITIAL, REFRESH)["id"]}
    else:
        changed = set()
    handoff = None
    revisions = set(git("rev-list", f"{START}..{BACKEND}").decode().splitlines())
    lengths = {}
    checks = Counter()
    batches = Counter()
    statuses = Counter()
    for key, task in queue.items():
        if task["priority"] > phase:
            continue
        updates = progress[key]["updates"][len(original[key]["updates"]) :]
        require(updates, f"{key} 尚无实施记录")
        require(
            task["inventoryCommit"] == catalog and task["productCommit"] == product_for(catalog),
            f"{key} 混用清单版本",
        )
        latest = updates[-1]
        require(
            task["commit"] == latest["commit"]
            and task["evidenceInventory"] == latest["inventoryCommit"]
            and task["branchEvidence"] == latest["evidence"],
            f"{key} 实施记录已变化",
        )
        status = review_status(latest, catalog, key in changed)
        require(status == task["status"], f"{key} 实施状态不匹配")
        statuses[status] += 1
        if any("supplement" in update for update in updates):
            if handoff is None:
                require(HANDOFF in revisions, "缺少原始交接版本")
                handoff = index(map(json.loads, git("show", f"{HANDOFF}:{PROGRESS}").splitlines()), HANDOFF)
            updates = supplemented(key, updates, handoff[key]["updates"])
        seen = set()
        for row in updates:
            plan, proof = row["plan"], row["evidence"]
            batch, commit = plan["batch"], row["commit"]
            old = row["inventoryCommit"] == LEGACY
            require((not old or commit in revisions) and commit not in seen, f"{key} 实现提交缺失或重复")
            seen.add(commit)
            require(plan["priority"] == task["priority"] and plan["wave"] == task["wave"], f"{key} 排期变化")
            for link in ("joint", "depends"):
                require(sorted(plan[link]) == sorted(task[link]), f"{key} {link} 不符")
            require(
                anchors[batch.lower()] == 1 and proof["source"] == "backend.md#" + batch.lower(),
                f"{key} 批次证据锚点不符",
            )
            require(
                proof.get("web") == product_for(row["inventoryCommit"])
                and all(proof[field] for field in ("method", "environment", "command", "result")),
                f"{key} 证据不完整",
            )
            require(row["decision"] and row["remaining"] and row["locations"], f"{key} 缺少实施依据")
            for location in row["locations"]:
                require(":" in location, f"{key} 位置缺少行号")
                path, line = location.rsplit(":", 1)
                require(not Path(path).is_absolute() and ".." not in Path(path).parts, f"{key} 位置无效")
                reference = f"{commit}:{path}"
                if reference not in lengths:
                    lengths[reference] = len(git("show", reference).splitlines())
                first, _, last = line.partition("-")
                require(0 < int(first) <= int(last or first) <= lengths[reference], f"{key} 实现定位越界")
                checks["locations"] += 1
            checks["updates"] += 1
            batches[batch] += 1
    return dict(
        through=phase,
        features=sum(statuses.values()),
        statuses=statuses,
        batches=batches,
        pendingReview=statuses[PENDING],
        inventoryCommit=catalog,
        **checks,
    )


def migration_queue(progress, tasks):
    require(len(tasks) == 940, "原始队列数量不符")
    for number, (key, task) in enumerate(tasks.items(), 1):
        require(task["order"] == number, f"{key} 主线顺序错误")
        queue = progress[key]["queue"]
        require(
            queue and all(queue[k] == task[k] for k in ("order", "wave", "origin", "depends", "joint")),
            f"{key} 分支队列与主线不符",
        )
    queue = dict(tasks)
    for key in sorted(EXTRA):
        plan = progress[key]["updates"][0]["plan"]
        require((plan["priority"], plan["wave"]) == ("P5", 8), f"{key} 补充任务排期错误")
        queue[key] = {"id": key, **plan, "order": None, "origin": "分支补充"}
    return dict(
        sorted(queue.items(), key=lambda kv: (kv[1]["priority"], kv[1]["wave"], kv[1]["order"] or 941))
    )


def prerequisites(reader):
    stages = reader("gaps/priorities.jsonl")
    graph = {k: set(v["requires"].split(",")) - {"-"} for k, v in stages.items()}
    for stage in TopologicalSorter(graph).static_order():
        graph[stage] = graph[stage].union(*(graph[p] for p in graph[stage]))
    return graph


def dependencies(queue, features, reader=read):
    stages = prerequisites(reader)
    internal = {}
    external = Counter()
    joint = 0
    for key, task in queue.items():
        for name in ("depends", "joint"):
            refs = task[name]
            require(len(set(refs)) == len(refs), f"{key} {name} 重复")
            missing = set(refs) - features.keys()
            require(not missing, f"{key} {name} 未知编号 {sorted(missing)}")
        internal[key] = [ref for ref in task["depends"] if ref in queue]
        external.update(ref for ref in task["depends"] if ref not in queue)
        joint += len(task["joint"])
    # A joint check may intentionally be bidirectional.
    depth = {}
    for key in TopologicalSorter(internal).static_order():
        for parent in internal[key]:
            source, target = queue[parent], queue[key]
            require(
                source["priority"] in stages[target["priority"]]
                or (source["priority"] == target["priority"] and source["wave"] < target["wave"]),
                f"{parent} → {key} 阶段或轮次逆序",
            )
        depth[key] = 1 + max((depth[ref] for ref in internal[key]), default=0)
    edges = sum(map(len, internal.values()))
    return {
        "depends": edges + external.total(),
        "internal": edges,
        "external": external.total(),
        "externalFeatures": len(external),
        "joint": joint,
        "longestChain": max(depth.values()),
    }


def check_tests(features, acceptance, *, legacy=False, baseline="current"):
    catalog = catalog_for(legacy, baseline)
    reader = reader_for(catalog)
    unit = reader("evidence/runtime/python.jsonl")
    rust = reader("evidence/runtime/rust.jsonl")
    # Archived browser tests live only in the accepted frontend manifest.
    manifest = git("show", f"{catalog}:docs/product-inventory/sources/accepted-manifest.jsonl")
    browser = {row["path"] for row in map(json.loads, manifest.splitlines())}
    limits = {}
    for key, feature in features.items():
        for field, cases in (("unit", unit), ("rust", rust)):
            require(set(acceptance[key].get(field, [])) <= cases.keys(), f"{key} 未知 {field} 用例")
        for ref in feature["checks"]:
            path, lines = ref.rsplit(":", 1)
            first, _, last = lines.partition("-")
            require(0 < int(first) <= int(last or first), f"{key} 非法测试定位 {ref}")
            if path.startswith("docs/web-feature-inventory/"):
                require(path in browser, f"{key} 未知前端归档测试 {ref}")
                continue
            if path not in limits:
                # Only the imported Rust tests use the archived branch line
                # numbers. Devtool paths in the new catalog belong to upstream.
                source = product_for(catalog)
                if path.startswith(("rust/", "scripts/rust", "scripts/test-rust-")) or (
                    catalog == LEGACY and path.startswith("scripts/")
                ):
                    source = START
                content = git("show", f"{source}:{path}")
                limits[path] = len(content.splitlines())
            require(int(last or first) <= limits[path], f"{key} 测试定位越界 {ref}")


def delta(queue, catalog=CATALOG):
    if __package__:
        from .rust_inventory_delta import compare
    else:
        from rust_inventory_delta import compare

    if catalog == LATEST:
        return compare(reader_for(MAIN), read, queue, revisions=revisions_between(MAIN, LATEST))
    if catalog == MAIN:
        return compare(
            reader_for(RULES), reader_for(MAIN), queue, import_status=revision_between(RULES, MAIN)
        )
    if catalog == RULES:
        return compare(reader_for(REFRESH), reader_for(RULES), queue, rules=True)
    initial = reader_for(INITIAL)
    first = compare(archived, initial, queue)
    if catalog == INITIAL:
        return first
    return compare(initial, reader_for(REFRESH), queue, refresh=revision_between(INITIAL, REFRESH))


def reconcile(legacy=False, *, baseline="current"):
    catalog = catalog_for(legacy, baseline)
    if catalog == CATALOG:
        check_baseline()
    reader = reader_for(catalog)
    _, progress = ledger(legacy, baseline=baseline)
    features = reader("features/F*.jsonl")
    acceptance = reader("acceptance/feature.jsonl")
    imported = archived("acceptance/feature.jsonl")
    require(
        len(features) == 1442 and features.keys() == progress.keys() == acceptance.keys(), "功能集合不一致"
    )
    check_tests(features, acceptance, legacy=legacy, baseline=baseline)
    tasks = reader("gaps/tasks.jsonl")
    queue = migration_queue(progress, tasks)
    changes = {"affected": []} if catalog == LEGACY else delta(queue, catalog)
    operations = reader("mappings/operations.jsonl")
    owners = reverse_links(operations, "owners", features)
    declared = reverse_links(operations, "alsoDeclaredBy", features)
    interactions = reader("interactions/W*.jsonl")
    mapping = reader("mappings/interaction-feature.jsonl")
    require(mapping.keys() == interactions.keys(), "交互映射不完整")
    active = {k: mapping[k] for k, row in interactions.items() if not row.get("life")}
    links = reverse_links(active, "features", features)
    require(features.keys() - links.keys() == reader("mappings/independent.jsonl").keys(), "独立功能集合不符")
    statuses = Counter()
    result = {}
    for key, row in progress.items():
        require(row["inventoryCommit"] == LEGACY, f"{key} 导入版本不符")
        require({"id": key, **row["acceptance"]} == imported[key], f"{key} 验收快照不符")
        latest = (row["updates"] or [row["implementation"]])[-1]
        require(latest["status"] in STATES, f"{key} 未知实施状态")
        status = review_status(latest, catalog, key in changes["affected"])
        statuses[status] += 1
        if key not in queue:
            require(not row["queue"] and status not in GAPS, f"{key} 未排期的差距")
            continue
        task = queue[key]
        feature = features[key]
        require(row["priority"] == task["priority"], f"{key} 阶段不符")
        attached = {"operations": owners[key], "alsoDeclared": declared[key], "interactions": links[key]}
        if key in tasks:
            for name, refs in attached.items():
                require(sorted(task[name]) == sorted(refs), f"{key} {name} 关联不符")
            require(task["directChecks"] == bool(feature["checks"]), f"{key} 测试标记不符")
        require(all(feature[k] for k in ("when", "flow", "failure", "accept")), f"{key} 缺少验收条件")
        result[key] = {
            **feature,
            **task,
            **{k: sorted(v) for k, v in attached.items()},
            "productCommit": product_for(catalog),
            "inventoryCommit": catalog,
            "evidenceInventory": latest.get("inventoryCommit", LEGACY),
            "definition": row["definition"],
            "directChecks": bool(feature["checks"]),
            "status": status,
            "commit": latest["commit"],
            "locations": latest["locations"],
            "difference": latest["difference"],
            "remaining": latest.get("remaining"),
            "branchEvidence": latest.get("evidence"),
            "mainAcceptance": {k: v for k, v in acceptance[key].items() if k != "id"},
        }
    changes["pending"] = [key for key in changes["affected"] if result[key]["status"] == PENDING]
    return {key: result[key] for key in queue}, statuses, features, changes


def scenarios(legacy=False, *, baseline="current"):
    return reconcile(legacy, baseline=baseline)[:3]


def summarize(queue, statuses, features):
    p0 = {k: t for k, t in queue.items() if t["priority"] == "P0"}
    source = next(iter(queue.values()))
    reader = reader_for(source["inventoryCommit"])

    def coverage(rows):
        return {
            **dependencies(rows, features, reader),
            "interactiveFeatures": sum(bool(t["interactions"]) for t in rows.values()),
            "interactions": len({w for t in rows.values() for w in t["interactions"]}),
            "operations": Counter(
                key[0] for key in sorted({op for t in rows.values() for op in t["operations"]})
            ),
            "status": Counter(t["status"] for t in rows.values()),
        }

    return {
        "productCommit": source["productCommit"],
        "inventoryCommit": source["inventoryCommit"],
        "branchStart": START,
        "features": len(features),
        "allStatus": statuses,
        "tasks": len(queue),
        "remaining": sum(statuses[state] for state in GAPS) + statuses[PENDING],
        "pendingReview": statuses[PENDING],
        "priorities": Counter(t["priority"] for t in queue.values()),
        **coverage(queue),
        "P0": {
            **coverage(p0),
            "waves": Counter(t["wave"] for t in p0.values()),
            "noDirectChecks": sorted(k for k, t in p0.items() if not t["checks"]),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--baseline", choices=BASELINES, default="current")
    parser.add_argument("--require-reviewed", action="store_true", help="fail on pending changed tasks")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--delta", action="store_true", help="compare with the immediately preceding catalog")
    output.add_argument("--p0", action="store_true", help="emit P0 scenarios as JSON Lines")
    output.add_argument("--tasks", action="store_true", help="emit all migration tasks as JSON Lines")
    output.add_argument(
        "--audit-through",
        choices=[f"P{i}" for i in range(7)],
        help="verify recorded batch evidence through this phase",
    )
    args = parser.parse_args()
    catalog = BASELINES[args.baseline]
    if args.delta and catalog == LEGACY:
        parser.error("P6-10 has no preceding catalog")
    if args.require_reviewed and not args.audit_through:
        parser.error("--require-reviewed needs --audit-through")
    try:
        queue, statuses, features, changes = reconcile(baseline=args.baseline)
        summary = summarize(queue, statuses, features)
        if args.audit_through:
            summary = audit_through(queue, args.audit_through, baseline=args.baseline)
            if args.require_reviewed:
                require(not summary["pendingReview"], f"{summary['pendingReview']} 项变更待复核")
        elif args.delta:
            summary = {
                "from": {INITIAL: LEGACY, REFRESH: INITIAL, RULES: REFRESH, MAIN: RULES, LATEST: MAIN}[
                    catalog
                ],
                "to": catalog,
                **changes,
            }
    except (OSError, KeyError, ValueError, TypeError, IndexError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    if args.p0 or args.tasks:
        for task in queue.values():
            if args.tasks or task["priority"] == "P0":
                print(json.dumps(task, ensure_ascii=False))
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
