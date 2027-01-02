"""Attach sanitized, pinned test evidence, keeping test definitions and executions distinct."""

from collections import Counter, defaultdict
from functools import cache
import hashlib
import json
from pathlib import Path
from posixpath import dirname, join, normpath
import re

from catalog import index, locations, paths, source
from common import BASE, DOC, WORK, git, read, require
from ledger import group, table

RESULT = DOC / "results.json"
TAP = {"WEB": "web-domain", "WSUI": "workspace-domains", "SW": "worker"}
TAP_EXECUTIONS = {"WEB": 202, "WSUI": 374, "SW": 1}
TOUCH_SITE = "frontend/tests/workspace/session-selection.mjs:109"
TOUCH_TIMEOUT = "session-selection.mjs:191:13"
PREVIOUS_MAIN = "7fa96714d54d730f1570d2d35424c5fe467e33a7"
EARLIER = {
    "main": "3e168c4a9ef2823a4bfc2e56483a28da658ba13c",
    "rust": "7632e88863b6398a95fdb1135be60ec3ed4ed2d8",
    "logs": ["workspace", "touch", "touch-series", "wsui-repeat"],
}
MOBILE = "frontend/tests/workspace/mobile-interactions.mjs"
PORTABLE_UPGRADE = {"commit": BASE["main"], "previousCommit": PREVIOUS_MAIN, "retained": 28}
PREDECESSOR_CHECK = {
    "id": "F24-161",
    "chain": ["427337c0b49abecf028c422afda2b1af59576fa2", PREVIOUS_MAIN, BASE["main"]],
    "rawMatch": True,
    "stampedMatch": True,
    "rejected": [
        "old_commit",
        "old_digest",
        "baseline_digest",
        "missing",
        "duplicate",
        "other_build",
        "other_position",
        "extra_byte",
    ],
    "unchanged": True,
}
ENGINES = ("chromium", "webkit", "firefox")
RECEIPT_ATTEMPTS = {engine: {"tests": 6, "passed": 6} for engine in ENGINES}
ORDER_METHOD = "PATCH /api/v2/session-order"
ORDER_PROBE = [
    {
        "targets": n,
        "gesture": gesture,
        "status": 405,
        "stub": False,
        "rereads": n,
        "reversed": True,
        "restored": True,
        "unchanged": True,
    }
    for n in (1, 2)
    for gesture in ("keyboard", "drag")
]
OFFLINE_UPGRADE = [
    {"source": version, "personal": personal, "exit": 0 if 21 <= version <= 24 else 1}
    | (
        {"schema": 25, "backupVerified": True, "isolated": True, "overwriteRefused": True}
        if 21 <= version <= 24
        else {}
    )
    for version in range(20, 26)
    for personal in (False, True)
]
ROUTE_PROBE = {
    "tested": BASE["operations"],
    "deviations": {ORDER_METHOD: 405},
}
LIMIT_PROBE = [
    {"id": feature, "case": name, "passed": True, "status": status, "unchanged": True, "noWake": True}
    for feature, name, status in (
        ("F21-120", "before_read", 409),
        ("F21-120", "during_read", 503),
        ("F21-121", "cached_scope", 409),
        ("F21-123", "hidden_order", 409),
        ("F21-123", "hidden_ranks", 409),
        ("F21-126", "last_observation", 409),
        ("F21-126", "last_signed_out", 409),
        ("F21-130", "rank_overflow", 409),
    )
] + [
    {
        "id": "F21-131",
        "case": "legacy_slot",
        "passed": True,
        "status": 200,
        "newFirst": True,
        "hiddenUnmoved": True,
    }
]
EXTRA_BROWSER = {engine: {"tests": 17, "passed": 16, "cdpSkipped": 1} for engine in ENGINES[1:]}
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
    "SUPP": "test-rust-server.py rust-browser.mjs rust_stubs.py rust_cli.py rust_contract.py rust_fixture.py",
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


