"""Keep only reviewed test references, counts and paths. No URLs at runtime or payloads."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
import re
import subprocess

from contracts import TOOLS, read, require, source, validate_ref
from ledger import digest
from snapshot import BASE, ROOT
from stamps import stamp
import crosscheck
import paths
import review

# Exact counts for the pinned test tree. A zero denotes a script with process-level assertions.
SUITES = {
    "typecheck": (0, "Vue 与 TypeScript 类型检查"),
    "test:domain": (57, "前端领域逻辑"),
    "test:session-list": (68, "会话列表与阅读位置"),
    "test:auth-coordinator": (8, "身份协调器"),
    "test:auth-inventory": (0, "身份网络调用预算"),
    "test:assets": (8, "静态资源保留及公式"),
    "test:fixture-assets": (3, "模拟部署与静态资源夹具"),
    "quality:budget": (0, "构建体积预算"),
    "workspace": (376, "Chromium 工作台分域"),
    "browser": (0, "Chromium 完整旅程，含多标签、主题、反馈、退出、平台和横屏"),
    "operations": (58, "Chromium 输入、交互版本及操作回执"),
    "accessibility": (0, "Chromium 辅助功能专项"),
    "auth": (0, "Chromium 身份预算与启动固定样本"),
    "login": (0, "HTTPS 共享登录与独立终端回显"),
    "receipts": (6, "Python 和 Chromium 双端回执、菜单、排序与目标"),
    "fixtures": (754, "主线 Web 相关 Python 单元及集成用例，按测试标识去重"),
    "routes": (4, "新增 Python 页面、资源、工作区与活动页"),
    "cross": (21, "新增通知分流 8 例、排序上限 7 例，另核对图片、目录及缓存 6 例"),
    "webkit": (47, "WebKit 交互、键盘、触控、图表与终端专项"),
    "webkit-landscape": (0, "WebKit 横屏与软键盘视口"),
    "firefox": (47, "Firefox 交互、键盘、触控、图表与终端专项"),
    "firefox-landscape": (0, "Firefox 横屏与软键盘视口"),
    "history": (1, "大历史窗口专项"),
    "interaction": (0, "多浮窗性能夹具"),
    "latency": (0, "交互时延夹具"),
    "timeline": (0, "时间线负载夹具"),
    "extra": (1197, "新增浏览器、组件与前端逻辑隔离用例"),
    "paths": (128, "复核后追加的时序、前置条件和布局变体"),
    "review": (130, "按逐条证据反查追加的独立分支验证"),
}


def signature(suite):
    if suite == "cross":
        return crosscheck.fingerprint()
    if suite == "paths":
        return paths.fingerprint()
    if suite == "review":
        return review.fingerprint()
    return stamp(suite)


def check_ref(original, ref):
    require(ref.startswith(("frontend/tests/", "docs/web-feature-inventory/tests/")) and ".mjs:" in ref, ref)
    root = ROOT if ref.startswith("docs/") else original
    path, a, b = validate_ref(root, ref)
    require(any(line.strip() for line in source(root / path)[a - 1 : b]), ref)
    return path, a, b


def locations(original, entries):
    refs = {check for e in entries for check in e["checks"]}
    return dict(sorted(((r, check_ref(original, r)) for r in refs), key=lambda item: item[1]))


def handler_keys(original, links):
    keys = defaultdict(set)
    for code, link in links.items():
        for ref, name in link["handlers"]:
            path, start, _ = validate_ref(original, ref)
            keys[path.removeprefix("backend/codex_rc/"), start, name].add(code)
    return keys


def directory(lab, key):
    suffix = (lab / "logs" / (key + ".coverage")).read_text().strip()
    require(re.fullmatch(re.escape(key) + r"\.[a-zA-Z0-9_]+", suffix), key)
    root = lab / "coverage" / suffix
    require(root.resolve() == root and root.is_dir(), key)
    return root


def collect_python(lab, suite, keys):
    results = read(directory(lab, suite) / "python.json")
    require(results["base"] == BASE and len(results["tests"]) == SUITES[suite][0], suite)
    rows = {}
    for case, data in results["tests"].items():
        handlers = sorted(call for call in data["called"] if tuple(call) in keys)
        codes = {code for call in handlers for code in keys[tuple(call)]}
        rows[case] = {
            "case": case,
            "source": data["test"],
            "suite": suite,
            "routes": sorted(codes),
            "handlers": handlers,
        }
    return rows


def route_keys(links):
    return {k: v["transport"][0] for k, v in links.items() if k.startswith("H") or k in ("E00", "T00")}


def build_stamp():
    return digest((TOOLS / "evidence.mjs").read_bytes())


def observation_kind(line):
    """Classify executed JS lines conservatively. These are not instrumented return counts."""
    if re.search(r"\bassert[.](?:rejects|doesNotReject)\s*\(", line):
        return "异步断言行"
    if re.search(r"\bassert\s*\(", line):
        return "直接断言行"
    if re.search(r"[.]waitFor(?:Function|Selector|Response|Request|URL|Event)?\s*\(|\bgone\s*\(", line):
        return "条件等待行"
    return None


def observations(original, file, hits):
    root = ROOT if file.startswith("docs/") else original
    code = source(root / file)
    return [[line, kind] for line in sorted(hits) if (kind := observation_kind(code[line - 1]))]


# The product fixture itself requires a Chromium CDP touch stream for this one test.
CDP_TOUCH = "session touch: swipe from avatar scrolls, hold text to reorder pinned accounts after returning"


def exclusions(suite):
    return [CDP_TOUCH + " # SKIP Chromium CDP"] if suite in {"webkit", "firefox"} else []


def verify_tap(output, suite, passed):
    require(type(passed) is int and passed > 0, ("No cases passed", suite))
    skipped = re.findall(r"^ok \d+ - (.* # SKIP.*)$", output, re.M)
    require(skipped == exclusions(suite), ("Unexpected skipped test", suite, skipped))
    if suite == "workspace":
        require(re.search(r"^ok \d+ - " + re.escape(CDP_TOUCH) + r"$", output, re.M), "Missing CDP case")
    expected_counts = dict(tests=passed + len(skipped), skipped=len(skipped), **{"pass": passed})
    for field in ("tests", "pass", "fail", "skipped", "todo", "cancelled"):
        expected = expected_counts.get(field, 0)
        totals = re.findall(r"^# " + field + r" (\d+)$", output, re.M)
        require(totals == [str(expected)], ("Incomplete TAP run", suite, field, totals, expected))


def collect(lab, entries, links):
    """Record only a complete, successful run. Never use a marked or partial build."""
    require(not (lab / "observation-only").exists(), "Observation builds cannot produce evidence")
    original = lab / "original"
    data = read(lab / "evidence.json")
    keys = handler_keys(original, links)
    raw_routes = route_keys(links)
    http = {v: k for k, v in raw_routes.items()}
    summary = []
    legs = {}
    hits = defaultdict(lambda: defaultdict(set))
    assertions = defaultdict(lambda: defaultdict(dict))
    for suite in SUITES:
        if suite == "cross":
            extra = crosscheck.checked(lab)
            for case, ref in extra["cases"].items():
                require(case not in legs, case)
                legs[case] = dict(case=case, source=ref, suite=suite, routes=[], handlers=[])
            summary.append(
                dict(
                    record="suite",
                    suite=suite,
                    source=extra["source"],
                    passed=True,
                    ok=len(extra["cases"]),
                    routes=[],
                )
            )
            continue
        run = data[suite]
        current = directory(lab, suite)
        label = (current / "source").read_text().strip()
        require(label == signature(suite), ("Test tools or cases changed", suite))
        require(
            run["passed"] and not run["failed"] and run["skipped"] == len(exclusions(suite)),
            ("Failure or unexpected skip", suite),
        )
        ok = run["ok"]
        if suite not in {"fixtures", "routes", "receipts"} and SUITES[suite][0] != 0:
            verify_tap((lab / "logs" / (suite + ".log")).read_text(), suite, ok)
        if suite == "receipts":
            log = (lab / "logs/receipts.log").read_text()
            match = re.search(r"^Ran (\d+) tests in .*$\s+OK\s+PASS receipts\s*\Z", log, re.M)
            require(match, "Incomplete Python browser probe")
            ok = int(match[1])
        if suite in {"fixtures", "routes"}:
            batch = collect_python(lab, suite, keys)
            require(not legs.keys() & batch.keys(), suite)
            legs.update(batch)
        summary.append(
            dict(
                record="suite",
                suite=suite,
                source=label,
                passed=True,
                ok=ok,
                skipped=exclusions(suite),
                routes=sorted(http[url] for url in run["network"]),
            )
        )
        for file, address in run["files"].items():
            hits[file][suite].update(address)
        for ref, count in run["assertions"].items():
            file, pos = ref.rsplit(":", 1)
            assertions[file][suite][int(pos)] = count
    metadata = dict(
        record="run",
        base=BASE,
        reader=build_stamp(),
        node=subprocess.check_output(["node", "--version"], text=True).strip(),
        python=subprocess.check_output([lab / "venv/bin/python", "--version"], text=True).strip(),
        playwright=read(lab / "run/frontend/node_modules/playwright/package.json")["version"],
        date=datetime.now(timezone.utc).date().isoformat(),
    )
    result = [metadata, *summary]
    for n, (check, (file, start, end)) in enumerate(locations(original, entries).items(), 1):
        evidence = {}
        observed = {}
        executed_lines = {}
        for suite, executed in sorted(hits[file].items()):
            within = sorted(executed.intersection(range(start, end + 1)))
            if not within:
                continue
            passed = [
                [ln, times] for ln, times in sorted(assertions[file][suite].items()) if start <= ln <= end
            ]
            evidence[suite] = [within[0], passed]
            executed_lines[suite] = within
            if other := observations(original, file, within):
                observed[suite] = other
        require(evidence, ("No driver lines executed", check))
        result.append(
            dict(
                record="check",
                id=f"V{n:04}",
                source=check,
                runs=evidence,
                observed=observed,
                executed=executed_lines,
            )
        )
    for n, (_, item) in enumerate(sorted(legs.items()), 1):
        result.append(dict(record="python", id=f"Y{n:03}", **item))
    return result


def verify(original, entries, links, results):
    require(
        results
        and results[0]["record"] == "run"
        and results[0]["base"] == BASE
        and results[0]["reader"] == build_stamp(),
        "Missing or stale test reader",
    )
    require(len(results) >= 1 + len(SUITES), "Missing suites")
    suites = {}
    expected = {k for k, v in links.items() if k.startswith("H") and v["kind"] in {"已接入", "保留适配器"}}
    observed = set()
    for n, (key, (count, _)) in enumerate(SUITES.items(), 1):
        row = results[n]
        require(row["record"] == "suite" and row["suite"] == key and row["passed"] is True, key)
        require(row["source"] == signature(key), ("Changed runner or tests", key))
        require(row.get("skipped", []) == exclusions(key), ("Incorrect exclusions", key))
        require((row["ok"] > 0 if count is None else row["ok"] == count), (key, count, row["ok"]))
        require(
            row["routes"] == sorted(set(row["routes"])) and set(row["routes"]) <= route_keys(links).keys(),
            key,
        )
        observed.update(row["routes"])
        suites[key] = row
    http = {k for k in observed if k.startswith("H")}
    require(http == expected, ("HTTP coverage changed", sorted(http ^ expected)))
    require({"T00", "E00"} <= observed, "Missing terminal or workspace WebSocket observation")
    require(
        "H083" in suites["extra"]["routes"]
        and all("H083" not in row["routes"] for k, row in suites.items() if k != "extra"),
        "H083 should be an adapter check",
    )
    checks = {}
    anchors = locations(original, entries)
    start = 1 + len(suites)
    for n, (ref, (file, lo, hi)) in enumerate(anchors.items(), 1):
        row = results[start + n - 1]
        require(row["record"] == "check" and row["source"] == ref and row["id"] == f"V{n:04}", ref)
        require(row["runs"] and set(row["runs"]) <= suites.keys(), ref)
        if ref.startswith("docs/"):
            require(set(row["runs"]) <= {"extra", "paths", "review"}, ref)
            if "/tests/review/" in ref:
                require(set(row["runs"]) == {"review"}, ref)
            if "/tests/paths/" in ref:
                require(set(row["runs"]) == {"paths"}, ref)
        require(row["executed"].keys() == row["runs"].keys(), ref)
        for suite, (hit, assertions) in row["runs"].items():
            actual = row["executed"][suite]
            require(
                actual and actual == sorted(set(actual)) and lo <= hit == actual[0] <= actual[-1] <= hi, ref
            )
            require(all(lo <= a <= hi and t > 0 for a, t in assertions), ref)
            require(row["observed"].get(suite, []) == observations(original, file, actual), ref)
        require(set(row["observed"]) <= row["runs"].keys(), ref)
        for suite, pairs in row["observed"].items():
            marked = [line for line, _ in pairs]
            require(
                pairs
                and min(marked) >= row["runs"][suite][0]
                and max(marked) <= hi
                and pairs == observations(original, file, set(marked)),
                ref,
            )
        checks[ref] = row
    py = {}
    handler_map = handler_keys(original, links)
    called = set()
    cases = set()
    counts = Counter()
    seen = set()
    for n, row in enumerate(results[start + len(anchors) :], 1):
        key = row["id"]
        require(key == f"Y{n:03}" and row["record"] == "python" and row["case"] not in cases, key)
        suite = row["suite"]
        require(suite in ("fixtures", "routes", "cross"), suite)
        prefix = {
            "fixtures": "tests/test_",
            "routes": "docs/web-feature-inventory/tests/route_checks.py:",
            "cross": (
                "docs/web-feature-inventory/tests/proof_notices.py:",
                "docs/web-feature-inventory/tests/proof_order.py:",
                "tests/test_extensions.py:",
            ),
        }[suite]
        require(row["source"].startswith(prefix), row["source"])
        validate_ref(original if row["source"].startswith("tests/") else ROOT, row["source"])
        require(row["routes"] == sorted(set(row["routes"])) and set(row["routes"]) <= links.keys(), key)
        addresses = list(map(tuple, row["handlers"]))
        require(addresses == sorted(set(addresses)) and set(addresses) <= handler_map.keys(), key)
        require(row["routes"] == sorted({code for place in addresses for code in handler_map[place]}), key)
        require(not addresses or suite != "cross", key)
        called.update(addresses)
        counts[suite] += 1
        cases.add(row["case"])
        py[key] = row
        seen.update(row["routes"])
    require(called == handler_map.keys(), ("Missing Python handler", sorted(handler_map.keys() - called)))
    require(seen == links.keys(), ("Handlers without Python tests", sorted(links.keys() - seen)))
    require(counts == {s: SUITES[s][0] for s in ("fixtures", "routes", "cross")}, counts)
    return dict(run=results[0], suites=suites, checks=checks, python=py)


def asserted(check):
    return any(rows for _, rows in check["runs"].values())


def status(entry, proof):
    checks = [proof["checks"][ref] for ref in entry["checks"]]
    if any(asserted(c) for c in checks):
        label = "断言通过"
    else:
        label = "驱动通过"
    details = sorted({kind for check in checks for pairs in check["observed"].values() for _, kind in pairs})
    require(label == "断言通过" or details, ("Missing assertion or explicit condition", entry["id"]))
    return {"status": label, "tests": [check["id"] for check in checks], "driver": details}


def supplements(scan, summary):
    """An extra declaration needs a cited span, and each CHECK needs an actual source reference."""
    by_file = defaultdict(set)
    for ref, case in summary["checks"].items():
        if ref.startswith("docs/"):
            path, _, _ = validate_ref(ROOT, ref)
            for marked in case["executed"].values():
                by_file[path].update(marked)
    files = scan["supplements"]
    require(files and set(by_file) <= files.keys(), "Supplementary files missing")
    tags = set()
    total = 0
    markers = 0
    for path, item in files.items():
        if path.endswith(".test.mjs"):
            require(item["locations"], ("No test definitions", path))
        for a, b in item["locations"]:
            require(by_file[path].intersection(range(a, b + 1)), ("Unlinked test", path, a, b))
            total += 1
        for pos, names in item["markers"]:
            require(pos in by_file[path], ("Unlinked CHECK", path, pos, names))
            for name in names:
                require(name and name not in tags, ("Repeated CHECK", path, name))
                tags.add(name)
            markers += 1
    return dict(declarations=total, markers=markers)


def ensure_repeated(summary, latest):
    """Compare positions, allowing differences in repetition counts and suite ordering."""

    def python_ids(data):
        return {key: (row["suite"], row["case"], row["source"]) for key, row in data["python"].items()}

    require(python_ids(summary) == python_ids(latest), "Python test identifiers changed")
    for key, row in summary["suites"].items():
        require(latest["suites"][key]["ok"] == row["ok"], key)
    require(summary["checks"].keys() == latest["checks"].keys(), "Test references changed")
    for ref, old in summary["checks"].items():
        new = latest["checks"][ref]

        def events(check):
            synchronous = {(line, "sync") for _, items in check["runs"].values() for line, _ in items}
            return synchronous | {tuple(pair) for pairs in check["observed"].values() for pair in pairs}

        lost = events(old) - events(new)
        require(not lost, ("Previously witnessed test line not repeated", ref, sorted(lost)))
