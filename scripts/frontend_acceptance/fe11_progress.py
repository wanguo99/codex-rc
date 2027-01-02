"""Rebuild the FE11.10 ledger from verified exports. No FE10 verdict is an input.

The directory contains three fe11_browser.py --observations exports and
fe11_paging.py verifications (review-ENGINE.jsonl and paging-ENGINE.jsonl),
the complete ui.jsonl delta audit, services-{b,d}.json and move-{b,d}.json
from the two delta service verifiers, and the services-only comparison.
All tests and service directories stay private. Output is deterministic.
"""

import argparse
import csv
import json
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path

from fe11_browser import CONFLICT, green_tap
from fe11_comparison import coverage, summary
from fe11_current import changes
from fe11_delta_review import INDEX, requirements
from fe11_delta_run import ASSETS, COMMIT, EIGHT, SEVEN, SOURCE
from fe11_locations import interaction_locations
from fe11_mobile_preferences import check_probes
from fe11_snapshot import CURRENT, FIRST, LIVE, PRODUCT, encoded, inventory_digest, progress_views, tables
from fe11_tail_services import BINARIES as FOLLOWUP_BINARIES
from fe11_tail_services import TEN, TENTH_MANIFEST
from fe12_progress import fe11_bytes
from matrix import BOOK, PROGRESS, ROOT, index, require

ENGINES = ("chromium", "firefox", "webkit")
DIAGNOSTICS = "frontend-fe11-diagnostics.jsonl"
DIAGNOSTICS_DIGEST = "4d3f1552cc32c882ff9ff6fc3ec9b366646f295bcd5e2d41c8d867ba37f53284"
DIAGNOSTIC_IDS = {"W14-049", "W24-098", "W24-789", "W24-790", "W24-792"}
MOBILE = "frontend-fe11-mobile.jsonl"
MOBILE_DIGEST = "1a7db9cbaebf155476f323007246bc5f6ae8fcf4071e63232b0864c4de9b80f0"
MANIFEST = "0444e92ddb5c289577dfdabc390b9cc1aa78e6325765cf48d2bd58399a061f6f"
MAIN_MANIFEST = "d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2"
BINARIES = dict(
    C="5538fe8a6186d49eb5f7853ead6db7adb20d6fbe69a7b72605a1e2e4f43022f0",
    D="057981fac2131efece426e13108d3ea946b241c78a627223939498751e613e7e",
)
CORRECTED = {"W14-004", "W14-008", "W18-297"}
FOLLOWUP = "frontend-fe11-tenth.jsonl"
PROOF = "frontend-fe11-results.jsonl"
PAIRS = "frontend-fe11-services.jsonl"
STAGE = "FE11.10"
VERIFIED = "已验证通过"
PARTIAL = "部分验证"
STATIC = "仅静态核对"
GAP = "存在功能差距"


def jsonl(file):
    rows = list(map(json.loads, file.read_bytes().splitlines()))
    require(rows, f"Empty file {file.name}")
    return rows[0], rows[1:]


def read_web(inputs, engine, definitions):
    header, rows = jsonl(inputs / f"review-{engine}.jsonl")
    require(
        header["engine"] == engine
        and header["commit"] == COMMIT
        and header["inventory"] == CURRENT
        and header["assets"] == ASSETS
        and header["source"] == SOURCE,
        "Wrong browser candidate",
    )
    suites = [r for r in rows if r.get("record") == "suite"]
    runs = index(suites)
    require(
        runs
        and all(
            r["engine"] == engine and r["id"] == r["sha256"][:16] and "observations" in r for r in suites
        ),
        "Wrong engine or missing observations",
    )
    items = index(r for r in rows if r.get("record") != "suite")
    require(items.keys() == definitions.keys(), "Incomplete W set")
    for key, item in items.items():
        if "successors" in item:
            require(item["successors"] == definitions[key]["successors"], "Successor mismatch")
            continue
        require(bool(item["direct"]) != bool(item["review"]), "Unclassified result")
        for kind in item["direct"]:
            require(kind not in item["support"] and item["hits"][kind], "Supporting check only")
            for run, site in item["hits"][kind]:
                require(run in runs and site and ":" in site, "No run for assertion")
    page, extras = jsonl(inputs / f"paging-{engine}.jsonl")
    require(
        page["commit"] == COMMIT
        and page["engine"] == engine
        and page["source"] == header["source"]
        and len(index(extras)) == 7,
        "Wrong paging input",
    )
    for row in extras:
        require(row["commit"] == COMMIT and row["engine"] == engine and row["checks"], "Wrong paging check")
        items[row["id"]]["paging"] = row["checks"]
    return items, dict(
        header=header,
        runs=[{k: v for k, v in r.items() if k not in ("observations", "ambiguous")} for r in suites],
        paging=page,
    )


