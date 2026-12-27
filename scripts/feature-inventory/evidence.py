"""Attach sanitized, pinned test evidence, keeping test definitions and executions distinct."""

from collections import Counter, defaultdict
from functools import cache
import hashlib
import json
from pathlib import Path
from posixpath import dirname, join, normpath
import re

from catalog import index, locations, paths, source
from common import BASE, DOC, WORK, read, require
from ledger import group, table

RESULT = DOC / "results.json"
TAP = {"WEB": "web-domain", "WSUI": "workspace", "SW": "worker"}
TAP_EXECUTIONS = {"WEB": 194, "WSUI": 365, "SW": 1}
PREVIOUS_MAIN = "427337c0b49abecf028c422afda2b1af59576fa2"
PORTABLE_UPGRADE = {"commit": BASE["main"], "previousCommit": PREVIOUS_MAIN, "retained": 44}
PLAN_SYNC = "BrowserProbe.test_plan_mode_between_mobile_and_desktop"
RECEIPT_ATTEMPTS = {
    "first": {"tests": 5, "failed": [PLAN_SYNC], "timeoutMs": 12000},
    "targeted": {"tests": 1, "passed": 1},
    "rerun": {"tests": 5, "passed": 5},
}
APPEARANCE_PROBE = {
    "finalRevision": 1,
    "status": {
        "stale_legacy": 409,
        "stale_stock": 422,
        "stock": 422,
        "without_sessionMenuActions": 422,
        "without_sessionMenuOrder": 422,
        "without_sessionMenuActions_sessionMenuOrder": 200,
    },
    "cases": [
        {"id": code, "key": field, "revision": 0, "status": 422}
        for code, field in (
            ("F16-040", "syncReading"),
            ("F21-001", "theme"),
            ("F21-008", "chatWidth"),
            ("F21-009", "statusFields"),
            ("F21-010", "statusFields"),
            ("F21-011", "renderAllMessages"),
            ("F22-022", "autoInteractionPopup"),
            ("F22-027", "notifications"),
            ("F22-028", "pushFollowsPopup"),
        )
    ]
    + [
        {"id": "F20-036", "key": field, "revision": None, "status": None, "skipped": "tab-hidden"}
        for field in ("confirmSystemPaste", "terminalPasteEnter")
    ],
}
PHASES = "session-list shell catalog-chat preferences-commands interactions-settings lifecycle recovery-markers account-devices registration".split()
STANDALONE = {
    "BROW": "tab-sessions theme feedback logout workspace-read workspace-platform workspace-landscape",
    "UX": "auth-schedule-baseline interaction-performance interaction-latency workspace-accessibility timeline-performance local-performance-budget",
    "LOGIN": "shared-login-https terminal-https",
    "RCPT": "browser-receipts",
    "WEB": "auth-call-inventory",
    "WSUI": "workspace-domains",
    "ASSET": "portable-upgrade",
    "SAMPLE": "workspace-read-samples",
}
SCRIPTS = {
    "SMOKE": "test-rust-server.py rust-browser.mjs rust_stubs.py rust_cli.py rust_contract.py rust_fixture.py",
    "NATIVE": "rust_native.py test-rust-native.sh",
    "SSH": "verify-isolated-ssh.py",
    "SCHEMA": "verify-protocol.py",
    "EVENT": "probe-event-delivery.py",
    "SOAK": "soak-asgi.py",
    "RCPT": "probe-browser-receipts.py",
    "LOGIN": "test-shared-login.py",
    "API": "check-api-compat.py export-rust-schema.py export-openapi.py",
    "REC": "platform-recovery-rehearsal.py",
}


def testcode(p, i):
    return f"{p}:{i}"


def suite(p):
    if p.startswith("frontend/tests/workspace/"):
        return "WSUI"
    if p == "frontend/tests/notification-worker.mjs":
        return "SW"
    if p.startswith("frontend/tests/"):
        return "WEB"
    if p.startswith("tests/"):
        return "PY"
    if p.startswith("rust/"):
        return "RS"
    if p == "scripts/probe-browser-receipts.py":
        return "RCPT"
    raise ValueError(f"审查新增测试入口 {p}")


