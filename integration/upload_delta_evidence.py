"""Trace upstream observations and issues without promoting them to comparative results."""

from collections import Counter, defaultdict
import json
import re

from batch import FE, require
from coverage_index import jsonlines
from feature_delta_sources import LEDGER, RESULTS, SPAN, content, identity
from upload_delta_sources import FIX, FOLLOWUP, HEAD, ISSUES, MAIN, NOTES

DISPATCH = {
    74: (
        "P1",
        "前端与独立联调",
        "仅控制目标保留同一绑定下已知摘要。切换、撤权、无终端能力时区分摘要和实际可用入口。",
    ),
    75: ("P2", "前端验收与独立联调", "保留旧五秒首败。核对偏好等待、失败恢复与首屏可用分别有证据。"),
    76: (
        "P1",
        "前端与独立联调",
        "逐入口核首次脚本失败不自行重试、迟到资源及显式刷新。保留触摸首败、模型未决项。",
    ),
    77: (
        "P2",
        "前端验收与独立联调",
        "按 A 和 B 自身标志分别核对三内核。另列 INT-020 通用驱动在 A 的首次与复测。",
    ),
    78: (
        "P2",
        "前端验收与独立联调",
        "对照原始挂载失败和适配后历史工作台结果。按实际断言区分可挂载与交互覆盖。",
    ),
    79: (
        "P0",
        "feature/rust-rc-frontend 与独立联调",
        "同轮、空闲、逐件和取消分别核对。已知目录失配不得上传，稳定目录核对次数、位置和原件。",
    ),
    80: (
        "P0",
        "main 契约与 Python、feature/rust-rc-backend、feature/rust-rc-frontend、独立联调",
        "先定义选定目录绑定、冲突和旧客户端语义。模拟读取后目录变更，四组核对冲突、两处落盘、重选、调用次数。",
    ),
}
RESERVED = {79: "INT-054", 80: "INT-055"}


def appended(before, after, expected):
    """Use actual file line numbers and require the old records to remain byte-identical."""
    require(
        before.endswith("\n") and after.endswith("\n") and after.startswith(before),
        "Previous observations changed",
    )
    added = {
        number: json.loads(line)
        for number, line in enumerate(after[len(before) :].splitlines(), before.count("\n") + 1)
    }
    require(list(added) == list(expected), "Review observation line numbers")
    return added


def citations(commit, refs):
    require(refs and len(set(refs)) == len(refs), "Missing or repeated source")
    for ref in refs:
        m = SPAN.fullmatch(ref)
        require(m is not None, "Review citation")
        path, first, last = m.groups()
        require(
            int(first) <= int(last or first) <= len(content(commit, path).splitlines()),
            "Citation out of bounds",
        )


def observations(pins, book):
    old = pins["009"][FE]
    records = appended(content(old, RESULTS), content(HEAD, RESULTS), range(986, 1020))
    notes = content(HEAD, NOTES).splitlines()
    original, start = re.findall("[0-9a-f]{64}", notes[539])
    terminal, entries = re.findall("[0-9a-f]{64}", notes[552])
    assets = {
        ("A", pins["007"][FE]): original,
        ("B", pins["007"][FE]): start,
        ("B", pins["008"][FE]): terminal,
        ("B", old): entries,
    }
    observed = set()
    for r in records.values():
        key, group, commit = r["id"], r["group"], r["commit"]
        require(
            key in book.active
            and group in {"A", "B", "rust-mock"}
            and (key, group) not in observed
            and r["kind"] == "direct"
            and r["status"] == "部分验证"
            and r["remaining"]
            and r["actual"],
            "Review upstream evidence",
        )
        observed.add((key, group))
        require(
            commit in {pins[n][FE] for n in ("007", "008", "009")} | {FIX}
            and r["fixes"] == ([] if commit == pins["007"][FE] else [commit]),
            "Review observation source",
        )
        if group == "rust-mock":
            require(
                "backend" not in r and "assets" not in r and "模拟接口" in r["environment"],
                "Simulated observations must be separate",
            )
        else:
            require(
                r["backend"] == MAIN
                and "Python" in r["environment"]
                and assets.get((group, commit)) == r["assets"]
                and r["assets"],
                "Review upstream service",
            )
        if group != "A":
            for path in r["locations"]:
                identity(commit, path)
        citations(commit, r["evidence"])
    require(
        Counter(r["group"] for r in records.values()) == {"A": 10, "B": 12, "rust-mock": 12}
        and all((key, "B") in observed for key, group in observed if group == "A"),
        "Review reference observations",
    )
    return records