def read_delta(inputs, changed):
    header, rows = jsonl(inputs / "ui.jsonl")
    require(
        header["commit"] == COMMIT
        and header["sha256"] == INDEX
        and not header["rowsMissingUI"]
        and not header["companionsMissingUI"]
        and set(header["runs"]) == set(ENGINES),
        "Delta UI review incomplete",
    )
    items = index(rows)
    require(items.keys() == changed.keys(), "Delta does not cover each changed F/W")
    delta = {}
    for row in rows:
        counts = {}
        for engine in ENGINES:
            info = row["ui"][engine]
            require(info["observed"] == info["required"] and not info["missing"], "Missing UI check")
            counts[engine] = info["observed"]
        delta[row["id"]] = dict(ui=counts)
    for g in "BD":
        result = json.loads((inputs / f"services-{g.lower()}.json").read_bytes())
        move = json.loads((inputs / f"move-{g.lower()}.json").read_bytes())
        for data in (result, move):
            require(
                data["commit"] == COMMIT and data["index"] == INDEX and not data["partial"], "Wrong delta run"
            )
            require(data["snapshot"]["manifestSha256"] == MANIFEST, "Wrong service build")
        require(
            result["snapshot"]["group"] == g
            and (g == "B" or result["snapshot"]["rustSha256"] == BINARIES[g]),
            "Wrong service group",
        )
        require(
            move["group"] == g
            and move["movementSource"] == SEVEN
            and all(t["status"] == "pass" and t["w"] == ["W18-567"] for t in move["trials"].values())
            and move["complete"] == 18
            and move["counts"] == {"pass": 6}
            and len(move["trials"]) == 6,
            "Incomplete W18-567 replay",
        )
        subset = index(result["rows"])
        require(
            subset.keys() == {k for k, r in items.items() if r["serviceChecks"]}, "Unreviewed delta services"
        )
        for key, row in subset.items():
            require(row["requirements"] == items[key]["serviceChecks"], "Service requirements differ")
            statuses = {}
            for name, obs in row["observations"].items():
                status = obs["status"]
                if status == "historical-replay-required":
                    require(key in ("W18-567", "F15-015"), "Unknown companion")
                    statuses.update({n: "observed" for n in move["trials"]})
                else:
                    require(status in ("observed", "gap", "failed"), "Incomplete service input")
                    statuses[name] = status
            require(statuses, "Empty service requirement")
            delta[key][g] = dict(Counter(statuses.values()))
    return delta


def mobile_delta(file, changed):
    require(sha256(file.read_bytes()).hexdigest() == MOBILE_DIGEST, "Mobile evidence changed")
    _, (current,) = jsonl(file)
    require(
        current["commit"] == EIGHT
        and current["change"] == PRODUCT
        and set(current["items"]) == changed.keys(),
        "Wrong mobile change or ID set",
    )
    runs = current["runs"]
    require(
        runs["service"]["tests"] == 15 and len(runs["store"]["titles"]) == 22,
        "Missing service or store checks",
    )
    for engine in ENGINES:
        require(
            sum(len(runs[f"{engine}-{suite}"]["titles"]) for suite in ("read", "tap", "dock")) == 8,
            "Missing mobile test",
        )
        check_probes(engine, runs[engine + "-probes"]["observations"])
    return {
        k: dict(
            ui=dict.fromkeys(ENGINES, k.startswith("W18-") or k in ("W09-096", "W09-097", "W09-100")),
            source=MOBILE + ":2",
        )
        for k in changed
        if k.startswith("W")
    }