def tap_counts(log, sites, *, failed=()):
    # A registration in a loop is counted once in the source, many times in TAP.
    # Accept only unambiguous literal matches or a unique longest constant prefix.
    tests = re.findall(r"^# Subtest: (.+)$", log, re.M)
    totals = re.findall(r"^# tests (\d+)$", log, re.M)
    passes = re.findall(r"^# pass (\d+)$", log, re.M)
    failures = re.findall(r"^# fail (\d+)$", log, re.M)
    require(
        tests == re.findall(r"^(?:not )?ok \d+ - (.+)$", log, re.M)
        and len(set(tests)) == len(tests) == sum(map(int, totals))
        and totals == [str(int(a) + int(b)) for a, b in zip(passes, failures, strict=True)]
        and sum(map(int, failures)) == len(failed)
        and re.findall(r"^not ok \d+ - (.+)$", log, re.M) == [sites[ref] for ref in failed]
        and len(totals) == len(re.findall(r"^# duration_ms [\d.]+$", log, re.M)),
        "TAP 收口异常",
    )
    require(not re.search(r"^# (?:cancelled|skipped|todo) [1-9]", log, re.M), "存在取消、跳过或待办用例")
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


def touch_attempts(sites, log):
    """Keep the original full run separate from retries and the independent paging check."""
    case = {TOUCH_SITE: sites[TOUCH_SITE]}
    all_sites = sites | definitions()["SW"]
    first = tap_counts(log("workspace"), all_sites, failed=(TOUCH_SITE,))
    require(sum(first.values()) == TAP_EXECUTIONS["WSUI"], "历史串行批次缺少用例")
    require(
        TOUCH_TIMEOUT in log("workspace") and "Timeout 5000ms exceeded" in log("workspace"),
        "原工作台超时点已变化",
    )
    tap_counts(log("touch"), case)
    samples = log("touch-series").split("TAP version 13\n")
    require(len(samples) == 11 and not samples[0], "定向重复次数不符")
    failed = 0
    for sample in samples[1:]:
        timeout = TOUCH_TIMEOUT in sample and "Timeout 5000ms exceeded" in sample
        tap_counts(sample, case, failed=(TOUCH_SITE,) if timeout else ())
        failed += int(timeout)
    require(failed == 1, "工作台手势重复观察已变化")
    paging = [json.loads(line) for line in log("paging-order").splitlines()]
    require(len(paging) == 2, "缺少历史分页对照")
    for n, record in enumerate(paging):
        require(
            record["rows"] == 3 + n
            and record["fixedThreeMatch"] == (not n)
            and record["pinnedAfterReload"]
            and record["writes"] == 1
            and record["status"] == 200
            and (record["historyReads"] > 0) == bool(n),
            "历史分页与触摸排序对照不符",
        )
    domains = re.findall(
        r"^import '\./workspace/([^']+\.mjs)'$",
        "\n".join(source("frontend/tests/workspace-domains.mjs")),
        re.M,
    )
    require(len(set(domains)) == len(domains) == 34, "整组分文件重跑范围变化")
    for run in ("wsui-repeat", "workspace-domains", "serial-current"):
        require(
            sorted(re.findall(r"^# Subtest: (.+)$", log(run), re.M))
            == sorted(re.findall(r"^# Subtest: (.+)$", log("workspace"), re.M)),
            f"与历史串行整组用例不一致 {run}",
        )
    rerun = tap_counts(log("wsui-repeat"), all_sites)
    require(rerun == first, "复跑未覆盖全部用例")
    serial = tap_counts(log("serial-current"), all_sites)
    require(serial == first, "本轮串行工作台范围变化")
    return {
        "site": TOUCH_SITE,
        "earlierBatch": EARLIER,
        "firstFull": {"passed": 373, "failed": 1},
        "targeted": {"passed": 1},
        "series": {"passed": 10 - failed, "failed": failed},
        "paging": paging,
        "byFile": {"files": len(domains), "passed": sum(rerun.values()), "failed": 0},
        "currentSerial": {"passed": sum(serial.values()), "failed": 0},
    }


