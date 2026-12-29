"""Check the frozen Rust migration queue and emit scenarios, never test verdicts."""

import argparse
from collections import Counter, defaultdict
from graphlib import TopologicalSorter
import json
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "docs/product-inventory"
PROGRESS = "docs/progress/backend.jsonl"
PRODUCT = "ee625a36f66970bac240df47b4d9909e194d5e2a"
CATALOG = "96bfb9827022a14cb3f346e90b5b1b418ddf2cd9"
START = "e568f091a83bd7744edd09370b0be072faf288f8"
HANDOFF = "7f405113e5cddbf356ef4c842f0776856b3dd5c5"
EXTRA = {"F21-140", "F21-141"}
GAPS = {"部分实现", "占位实现", "未实现"}
STATES = GAPS | {"已实现", "前端直接复用", "不适用"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def check_baseline():
    require(json.loads((INVENTORY / "baseline.json").read_bytes())["main"] == PRODUCT, "产品版本变化")
    for commit, paths in (
        (PRODUCT, ["frontend", "backend", "tests", "docs/api-v2.json", "docs/events-v2.json"]),
        (CATALOG, ["docs/product-inventory"]),
    ):
        changed = git("diff", "--name-only", commit, "--", *paths)
        extra = git("ls-files", "--others", "--exclude-standard", "--", *paths)
        require(not (changed or extra), f"{commit} 基线变化，检查 {', '.join(paths)}")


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


def reverse_links(records, field, features):
    links = defaultdict(set)
    for key, record in records.items():
        for owner in record[field]:
            require(owner in features, f"{key} 关联未知功能 {owner}")
            links[owner].add(key)
    return links


def check_history(original, current):
    # Earlier observations, including the two extra plans, stay intact even
    # when a later implementation update carries no scheduling information.
    require(original.keys() == current.keys(), "进度编号与起始版本不一致")
    for key, row in current.items():
        previous = original[key]
        updates = row["updates"]
        count = len(previous["updates"])
        require({**row, "updates": updates[:count]} == previous, f"{key} 修改了导入字段或历史记录")
        for update in updates:
            require(update["inventoryCommit"] == CATALOG, f"{key} 清单版本不匹配")
            require(re.fullmatch("[0-9a-f]{40}", update["commit"]), f"{key} 实现提交格式错误")
            require(update["status"] in STATES, f"{key} 未知实施状态")
            require(update["date"] and update["evidence"] and update["difference"], f"{key} 进度缺少依据")
            require("locations" in update and "remaining" in update, f"{key} 进度缺少定位或剩余项")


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
                    and patch["web"] == PRODUCT
                    and re.fullmatch("[0-9a-f]{40}", target)
                    and git("rev-parse", f"{target}:frontend") == git("rev-parse", f"{PRODUCT}:frontend"),
                    f"{key} 前端补证缺少相同的源码树或试图改写原锚点",
                )
                merged["evidence"] = {**old["evidence"], "web": PRODUCT}
            for field in fields - {"locations", "web"}:
                require(patch[field] != old["plan"][field], f"{key} 重复排期")
                merged["plan"][field] = patch[field]
            entries[target] = merged
            fixed.add(target)
        require(item["commit"] not in entries, f"{key} 实现提交重复")
        entries[item["commit"]] = item
    return entries.values()