def classify(key, direct, measured, service, delta, needs_service):
    if key in {"W14-004", "W14-008"}:
        return GAP, "第八轮重现折叠浮窗遮住开关，见 R49"
    if key == "W18-297":
        return GAP, "第八轮收起同一审批时会抢回编辑框焦点，见 R50"
    if key == "W11-044":
        return GAP, "Rust 常用目录续页收到不同公开游标，回环时未提示预算限制"
    if key == "W14-049":
        return GAP, "Rust 为重复原生游标生成不同公开值，未能识别回环"
    if key in {"W24-098", "W24-789", "W24-790", "W24-792"}:
        return GAP, "Rust 拒绝新版布局字段，H016 返回 422"
    if key == "W18-567":
        return PARTIAL, "移动焦点专项在两后端完成，旧记录器未记录服务二进制散列"
    if key == "W18-471":
        return PARTIAL, "第八轮已观察，后续第九轮 Chromium 两视口未收齐远端关闭结果"
    if key == "W18-654":
        return PARTIAL, "H080 可先于空详情撤下红点，首次前置断言不稳定"
    if key in {"W09-104", "W22-094"}:
        return PARTIAL, "偏好存储层已验证失效读和补读取消，未收齐跨设备服务结果"
    if key in CONFLICT:
        return PARTIAL, "新版 Shift 组合调整尺寸，旧编号的移动定义待主线核订"
    if key == "W19-700":
        return PARTIAL, "分支清除过期的读取错误，主线清单仍要求保留"
    if delta:
        for group in "BD":
            if delta.get(group, {}).get("gap"):
                return GAP, "新版服务结果未满足预期，详见增量证据"
        if any(delta.get(group, {}).get("failed") for group in "BD"):
            return PARTIAL, "增量服务场景有失败，不能确认全部结果"
        direct = set(delta["ui"]) == set(ENGINES) and all(delta["ui"].values())
        measured |= any(delta["ui"].values())
    if not direct:
        if not measured and not service:
            return STATIC, "未收齐当前版本可归到此编号的运行断言"
        return PARTIAL, "三内核未收齐独立结果断言或仍需审查共用检查"
    if needs_service or (delta and "B" in delta):
        for group in "BD":
            if delta and group in delta:
                if not delta[group].get("observed"):
                    return PARTIAL, "缺少增量接口的完整服务结果"
            else:
                results = service.get(group, {})
                if results.get("negativeSuffix") or results.get("withGap"):
                    return PARTIAL, "存在负向观察或同场景能力差距"
                if not results.get("direct"):
                    return PARTIAL, "前端有运行断言，双后端缺同号直接观察"
                if set(results.get("engines", ())) != set(ENGINES):
                    return PARTIAL, "接口结果未在同一后端集齐三个内核"
    return VERIFIED, "通过范围限本次可复现的合成输入"


def describe(data, group, delta):
    if delta and group in delta:
        return "新版服务专项 " + "，".join(f"{name} {count}" for name, count in delta[group].items())
    labels = {
        "direct": "直接观察",
        "negativeSuffix": "负向观察",
        "withGap": "同场景有差距",
        "engines": "直接观察内核",
    }
    parts = [f"{labels[name]} {len(lines)}" for name, lines in data.get(group, {}).items()]
    return "，".join(parts) or "无本号直接服务观察"


def follow_up(inputs):
    # Retain the eighth build's failures alongside the later, narrower reruns.
    head, rows = jsonl(inputs / "comparison-ten.jsonl")
    require(
        head["commit"] == TEN
        and head["binary"] == FOLLOWUP_BINARIES[TEN]
        and head["manifest"] == TENTH_MANIFEST
        and len(rows) == 96,
        "Wrong follow-up",
    )
    contexts = {}
    for group in "BD":
        selected = [
            (n, row)
            for n, row in enumerate(rows, 2)
            if row["group"] == group and row["name"].startswith("panels-context-")
        ]
        require(
            len(selected) == 6
            and {(r["engine"], r["name"]) for n, r in selected}
            == {(e, "panels-context-" + w) for e in ENGINES for w in ("default", "narrow")}
            and all(r["status"] == "observed" and "W18-297" in r["direct"] for n, r in selected),
            "Incomplete focus replay",
        )
        contexts[group] = [n for n, r in selected]
    logs = {}
    for e in ENGINES:
        raw = (inputs / f"approval-{e}.log").read_bytes()
        log = raw.decode()
        require(
            green_tap(log) == 14
            and log.count("# Subtest: W14-004/008 + W18-584:") == 2
            and log.count(f"# Subtest: W18-276 · W18-277 · {e} ·") == 2,
            "Wrong mobile and approval TAP",
        )
        logs[e] = sha256(raw).hexdigest()
    return contexts, logs