def receipt_attempts(sites, log):
    """Count each declaration once, retaining the execution evidence for each engine."""
    require(
        len(sites) == 6 and "BrowserProbe.test_session_order_between_mobile_and_desktop" in sites.values(),
        "跨端探针定义变化",
    )
    for engine in ENGINES:
        text = log("shared" if engine == "chromium" else "more-" + engine)
        summaries = re.findall(r"^Ran (\d+) tests? in [\d.]+s\s+(\S[^\n]*)$", text, re.M)
        require(summaries == [(str(len(sites)), "OK")], f"跨端探针未通过 {engine}")
        if engine != "chromium":
            executed = re.findall(r"^test_\w+ \(__main__\.(BrowserProbe\.test_\w+)\)", text, re.M)
            require(sorted(executed) == sorted(sites.values()), f"未完整执行跨端探针 {engine}")
    return RECEIPT_ATTEMPTS


def check_timeout(cases):
    first, second = cases
    for row in cases:
        require(
            row["id"] == "F21-120"
            and all(
                row[k] is True for k in ("passed", "rejectedUnchanged", "rejectedNoWake", "slotsReleased")
            ),
            "跨目标排序未释放名额或存在部分写入",
        )
    require(
        first["case"] == "total_deadline"
        and first["status"] == 503
        and 19900 <= first["elapsedMs"] < 23000
        and first["singleTargetPhases"] == 4
        and first["cancelledLastRecheck"]
        and first["readbackUnchanged"],
        "聚合排序超时边界异常",
    )
    require(
        second["case"] == "shared_slots"
        and second["status"] == second["busyReadStatus"] == 429
        and second["waitMs"] >= 740
        and second["writeRetryAfter"] is False
        and second["readRetryAfter"] == 1
        and second["freeReadStatus"] == second["reverseStatus"] == 200,
        "排序名额与读请求退避边界异常",
    )


def supplementary(log):
    """Preserve the failed compatibility gate alongside the successful independent exercises."""
    smoke = log("smoke")
    require(
        "PASS: HTTPS, cookies, password rotation, device isolation, CLI checks and port conflict" in smoke
        and "rust_stubs.py" in smoke
        and smoke.rstrip().endswith("AssertionError: ('PATCH', '/api/v2/session-order', 405)"),
        "原版 Rust 回归结果或中止位置已变化，需重新评估",
    )
    # Child browser output can precede the parent's buffered JSON summary.
    (routes,) = [json.loads(line) for line in log("supplement").splitlines() if line.startswith("{")]
    orders = [json.loads(line) for line in log("order").splitlines()]
    upgrades = [json.loads(line) for line in log("upgrade").splitlines()]
    limits = json.loads(log("limits-extended"))["cases"]
    timeout = json.loads(log("timeout"))["cases"]
    check_timeout(timeout)
    require(routes == ROUTE_PROBE, "原版路由对照失败")
    require(orders == ORDER_PROBE, "排序兼容性复现结果变化")
    require(upgrades == OFFLINE_UPGRADE, "离线升级验证结果变化")
    require(limits == LIMIT_PROBE, "排序边界验证结果变化")
    return {
        "stockSmoke": "failed",
        "anonymous": routes,
        "order": orders,
        "offlineUpgrade": upgrades,
        "limits": limits,
        "timeout": timeout,
    }