def audit_through(queue, phase):
    """Check evidence references at their recorded revisions. No tests run here."""
    with (ROOT / PROGRESS).open(encoding="utf-8") as source:
        progress = index(map(json.loads, source), PROGRESS)
    original = index(map(json.loads, git("show", f"{START}:{PROGRESS}").splitlines()), START)
    document = (ROOT / PROGRESS).with_suffix(".md").read_text(encoding="utf-8")
    anchors = Counter(re.findall(r'<a id="([^"]+)"></a>', document))
    handoff = None
    revisions = set(git("rev-list", f"{START}..HEAD").decode().splitlines())
    lengths = {}
    checks = Counter()
    batches = Counter()
    statuses = Counter()
    for key, task in queue.items():
        if task["priority"] > phase:
            continue
        updates = progress[key]["updates"][len(original[key]["updates"]) :]
        require(updates, f"{key} 尚无实施记录")
        statuses[updates[-1]["status"]] += 1
        if any("supplement" in update for update in updates):
            if handoff is None:
                require(HANDOFF in revisions, "缺少原始交接版本")
                handoff = index(map(json.loads, git("show", f"{HANDOFF}:{PROGRESS}").splitlines()), HANDOFF)
            updates = supplemented(key, updates, handoff[key]["updates"])
        seen = set()
        for row in updates:
            plan, proof = row["plan"], row["evidence"]
            batch, commit = plan["batch"], row["commit"]
            require(commit in revisions and commit not in seen, f"{key} 实现提交缺失或重复")
            seen.add(commit)
            require(plan["priority"] == task["priority"] and plan["wave"] == task["wave"], f"{key} 排期变化")
            for link in ("joint", "depends"):
                require(sorted(plan[link]) == sorted(task[link]), f"{key} {link} 不符")
            require(
                anchors[batch.lower()] == 1 and proof["source"] == "backend.md#" + batch.lower(),
                f"{key} 批次证据锚点不符",
            )
            require(
                proof.get("web") == PRODUCT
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
    return dict(through=phase, features=sum(statuses.values()), statuses=statuses, batches=batches, **checks)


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


def prerequisites():
    stages = read("gaps/priorities.jsonl")
    graph = {k: set(v["requires"].split(",")) - {"-"} for k, v in stages.items()}
    for stage in TopologicalSorter(graph).static_order():
        graph[stage] = graph[stage].union(*(graph[p] for p in graph[stage]))
    return graph


def dependencies(queue, features):
    stages = prerequisites()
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


def check_tests(features, acceptance):
    unit = read("evidence/runtime/python.jsonl")
    rust = read("evidence/runtime/rust.jsonl")
    # Archived browser tests live only in the accepted frontend manifest.
    with (INVENTORY / "sources/accepted-manifest.jsonl").open(encoding="utf-8") as source:
        archived = {row["path"] for row in map(json.loads, source)}
    limits = {}
    for key, feature in features.items():
        for field, cases in (("unit", unit), ("rust", rust)):
            require(set(acceptance[key].get(field, [])) <= cases.keys(), f"{key} 未知 {field} 用例")
        for ref in feature["checks"]:
            path, lines = ref.rsplit(":", 1)
            first, _, last = lines.partition("-")
            require(0 < int(first) <= int(last or first), f"{key} 非法测试定位 {ref}")
            if path.startswith("docs/web-feature-inventory/"):
                require(path in archived, f"{key} 未知前端归档测试 {ref}")
                continue
            if path not in limits:
                # Rust tests can move after P0-00. Check against the imported revision.
                content = (
                    git("show", f"{START}:{path}")
                    if path.startswith(("rust/", "scripts/"))
                    else (ROOT / path).read_bytes()
                )
                limits[path] = len(content.splitlines())
            require(int(last or first) <= limits[path], f"{key} 测试定位越界 {ref}")


def scenarios():
    check_baseline()
    original = index(map(json.loads, git("show", f"{START}:{PROGRESS}").splitlines()), START)
    with (ROOT / PROGRESS).open(encoding="utf-8") as source:
        progress = index(map(json.loads, source), PROGRESS)
    check_history(original, progress)
    features = read("features/F*.jsonl")
    acceptance = read("acceptance/feature.jsonl")
    require(
        len(features) == 1442 and features.keys() == progress.keys() == acceptance.keys(), "功能集合不一致"
    )
    check_tests(features, acceptance)
    tasks = read("gaps/tasks.jsonl")
    queue = migration_queue(progress, tasks)
    operations = read("mappings/operations.jsonl")
    owners = reverse_links(operations, "owners", features)
    declared = reverse_links(operations, "alsoDeclaredBy", features)
    interactions = read("interactions/W*.jsonl")
    mapping = read("mappings/interaction-feature.jsonl")
    require(mapping.keys() == interactions.keys(), "交互映射不完整")
    active = {k: mapping[k] for k, row in interactions.items() if not row.get("life")}
    links = reverse_links(active, "features", features)
    require(features.keys() - links.keys() == read("mappings/independent.jsonl").keys(), "独立功能集合不符")
    statuses = Counter()
    result = {}
    for key, row in progress.items():
        require(row["inventoryCommit"] == CATALOG, f"{key} 导入版本不符")
        require({"id": key, **row["acceptance"]} == acceptance[key], f"{key} 验收快照不符")
        latest = (row["updates"] or [row["implementation"]])[-1]
        status = latest["status"]
        require(status in STATES, f"{key} 未知实施状态")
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
            "productCommit": PRODUCT,
            "inventoryCommit": CATALOG,
            "definition": row["definition"],
            "directChecks": bool(feature["checks"]),
            "status": status,
            "commit": latest["commit"],
            "locations": latest["locations"],
            "difference": latest["difference"],
            "remaining": latest.get("remaining"),
            "branchEvidence": latest.get("evidence"),
            "mainAcceptance": row["acceptance"],
        }
    return {key: result[key] for key in queue}, statuses, features


def summarize(queue, statuses, features):
    p0 = {k: t for k, t in queue.items() if t["priority"] == "P0"}

    def coverage(rows):
        return {
            **dependencies(rows, features),
            "interactiveFeatures": sum(bool(t["interactions"]) for t in rows.values()),
            "interactions": len({w for t in rows.values() for w in t["interactions"]}),
            "operations": Counter(
                key[0] for key in sorted({op for t in rows.values() for op in t["operations"]})
            ),
            "status": Counter(t["status"] for t in rows.values()),
        }

    return {
        "productCommit": PRODUCT,
        "inventoryCommit": CATALOG,
        "branchStart": START,
        "features": len(features),
        "allStatus": statuses,
        "tasks": len(queue),
        "remaining": sum(statuses[state] for state in GAPS),
        "priorities": Counter(t["priority"] for t in queue.values()),
        **coverage(queue),
        "P0": {
            **coverage(p0),
            "waves": Counter(t["wave"] for t in p0.values()),
            "noDirectChecks": sorted(k for k, t in p0.items() if not t["checks"]),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--p0", action="store_true", help="emit P0 scenarios as JSON Lines")
    output.add_argument("--tasks", action="store_true", help="emit all migration tasks as JSON Lines")
    output.add_argument(
        "--audit-through",
        choices=[f"P{i}" for i in range(7)],
        help="verify recorded batch evidence through this phase",
    )
    args = parser.parse_args()
    try:
        queue, statuses, features = scenarios()
        summary = summarize(queue, statuses, features)
        if args.audit_through:
            summary = audit_through(queue, args.audit_through)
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