def updates(before, after):
    start = len(before["updates"])
    require(before == dict(after, updates=after["updates"][:start]), "Source ledger rewritten")
    return after["updates"][start:]


def reference(key, features, update, records):
    e = update["evidence"]
    refs = e["references"]
    require(
        len(refs) == 1 and re.fullmatch(r"frontend-fe13-results\.jsonl:[1-9][0-9]*", refs[0]),
        "Malformed ledger reference",
    )
    n = int(refs[0].split(":")[1])
    require(n in records, "Review appended ledger reference")
    r = records[n]
    require(
        r["id"] == key
        and r["group"] != "A"
        and e["features"] == features
        and update["inventoryCommit"] == MAIN
        and e["stage"] == r["publish"]
        and all(update[f] == r[f] for f in ("commit", "date", "status", "remaining", "locations"))
        and update["difference"] == r["actual"]
        and all(e[f] == r[f] for f in ("input", "device", "environment"))
        and e["rust"] == "待独立联调"
        and e["realDevice"] == "未测",
        "Evidence does not match the ledger",
    )
    return n


def ledger(before, book, records, changes):
    touched, positions = {}, {}
    line_by_id = {}
    for line, (prior, row) in enumerate(zip(jsonlines(before, LEDGER), book.ledger.values(), strict=True), 1):
        key = row["id"]
        extra = updates(prior, row)
        if not extra:
            continue
        line_by_id[key] = str(line)
        nums = touched[key] = [reference(key, row["features"], u, records) for u in extra]
        require(key in book.active and nums == sorted(set(nums)), "Check update order")
        for n in nums:
            positions[n] = "中间追加" if n != nums[-1] else "最新追加"
    require(
        set(positions) == {n for n, r in records.items() if r["group"] != "A"}
        and set(touched) == {r[0] for r in changes}
        and len(touched) == len(changes) == 22
        and {w for w, ns in touched.items() if len(ns) > 1} == {"W23-369", "W23-008"},
        "Observation links incomplete",
    )
    rows = []
    for row in changes:
        key = row[0]
        nums = touched[key]
        require(row[-1] == f"frontend-fe13-results.jsonl:{nums[-1]}", "Latest observation mismatch")
        rows.append([*row, line_by_id[key], [str(n) for n in nums]])
    lowered = {row[0] for row in changes if row[2] != row[5]}
    require(
        lowered == {"W12-019", "W23-369"}
        and all(row[5] == "部分验证" and row[2] == "已验证通过" for row in changes if row[0] in lowered),
        "Review status changes",
    )
    return rows, positions


def issues(pins, book):
    old = pins["009"][FE]
    additions = appended(content(old, ISSUES), content(HEAD, ISSUES), range(74, 81))
    expected = [pins[n][FE] for n in ("008", "007", "009")] + [FOLLOWUP, FOLLOWUP, FIX, None]
    rows = []
    for (n, r), commit in zip(additions.items(), expected, strict=True):
        priority, dispatch, checks = DISPATCH[n]
        ids = set(r["ids"])
        require(
            r["issue"] == f"FE13-I{n:03d}"
            and r["priority"] == priority
            and r["fixes"] == ([commit] if commit else [])
            and r["status"] == ("前端已修" if commit else "依赖后端")
            and bool(ids) == (n != 77)
            and len(ids) == len(r["ids"])
            and ids <= book.active
            and sorted({f for w in ids for f in book.owners(w)}) == sorted(r["features"]),
            "Review issue assignment",
        )
        citations(HEAD, r["locations"])
        citations(HEAD, r["evidence"])
        rows.append(
            [
                r["issue"],
                RESERVED.get(n),
                priority,
                r["owner"],
                r["status"],
                r["title"],
                r["features"],
                r["ids"],
                r["fixes"],
                r["input"],
                r["actual"],
                r["locations"],
                r["evidence"],
                dispatch,
                checks,
            ]
        )
    return rows, additions


def trace(pins, book, changes):
    records = observations(pins, book)
    touched, positions = ledger(pins["009"][FE], book, records, changes)
    handoff, items = issues(pins, book)
    lines = defaultdict(list)
    results = []
    for n, r in records.items():
        key = r["id"]
        lines[key].append(str(n))
        results.append(
            [
                str(n),
                key,
                sorted(book.owners(key)),
                r["group"],
                r["commit"],
                r.get("backend"),
                r.get("assets"),
                r["status"],
                positions.get(n, "原版对照"),
                r["input"],
                r["actual"],
                r["remaining"],
                r["environment"],
                r["device"],
                r["evidence"],
            ]
        )
    return touched, results, handoff, lines, items