def collect():
    """Import a completed local evidence batch. Raw files are never copied to the report."""

    run_dir = WORK / "runs" / BASE["rust"]
    changes = git("diff", "--name-only", EARLIER["main"], BASE["main"]).splitlines()
    require(
        changes
        == [
            "docs/release-checklist.md",
            "docs/usr-local-deployment-handoff.md",
            MOBILE,
            "scripts/portable-bundle-smoke.py",
            "tests/test_build_diagnostics.py",
        ]
        and git("rev-parse", BASE["rust"] + "^1") == EARLIER["rust"]
        and git("rev-parse", EARLIER["rust"] + "^2") == EARLIER["main"],
        "追加提交范围已变化，复核历史触摸记录的来源",
    )

    @cache
    def log(name):
        batch = EARLIER["rust"] if name in EARLIER["logs"] else BASE["rust"]
        return read(WORK / "runs" / batch / "logs" / (name + ".log"))

    sites = definitions()
    py = log("python")
    matches = re.findall(r"^(test_\w+) \((test_\w+\.[\w.]+)\)(?:\n[^\n]+?)? \.\.\. (ok|skipped)", py, re.M)
    require(
        len(matches) == len(sites["PY"]) and {b for _, b, _ in matches} == set(sites["PY"].values()),
        "unittest 定义与执行不符",
    )
    skipped = {n for _, n, state in matches if state == "skipped"}
    require(
        re.search(rf"Ran {len(sites['PY'])} tests in [\d.]+s\s+OK \(skipped=9\)\s*\Z", py)
        and len(skipped) == 9,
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
        k: tap_counts(
            log(v),
            sites[k] | sites["SW"] if k == "WSUI" else sites[k],
        )
        for k, v in TAP.items()
    }
    executions = {key: sum(group.values()) for key, group in counts.items()}
    require(executions == TAP_EXECUTIONS, "前端 TAP 结果异常")
    touch = touch_attempts(sites["WSUI"], log)
    mobile = {k: v for k, v in sites["WSUI"].items() if k.startswith(MOBILE + ":")}
    draft = {name: sum(tap_counts(log("draft-" + name), mobile).values()) for name in ENGINES}
    require(len(mobile) == 3 and set(draft.values()) == {3}, "手机手势复测范围异常")
    diagnostics = log("diagnostics")
    require(
        re.search(r"^Ran 27 tests in [\d.]+s\s+OK$", diagnostics, re.M)
        and re.search(
            r"^test_packaged_predecessor_only_allows_its_exact_build_stamp .* \.\.\. ok$", diagnostics, re.M
        ),
        "前版打包校验缺少实测记录",
    )
    attempts = receipt_attempts(sites["RCPT"], log)
    extra = supplementary(log)
    for engine in ENGINES[1:]:
        extra_suite = log("more-" + engine)
        require(
            re.findall(r"^# (tests|pass|fail|skipped|cancelled|todo) (\d+)$", extra_suite, re.M)
            == [
                ("tests", "17"),
                ("pass", "16"),
                ("fail", "0"),
                ("cancelled", "0"),
                ("skipped", "1"),
                ("todo", "0"),
            ]
            and extra_suite.count("# SKIP Chromium CDP") == 1
            and "not ok " not in extra_suite,
            f"菜单与排序增补验证异常 {engine}",
        )
    appearance = json.loads(log("appearance"))
    appearance["cases"].sort(key=lambda row: (row["status"] is None, row["id"], row["key"]))
    require(appearance == APPEARANCE_PROBE, "Rust 外观请求兼容性结果变化，请复查")
    portable = [json.loads(line) for line in log("portable").splitlines() if line.startswith("{")]
    require(portable == [PORTABLE_UPGRADE], "跨版本静态资源构建与基线不符")
    predecessor = json.loads(log("predecessor"))
    require(predecessor == PREDECESSOR_CHECK, "跨版本打包首页与原始首页对照不符")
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
            "251 files already formatted",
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
        "supplement": [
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
        "touchAttempts": touch,
        "mobileChecks": draft,
        "packagingChecks": 27,
        "receiptAttempts": attempts,
        "extraBrowser": EXTRA_BROWSER,
        "supplementary": extra,
        "appearanceCompatibility": {"compatible": False, **appearance},
        "portableUpgrade": portable[0],
        "predecessor": predecessor,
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
                "workspace-domains",
                "serial-current",
                "diagnostics",
                "predecessor",
                *("draft-" + engine for engine in ENGINES),
                "paging-order",
                "asgi",
                "recovery",
                "samples",
                "appearance",
                "more-webkit",
                "more-firefox",
                "order",
                "upgrade",
                "limits-extended",
                "timeout",
                "smoke",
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
        require(
            data["mobileChecks"] == {engine: 3 for engine in ENGINES}
            and data["packagingChecks"] == 27
            and self.runs["DRAFT"][2] == self.runs["PACKTEST"][2] == "通过",
            "追加复测结果不符",
        )
        touch = data["touchAttempts"]
        require(
            touch["site"] == TOUCH_SITE
            and touch["earlierBatch"] == EARLIER
            and touch["currentSerial"] == {"passed": 374, "failed": 0}
            and touch["firstFull"] == {"passed": 373, "failed": 1}
            and touch["byFile"] == {"files": 34, "passed": 374, "failed": 0}
            and self.runs["WSREPEAT"][2] == "通过"
            and touch["series"] == {"passed": 9, "failed": 1}
            and touch["targeted"] == {"passed": 1}
            and self.runs["WSPREV"][2] == "未通过"
            and self.runs["WSUI"][2] == self.runs["WSSERIAL"][2] == "通过"
            and [(x["rows"], x["fixedThreeMatch"], x["pinnedAfterReload"]) for x in touch["paging"]]
            == [(3, True, True), (4, False, True)],
            "触摸排序失败和独立对照记录不符",
        )
        require(data["receiptAttempts"] == RECEIPT_ATTEMPTS, "三种浏览器的跨端探针结果不符")
        require(data["extraBrowser"] == EXTRA_BROWSER, "跨引擎会话菜单与排序记录不符")
        check_timeout(data["supplementary"]["timeout"])
        require(
            data["supplementary"]
            == {
                "stockSmoke": "failed",
                "anonymous": ROUTE_PROBE,
                "order": ORDER_PROBE,
                "offlineUpgrade": OFFLINE_UPGRADE,
                "limits": LIMIT_PROBE,
                "timeout": data["supplementary"]["timeout"],
            },
            "原版接口回归或补充观察记录不符",
        )
        require(
            self.runs["SMOKE"][2] == "未通过" and self.runs["ORDER"][2] == "证实不兼容",
            "原版回归或排序失败未保留",
        )
        require(data["portableUpgrade"] == PORTABLE_UPGRADE, "跨版本静态资源证据不符")
        require(
            data["predecessor"] == PREDECESSOR_CHECK and self.runs["STAMP"][2] == "通过",
            "旧包首页验证记录不符",
        )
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
            if ref == TOUCH_SITE:
                return [
                    "WSUI+WSSERIAL+WSPREV+TOUCH+WSREPEAT",
                    "复测有波动",
                    "本轮串行与分文件均通过。3e168c4a 曾在固定三行断言处超时，连续十次中九次通过。独立验证有历史页时为四行，两条置顶顺序正确",
                ]
            if p == MOBILE:
                return ["WSUI+DRAFT", "通过", "本轮工作台及三种浏览器定向复验均通过，重复执行不累加"]
            if key == "SW":
                return ["WSUI+SW", "通过", "工作台内通过，另单独复验"]
            if key == "RCPT":
                return [key, "套件通过", "六项跨端探针在三个引擎上通过，按一次声明登记"]
            count = self.expanded.get(ref, 1)
            if count > 1:
                return [key, "参数组通过", f"按标题的唯一最长固定前缀匹配 {count} 项"]
            return [key, "通过", "按 TAP 标题关联" if key in TAP else "按模块及测试名称关联"]
        if p in self.entries:
            key = self.entries[p]
            if key == "RCPT":
                return [key, "套件通过", "三种引擎分别完成六项探针，未独立归因到单条断言"]
            if key == "SUPP":
                if p == "scripts/test-rust-server.py" and 154 <= i <= 168:
                    return ["SMOKE", "间接关联", "启动检查已执行，原版整组在新接口处停止，不能按套件通过登记"]
                if p == "scripts/rust_stubs.py" and i < 72:
                    return ["SMOKE", "间接关联", "原版路由核验在 PATCH /api/v2/session-order 收到 405 后停止"]
                return [key, "套件通过", "独立补测已完成，原版 Rust 整组在新路由处失败，未按整组通过统计"]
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