def append_repair(item, proof, contexts, logs):
    key = item["id"]
    focus = key == "W18-297"
    verdict = VERIFIED if focus else PARTIAL
    title = (
        "同一审批收起后保留空编辑框焦点，后续按键只输入文字"
        if focus
        else "通知上移后开关上下沿可点，开关两次不收卡、不进入阅读"
    )
    previous = item["updates"][-1]
    previous["evidence"]["stage"] = "FE11.8"
    checks = [
        "scripts/frontend_acceptance/fe11_approval_input.mjs:118-126"
        if focus
        else "scripts/frontend_acceptance/fe11_mobile_tail.mjs:35-59"
    ]
    if focus:
        checks.extend(f"{FOLLOWUP}:{n}:{g}" for g in "BD" for n in contexts[g])
    proof.append(dict(id=key, commit=TEN, status=verdict, checks=checks, webSha256=logs))
    locations = (
        ["features/interactions/InteractionPanel.vue", "features/interactions/approvals/QuickApproval.vue"]
        if focus
        else ["features/interactions/useDockLayout.ts", "workspace-ui.css"]
    )
    service = (
        "三核双视口均经双设备核验焦点且无审批提交"
        if focus
        else "本次补测只核对触摸和显示，未重验全部订阅语义"
    )
    evidence = dict(
        previous["evidence"],
        stage=STAGE,
        python=service,
        rust=service,
        device="桌面与模拟触摸" if focus else "模拟手机 390 × 820 与 390 × 560",
        references=["frontend-fe11-repairs.md", f"{PROOF}:{len(proof)}"],
    )
    item["updates"].append(
        dict(
            previous,
            commit=TEN,
            status=verdict,
            locations=["frontend/src/" + name for name in locations],
            difference=title,
            remaining="未验证实体设备和真实审批" if focus else service,
            evidence=evidence,
        )
    )
    return verdict