@cache
def definitions():
    cases = defaultdict(dict)
    for side in ("main", "rust"):
        for p, k, i, _, _, title, _ in index(side):
            if k != "test":
                continue
            runner = suite(p)
            if runner == "PY":
                title = Path(p).stem + "." + title
            elif runner == "RS":
                title = Path(p).stem + "::tests::" + title
            ref = testcode(p, i)
            require(ref not in cases[runner], f"同一行多次注册，需人工核对 {ref}")
            cases[runner][ref] = title
    return dict(cases)


def digest(sites):
    serialized = json.dumps(sites, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def tap_counts(log, sites):
    # A registration in a loop is counted once in the source, many times in TAP.
    # Accept only unambiguous literal matches or a unique longest constant prefix.
    tests = re.findall(r"^# Subtest: (.+)$", log, re.M)
    totals = re.findall(r"^# tests (\d+)$", log, re.M)
    require(
        tests == re.findall(r"^ok \d+ - (.+)$", log, re.M)
        and len(set(tests)) == len(tests) == sum(map(int, totals))
        and totals == re.findall(r"^# pass (\d+)$", log, re.M)
        and len(totals) == len(re.findall(r"^# duration_ms [\d.]+$", log, re.M)),
        "TAP 收口异常",
    )
    require(
        not re.search(r"^(?:not ok|# (?:fail|cancelled|skipped|todo) [1-9])", log, re.M), "存在未通过用例"
    )
    count = Counter()
    for title in tests:
        exact = [ref for ref, name in sites.items() if title == name]
        partial = []
        if not exact:
            for ref, name in sites.items():
                m = re.match(r"""^['\x60"]([^'\x60"$]+)""", name)
                if m and title.startswith(m[1]):
                    partial.append((len(m[1]), ref))
            exact = [ref for size, ref in partial if size == max(partial)[0]]
        require(len(exact) == 1, "TAP 标题对应多个或零个位置，需人工复查")
        count[exact[0]] += 1
    require(count.keys() == sites.keys(), f"未匹配 TAP 位置 {sites.keys() - count.keys()}")
    return count


def receipt_attempts(sites, first, targeted, final):
    """Keep failed and repeated probes separate from the final suite outcome."""
    require(len(sites) == 5 and PLAN_SYNC in sites.values(), "跨端探针定义变化")
    for text, count, outcome in [(first, 5, "FAILED (failures=1)"), (targeted, 1, "OK"), (final, 5, "OK")]:
        summaries = re.findall(r"^Ran (\d+) tests? in [\d.]+s\s+(\S[^\n]*)$", text, re.M)
        require(
            summaries == [(str(count), outcome)] and text.count("BrowserProbe.asyncSetUp()") == count,
            f"跨端探针预期 {count} 项，结果应为 {outcome}",
        )
    require(
        re.findall(r"^FAIL: (.+)$", first, re.M) == [f"{PLAN_SYNC.split('.')[-1]} (__main__.{PLAN_SYNC})"]
        and "page.waitForResponse: Timeout 12000ms exceeded" in first
        and "at planSync (" in first,
        "跨端探针首轮失败并非已核对的计划同步超时",
    )
    return RECEIPT_ATTEMPTS


def collect():
    """Import a completed local evidence batch. Raw files are never copied to the report."""

    run_dir = WORK / "runs" / BASE["rust"]

    @cache
    def log(name):
        return read(run_dir / "logs" / (name + ".log"))

    sites = definitions()
    py = log("python")
    matches = re.findall(r"^(test_\w+) \((test_\w+\.[\w.]+)\)(?:\n[^\n]+?)? \.\.\. (ok|skipped)", py, re.M)
    require(
        len(matches) == len(sites["PY"]) and {b for _, b, _ in matches} == set(sites["PY"].values()),
        "unittest 定义与执行不符",
    )
    skipped = {n for _, n, state in matches if state == "skipped"}
    require(
        re.search(r"Ran 968 tests in [\d.]+s\s+OK \(skipped=9\)\s*\Z", py) and len(skipped) == 9,
        "主线回归结果异常",
    )
    require(all(n.startswith("test_windows_platform.") for n in skipped), "需要核查新的跳过项")
    rs = log("rust")
    checks = re.findall(r"^test ([\w:]+) \.\.\. ok$", rs, re.M)
    require(
        len(checks) == len(sites["RS"])
        and set(checks) == set(sites["RS"].values())
        and "18 passed; 0 failed" in rs,
        "Rust 回归结果异常",
    )
    # The notification worker is also imported by workspace/notifications.mjs.
    counts = {
        k: tap_counts(log(v), sites[k] | sites["SW"] if k == "WSUI" else sites[k]) for k, v in TAP.items()
    }
    executions = {key: sum(group.values()) for key, group in counts.items()}
    require(executions == TAP_EXECUTIONS, "前端 TAP 结果异常")
    attempts = receipt_attempts(sites["RCPT"], log("shared-attempt1"), log("planretry"), log("shared"))
    appearance = json.loads(log("appearance"))
    appearance["cases"].sort(key=lambda row: (row["status"] is None, row["id"], row["key"]))
    require(appearance == APPEARANCE_PROBE, "Rust 外观请求兼容性结果变化，请复查")
    portable = [json.loads(line) for line in log("portable").splitlines() if line.startswith("{")]
    require(portable == [PORTABLE_UPGRADE], "跨版本静态资源构建与基线不符")
    marker = {
        "browser": [
            "PASS shared login, explicit replacement",
            "PASS light/dark login",
            "PASS public issue links",
            "PASS weak-network logout",
            "PASS shared reader",
            "PASS Windows target workspace",
            "PASS touch landscape",
            "PASS keyboard-height attachment preview",
            "PASS mobile send hint",
        ],
        "quality": [
            "test:auth-baseline",
            "test:interaction-performance",
            "test:interaction-latency",
            "test:accessibility",
            "test:timeline",
            "PASS bounded identity/startup baseline",
            "PASS immediate dismissal",
            "Verified narrowScan",
        ],
        "clean-build": [
            "All checks passed!",
            "245 files already formatted",
            "All matched files",
            "--noUnusedParameters",
            "✓ built",
            "PASS local clean-build size budgets",
        ],
        "budget": ["PASS local request budgets"],
        "web-domain": ["PASS identity migration budget: 19 calls/references in 17 sites"],
        "shared": [
            "chromium PASS HTTPS simultaneous login, reload and logout",
            "webkit PASS HTTPS simultaneous login, reload and logout",
            "chromium PASS HTTPS WSS SSH PTY",
            "webkit PASS HTTPS WSS SSH PTY",
            "PASS: probe detects missing WSS delivery",
            "PASS: one-target failure",
            "PASS: event stream registration released",
        ],
        "isolated": ["PASS: isolated installed Codex App Server"],
        "contract": ["HTTP v2 contract matches the baseline", "PASS local clean-build size budgets"],
        "exports": [
            "PASS unchanged " + p
            for p in ["docs/api-v2.json", "docs/events-v2.json", "frontend/src/generated-api-v2.ts"]
        ],
        "schema": [
            "0.180.0",
            "PASS: 24 RPC methods, 4 server requests, 13 notifications and 21 field contracts",
        ],
        "smoke": [
            "PASS: 113 stock",
            "PASS: 17 typed",
            "PASS: 43 v2",
            "PASS: isolated Windows/macOS",
            "PASS: Chromium chat",
            "PASS: isolated official App Server",
        ],
        "native": [
            "PASS: response and native resolution",
            "PASS: native approval replay",
            "PASS: native turn/start",
            "PASS: native history",
            "PASS: 18 v2",
        ],
        "openssh": ["PASS: isolated OpenSSH", "PASS: OpenSSH SFTP", "PASS: 13 v2"],
        "portable": [
            "PASS immutable lazy asset, Service Worker, reconnect, scoped draft and new-version tab"
        ],
    }
    for name, flags in marker.items():
        for flag in flags:
            require(flag in log(name), f"缺少运行证据 {name} {flag}")
    for phase in PHASES:
        require(f"PASS workspace phase: {phase} (chromium)" in log("browser"), f"缺少浏览器阶段 {phase}")
    quality = [json.loads(line) for line in log("quality").splitlines() if line.startswith("{")]
    access = [row for row in quality if "violations" in row]
    require(
        len({row["name"] for row in access}) == 10
        and all(row["passes"] > 0 and row["violations"] == [] for row in access),
        "无障碍检查记录缺失或有违规项",
    )
    require(
        Counter((r["scenario"], r["sample"]) for r in quality if "scenario" in r)
        == Counter(
            (name, i)
            for name in ["fast", "120ms", "150ms", "150ms-slow-peer", "active-first"]
            for i in range(1, 4)
        ),
        "身份时序样本不完整",
    )
    require(
        any(r.get("inlineBurstReads") == 0 and r.get("inlineDraftPreserved") for r in quality),
        "交互性能验证不完整",
    )
    for device in ["desktop", "mobile"]:
        timeline = [r for r in quality if r.get("engine") == "chromium" and r.get("device") == device]
        require(
            len(timeline) == 3
            and any(r.get("switching", {}).get("subscribed") == 20 for r in timeline)
            and any(r.get("reading", {}).get("ordered") for r in timeline)
            and any(r.get("count") == 100 and "paintP95" in r and "echoP95" in r for r in timeline),
            f"时间线检查缺失 {device}",
        )
    rec = json.loads(log("recovery"))
    require(len(rec["checks"]) == 10 and rec["source"] == rec["destination"] == "Linux", "恢复实测结果待核")
    samples = [json.loads(row) for row in log("samples").splitlines()]
    require(
        Counter((r["group"], r["i"], "delta" in r) for r in samples)
        == Counter((g, i, t) for g in (1, 2, 3) for i in range(-5, 100) for t in (True, False)),
        "合成渲染样本数异常",
    )
    soak = json.loads(read(run_dir / "asgi-slow.json"))
    require(soak["complete"] and not soak["errors"] and soak["observer"] == "ASGI", "短时测试不完整")
    require(
        soak["durationSeconds"] == 300
        and soak["elapsedSeconds"] >= 300
        and (soak["users"], soak["targets"], soak["browserClients"]) == (5, 10, 10)
        and (soak["faultIntervalSeconds"], soak["restartEvery"], soak["slowTargetMs"]) == (30, 4, 250)
        and (soak["counts"]["faults"], soak["counts"]["runtimeRestarts"]) == (7, 2),
        "短时测试参数或注入次数与批次不符",
    )
    delivery = soak["delivery"]
    require(
        not any(delivery[k] for k in ("duplicates", "timeouts", "unexpected", "pending"))
        and (delivery["expected"], delivery["matched"], delivery["coalesced"]) == (880, 600, 280)
        and delivery["expected"] == delivery["matched"] + delivery["coalesced"],
        "投递统计异常",
    )
    return {
        "main": BASE["main"],
        "rust": BASE["rust"],
        "day": "2026-12-27",
        "environment": "Linux x86_64，Python 3.13，Node.js 22，Codex CLI 0.180.0",
        "definitions": {k: {"count": len(v), "sha256": digest(v)} for k, v in sorted(sites.items())},
        "skipped": sorted(p for p, n in sites["PY"].items() if n in skipped),
        "tapExecutions": executions,
        "receiptAttempts": attempts,
        "appearanceCompatibility": {"compatible": False, **appearance},
        "portableUpgrade": portable[0],
        "tapExpansion": {
            ref: count for ref, count in sorted((counts["WEB"] + counts["WSUI"]).items()) if count > 1
        },
        "soak": {
            k: soak[k]
            for k in ["elapsedSeconds", "users", "targets", "browserClients", "counts", "delivery", "errors"]
        },
        "checks": sorted(
            marker.keys()
            | {
                "python",
                "rust",
                "worker",
                "workspace",
                "asgi",
                "recovery",
                "samples",
                "appearance",
                "shared-attempt1",
                "planretry",
            }
        ),
        "accessibilityIncomplete": sorted(
            {item["id"] for row in access for item in row.get("incomplete", [])}
        ),
    }


def records():
    result = {}
    for code, side, environment, status, command, note in table("runs.psv", 6):
        require(code not in result, code)
        result[code] = [side, environment, status, command, note]
    return result


class Evidence:
    def __init__(self, ledger):
        self.ledger = ledger
        self.results = data = json.loads(read(RESULT))
        self.runs = records()
        for field in ("main", "rust"):
            require(data[field] == BASE[field], "证据与源码提交不同，必须重新校验")
        expected = definitions()
        require(set(data["definitions"]) == set(expected), "发现新的用例集")
        for runner, sites in expected.items():
            info = data["definitions"][runner]
            require(info == {"count": len(sites), "sha256": digest(sites)}, f"测试定义变化 {runner}")
        self.skipped = set(data["skipped"])
        require(self.skipped <= expected["PY"].keys() and len(self.skipped) == 9, "跳过项异常")
        require(
            all(expected["PY"][p].startswith("test_windows_platform.") for p in self.skipped), "跳过平台异常"
        )
        require(data["tapExecutions"] == TAP_EXECUTIONS, "TAP 封存计数变化")
        require(data["receiptAttempts"] == RECEIPT_ATTEMPTS, "跨端探针首轮、定向或重跑证据不符")
        require(data["portableUpgrade"] == PORTABLE_UPGRADE, "跨版本静态资源证据不符")
        require(
            data["appearanceCompatibility"] == {"compatible": False, **APPEARANCE_PROBE},
            "Rust 外观请求不兼容记录不符",
        )
        self.expanded = data["tapExpansion"]
        available = expected["WEB"] | expected["WSUI"] | expected["SW"]
        require(self.expanded.keys() <= available.keys(), "缺少参数化位置")
        for key, runner in [("WEB", expected["WEB"]), ("WSUI", expected["WSUI"] | expected["SW"])]:
            require(
                sum(self.expanded.get(site, 1) for site in runner) == data["tapExecutions"][key],
                "运行计数与位置不匹配",
            )
        self.entries = {f"frontend/tests/workspace/{phase}.mjs": "BROW" for phase in PHASES}
        for key, files in STANDALONE.items():
            for f in files.split():
                self.entries["frontend/tests/" + f + ".mjs"] = key
        for key, files in SCRIPTS.items():
            for f in files.split():
                self.entries["scripts/" + f] = key
        require(
            self.entries.keys() <= paths().keys(), f"测试入口不存在 {self.entries.keys() - paths().keys()}"
        )
        self.imports = defaultdict(set)
        seeds = [(p, k) for p, k in self.entries.items() if p.startswith("frontend/")]
        seeds.extend((s.split(":")[0], r) for r in TAP for s in expected[r])
        for p, r in seeds:
            self.scan_imports(p, r)
        self.bound = defaultdict(list)
        for p, items in ledger.by_file.items():
            for item in items:
                if item.kind != "test" or item.note:
                    continue
                # Only explicit reverse test bindings supplement the behavior's primary references.
                for ref in ledger.ranges[p].get(item.start, ()):
                    self.bound[ref].append((p, item.start))
        self.limits = {}
        for loc, codes, scope, reason in table("evidence-scope.psv", 4):
            p, i = loc.rsplit(":", 1)
            require(p in paths() and i.isdecimal() and scope in {"间接关联", "局部覆盖"}, loc)
            require(self.origin(p, int(i)) == int(i), f"应使用用例首行 {loc}")
            for code in group(codes, ledger.ids):
                key = (code, p, int(i))
                require(key not in self.limits, f"证据范围重复 {key}")
                self.limits[key] = (scope, reason)
        self.used = set()
        self.features = {r[0]: self.feature(r) for r in ledger.rows}
        require(self.used == self.limits.keys(), f"无对应证据 {self.limits.keys() - self.used}")

    def origin(self, p, i):
        test = self.ledger.symbol(p, i, True)
        return test.start if test else i

    def scan_imports(self, p, runner):
        if runner in self.imports[p]:
            return
        self.imports[p].add(runner)
        for rel in re.findall(r"(?:from|import)\s+['\"](\.[^'\"]+\.mjs)['\"]", "\n".join(source(p))):
            child = normpath(join(dirname(p), rel))
            if child in paths() and child.startswith("frontend/tests/"):
                self.scan_imports(child, runner)

    def at(self, p, i):
        item = self.ledger.symbol(p, i, only_test=True)
        if item:
            ref = testcode(p, item.start)
            key = suite(p)
            if ref in self.skipped:
                return [key, "跳过", "需 Windows 本地环境"]
            if key == "SW":
                return ["WSUI+SW", "通过", "工作台内通过，另单独复验"]
            if key == "RCPT":
                return [key, "套件通过", "首轮计划同步超时，定向复测和五项整组重跑通过"]
            count = self.expanded.get(ref, 1)
            if count > 1:
                return [key, "参数组通过", f"按标题的唯一最长固定前缀匹配 {count} 项"]
            return [key, "通过", "按 TAP 标题关联" if key in TAP else "按模块及测试名称关联"]
        if p in self.entries:
            key = self.entries[p]
            if key == "RCPT":
                return [key, "套件通过", "五项重跑通过，首轮计划同步超时，未独立归因到单条断言"]
            return [key, "套件通过", "仅确认所在脚本，未归因到单条断言"]
        if p in self.imports:
            return ["+".join(sorted(self.imports[p])), "间接关联", "引入的辅助模块，未独立核验该分支"]
        if p.startswith(("tests/", "rust/")):
            return ["PY" if p.startswith("tests/") else "RS", "间接关联", "引用在测试声明之外，未归因到单例"]
        return ["", "未运行", "有来源，未确认本次运行"]

    def feature(self, row):
        refs = list(locations(12, row[12]))
        links = refs.copy()
        seen = {(p, case.start if (case := self.ledger.symbol(p, i, True)) else i) for p, i in refs}
        links.extend(x for x in self.bound[row[0]] if x not in seen)
        levels = []
        details = []
        for p, i in links:
            key, outcome, explanation = self.at(p, i)
            link = row[0], p, self.origin(p, i)
            if link in self.limits:
                self.used.add(link)
                scope, reason = self.limits[link]
                if scope == "间接关联" and outcome in {"通过", "参数组通过", "套件通过"}:
                    outcome = "间接关联"
                explanation = reason
            details.append([p, i, key, outcome, explanation, (p, i) not in refs])
            levels.append(outcome)
        if not links:
            grade = "无直接测试"
        elif set(levels) & {"通过", "参数组通过"}:
            grade = "用例通过"
        elif "套件通过" in levels:
            grade = "仅套件通过"
        elif "跳过" in levels:
            grade = "平台跳过"
        elif "间接关联" in levels:
            grade = "仅间接关联"
        else:
            grade = "未运行"
        return [grade, details]


if __name__ == "__main__":
    import argparse
    from ledger import Ledger
    from catalog import load

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--verify-logs",
        action="store_true",
        help="Compare original private logs to the frozen evidence batch.",
    )
    opts = ap.parse_args()
    if opts.verify_logs:
        require(collect() == json.loads(read(RESULT)), "运行批次与封存证据不符")
    proof = Evidence(Ledger(load()))
    print("Feature evidence", Counter(grade for grade, records in proof.features.values()))