def compile_ledger(inputs):
    require(inventory_digest(BOOK) == LIVE, "Wrong current inventory")
    require(COMMIT == EIGHT, "Set FE11_DELTA_COMMIT to the eighth candidate")
    baseline = tables(BOOK)
    changed = changes(BOOK, baseline, inventory=FIRST)
    mobile = mobile_delta(PROGRESS.parent / MOBILE, changes(BOOK, baseline, since=FIRST))
    require(
        sha256((PROGRESS.parent / DIAGNOSTICS).read_bytes()).hexdigest() == DIAGNOSTICS_DIGEST,
        "Changed pair diagnostics",
    )
    lines = Path(__file__).with_name("fe11_delta_index.tsv").read_text().splitlines()
    aliases = {
        r["alias"]: r["path"]
        for r in csv.DictReader(
            Path(__file__).with_name("fe11_delta_files.tsv").read_text().splitlines(), delimiter="\t"
        )
    }
    implementations = {
        r["id"]: sorted({aliases[a] for a, n in requirements(r["code"])})
        for r in csv.DictReader(lines, delimiter="\t")
    }
    positions = {line.split("\t", 1)[0]: n for n, line in enumerate(lines[1:], 2)}
    require(positions.keys() == changed.keys(), "Changed delta index")
    definitions = index(
        json.loads(line)
        for p in (BOOK / "interactions").glob("*.jsonl")
        for line in p.read_bytes().splitlines()
    )
    contexts, logs = follow_up(inputs)
    previous, updates = progress_views(PROGRESS)
    require(
        all(
            [(u["evidence"]["stage"], u["commit"]) for u in v]
            == ([("FE11.8", EIGHT), (STAGE, TEN)] if k in CORRECTED else [(STAGE, EIGHT)])
            for k, v in updates.items()
        ),
        "Unexpected FE11 update",
    )
    tracked = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", COMMIT], cwd=ROOT, text=True
    ).splitlines()
    files = set(tracked)
    delta = read_delta(inputs, changed) | mobile
    web, meta = {}, {}
    for engine in ENGINES:
        web[engine], meta[engine] = read_web(inputs, engine, definitions)
    pairs = inputs / "comparison-eight.jsonl"
    header, rows = jsonl(pairs)
    require(
        header["binaries"] == BINARIES
        and header["assets"]["A"] == header["assets"]["C"]
        and header["assets"]["A"]["manifestSha256"] == MAIN_MANIFEST
        and header["assets"]["B"] == header["assets"]["D"]
        and header["assets"]["B"]["manifestSha256"] == MANIFEST,
        "Service versions differ",
    )
    require(
        len(rows) == 552
        and header["summary"] == {k: v for k, v in summary(rows).items() if k != "archived"}
        and not any(r["scope"] == "archived" for r in rows),
        "Wrong service set",
    )
    observed = coverage(rows)
    proof = [
        dict(
            record="inputs",
            commit=COMMIT,
            inventory=CURRENT,
            browsers=meta,
            deltaIndex=INDEX,
            mobileSha256=MOBILE_DIGEST,
            diagnosticsSha256=DIAGNOSTICS_DIGEST,
            followUpCommit=TEN,
            followUpIds=sorted(CORRECTED),
            servicesSha256=sha256(pairs.read_bytes()).hexdigest(),
            inputs={
                f.name: sha256(f.read_bytes()).hexdigest()
                for f in sorted(inputs.iterdir())
                if f.is_file() and f.suffix in (".json", ".jsonl")
            },
        )
    ]
    counts = Counter()
    for item in previous:
        if item["life"] != "生效":
            continue
        k = item["id"]
        old = item["updates"][-1]
        definition = definitions[k]
        locations = interaction_locations(k, definition["transport"], old["locations"], files)
        if k in implementations:
            locations = sorted(set(locations) | set(implementations[k]))
        if k in mobile:
            path = "workspace-ui.css" if k.startswith("W18-") else "features/catalog/preferencesStore.ts"
            locations = sorted(set(locations) | {"frontend/src/" + path})
        require(set(locations) <= files, f"Wrong implementation file {k}")
        services = observed.get(k, {})
        candidate = {g: services[g] for g in "BD" if g in services}
        for entry in candidate.values():
            if entry.get("direct"):
                entry["engines"] = sorted({rows[n - 2]["engine"] for n in entry["direct"]})
        detail = {}
        complete = True
        measured = False
        checks = set()
        for engine in ENGINES:
            record = web[engine][k]
            direct = {kind: record["hits"][kind] for kind in record["direct"]}
            if record.get("paging"):
                direct["paging"] = [[meta[engine]["paging"]["sha256"][:16], p] for p in record["paging"]]
            if not direct:
                complete = False
            measured |= bool(record["hits"] or direct)
            for hits in direct.values():
                checks.update(p for _, p in hits)
            detail[engine] = direct or {
                "review": record["review"],
                "related": sum(map(len, record["hits"].values())),
            }
        special = delta.get(k)
        verdict, reason = classify(k, complete, measured, candidate, special, bool(definition["transport"]))
        if special:
            checks.add(special["source"] if k in mobile else f"fe11_delta_index.tsv:{positions[k]}")
        if k in DIAGNOSTIC_IDS:
            checks.update(f"{DIAGNOSTICS}:{n}" for n in (2, 4))
        for group, isolation in candidate.items():
            for n in isolation.get("direct", []):
                checks.add(f"{PAIRS}:{n}:{group}")
        require(verdict != VERIFIED or checks, "No evidence for passing ID")
        row = dict(id=k, commit=COMMIT, status=verdict, checks=sorted(checks), web=detail, service=services)
        if special:
            row["delta"] = special
        proof.append(row)
        refs = ["frontend-fe11.md"]
        if k in {"W14-004", "W14-008"}:
            refs.append("frontend-fe11-repairs.md")
        if k in mobile:
            refs.append("frontend-fe11-mobile.md")
        if k in DIAGNOSTIC_IDS or k in {"W11-044", "W18-471", "W18-567", "W18-654"}:
            refs.append("frontend-fe11-pairs.md")
        if checks:
            refs.append(f"{PROOF}:{len(proof)}")
        evidence = dict(
            stage=STAGE,
            owner=STAGE,
            features=item["features"],
            input="隔离合成输入",
            device="桌面和模拟窄屏按题分列",
            python=describe(services, "B", special),
            rust=describe(services, "D", special),
            realDevice="未测",
            environment=list(ENGINES),
            references=refs,
        )
        item["updates"].append(
            dict(
                date="2026-12-29",
                inventoryCommit=CURRENT,
                commit=COMMIT,
                status=verdict,
                locations=locations,
                difference=("新版交互" if special else "复审") + "，" + reason,
                remaining="未验证真实设备和真实业务" if verdict == VERIFIED else reason,
                evidence=evidence,
            )
        )
        if k in CORRECTED:
            verdict = append_repair(item, proof, contexts, logs)
        counts[verdict] += 1
    require(sum(counts.values()) == 7152 and len(previous) == 7158, "Incomplete ledger")
    proof[0]["totals"] = counts
    return {
        PROOF: b"".join(map(encoded, proof)),
        PROGRESS.name: b"".join(map(encoded, previous)),
        PAIRS: pairs.read_bytes(),
        FOLLOWUP: (inputs / "comparison-ten.jsonl").read_bytes(),
    }, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument(
        "--output", type=Path, help="New private export directory. Without it check tracked files."
    )
    args = parser.parse_args()
    result, counts = compile_ledger(args.inputs)
    if args.output:
        args.output.mkdir(mode=0o700)
    for name, data in result.items():
        if args.output:
            (args.output / name).write_bytes(data)
        else:
            path = PROGRESS.parent / name
            original = fe11_bytes(path) if path == PROGRESS else path.read_bytes()
            require(original == data, "Export differs: " + name)
    if args.output:
        progress_views(args.output / PROGRESS.name)
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
