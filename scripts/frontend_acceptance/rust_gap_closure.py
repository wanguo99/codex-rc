"""Join only the 16 missing FE10.2 Rust links to the official FE10.7 archive.

Run alongside the ledger's source and build checks. This read-only report never
promotes a prerequisite to a direct W result or any refusal to business success.
"""

import argparse
from collections import Counter
import json
import re

from matrix import INVENTORY, PROGRESS, index, require
from pair_evidence import ENGINES, FINAL, PAIR_ARCHIVES, SERVICES, Scenario, read_reports, variants, w_ids
from rust_prerequisite_audit import EXPECTED, audit


ENTRY = "gap_boundaries_pair"
DIRECT = {"W01-003", "W01-004", "W04-022"}
# One actual condition can block several later W. Keep the observed input, too.
GATES = {
    "registration": ("W03-015",),
    "recovery": ("W03-033",),
    "recovery-settings": ("W03-107", "W03-116"),
    "invites": ("W04-080", "W04-081"),
    "bark": ("W24-269", "W24-270", "W24-273", "W24-274"),
    "notice-test": ("W24-285", "W24-286"),
    "policy": ("W24-649",),
}
MODES = {"mouse": {"width": 1360, "height": 840}, "touch": {"width": 390, "height": 844}}
# Bind each marker to its exact measured result. Never rely on an ID prefix alone.
SCOPES = {
    "FE107.bark.blocked": "H038 首读和手动重读均为带设备的占位响应，未显示密钥、启用或移除入口，无 H039 请求",
    "FE107.invites.blocked": "H027 无账号票据，创建用户页未提供邀请方式，H001/H002/H004/H005 零请求",
    "FE107.notice-test.blocked": "H038 占位未提供测试通知按钮，H041 零请求，没有服务接收或双通道失败回执",
    "FE107.policy.blocked": "H027 未授予更新能力，更新页无周期及保存控件，H006 和 H007 均零请求",
    "FE107.recovery-settings.blocked": "H027 未声明找回设置，打开资料并刷新后 H024 和 H025 均零请求",
    "FE107.recovery.blocked": "H027 未声明凭据能力，无找回入口，H023 零请求",
    "FE107.registration.blocked": "H027 未开放注册，指定注册查询也没有创建入口，H026 零请求",
    "FE3.account.scope": "只向隔离服务发出预期写请求，页面没有未捕获错误",
    "W01-003": "已登录实际导航旧工作台成功，规整到根地址，同一账号和设备仍有效",
    "W01-003.blocked": "已登录实际导航旧工作台返回 404，明确打开根地址后同一账号和设备仍有效，未再登录",
    "W01-004": "匿名浏览器实际导航旧登录页后回到登录入口，未提交表单",
    "W01-004.blocked": "匿名浏览器实际导航旧登录页返回 404，未恢复到登录页",
    "W04-022": "当前启用且已改密的普通账号确认提升，H013 一次成功，重开 H008 和面板均为管理员",
    "W04-022.blocked": "当前启用且已改密的普通账号确认提升，H013 一次返回 422，提示后重开 H008 和面板仍为普通角色",
}


def boundary_cases(records):
    snapshot, *pairs = records
    require(
        snapshot["record"] == "snapshot"
        and snapshot["stage"] == "FE10.7"
        and snapshot["inventoryCommit"] == INVENTORY
        and set(snapshot["engines"]) == set(ENGINES)
        and all(snapshot["engines"].values())
        and all(re.fullmatch(r"[0-9a-f]{40}", snapshot[k]) for k in ("commit", "testCommit")),
        "Wrong final snapshot",
    )
    cases = {}
    for line, row in enumerate(pairs, 2):
        if row.get("entry") != ENTRY:
            continue
        case = Scenario.from_record(row)
        require(
            row["record"] == "pair" and not case.args and not case.env and case.backend not in cases,
            f"Duplicate or unexpected {ENTRY} scenario",
        )
        found = {}
        for engine, reports in variants(row).items():
            require(
                len(reports) == 1 and w_ids(case, engine, reports) == DIRECT, f"Wrong direct W in {case.name}"
            )
            checks = reports[0]["checks"]
            expected = Counter((key, "mouse") for key in DIRECT)
            expected["FE3.account.scope", "mouse"] = 3
            if case.backend == "rust":
                expected = Counter((key + ".blocked", "mouse") for key in DIRECT)
                expected["FE3.account.scope", "mouse"] = 4
                expected["FE3.account.scope", "touch"] = 1
                for gate in GATES:
                    for mode in MODES if gate in ("bark", "notice-test", "policy") else ("mouse",):
                        expected["FE107." + gate + ".blocked", mode] = 1
            require(
                Counter((c["id"], c["input"]) for c in checks) == expected,
                f"Unexpected boundary checks in {case.name} {engine}",
            )
            for slot, c in enumerate(checks, 1):
                module = "registry_fixture" if c["id"] == "FE3.account.scope" else ENTRY
                require(
                    c["scope"] == SCOPES[c["id"]]
                    and c["viewport"] == MODES[c["input"]]
                    and re.fullmatch(rf"scripts/frontend_acceptance/{module}\.mjs:[1-9]\d*", c["check"]),
                    f"Wrong boundary assertion {case.name} {c['id']}",
                )
                if module == ENTRY:
                    hit = dict(reference=f"{FINAL.name}:{line}", engine=engine, slot=slot, assertion=c)
                    found.setdefault(c["id"], []).append(hit)
        cases[case.backend] = found
    require(cases.keys() == set(SERVICES), "Missing Python or Rust boundary report")
    return cases


def verify_gates(records, progress):
    """Each withheld action must point to its own gate, even when two share a report."""
    rust = boundary_cases(records)["rust"]
    for gate, keys in GATES.items():
        marker = f"FE107.{gate}.blocked"
        reference = rust[marker][0]["reference"]
        expected = dict(reference=reference, id=marker, scope=SCOPES[marker])
        for key in keys:
            evidence = [u["evidence"] for u in progress[key]["updates"] if u["evidence"]["stage"] == "FE10.7"]
            require(
                len(evidence) == 1 and evidence[0].get("rustPrerequisite") == expected,
                f"Missing or misattributed Rust boundary {key}",
            )


def supplement(results, records):
    """Keep FE10.2 rows intact and attach a separate build only to its unlinked set."""
    mapping = {key: ("FE107." + gate + ".blocked") for gate, keys in GATES.items() for key in keys}
    mapping.update({key: key + ".blocked" for key in DIRECT})
    missing = [r["id"] for r in results if r["kind"] == "unlinked"]
    require(Counter(missing) == Counter(mapping.keys()), "Wrong set of historical gaps")
    cases = boundary_cases(records)
    snapshot = records[0]
    joined = []
    for row in results:
        if row["kind"] != "unlinked":
            joined.append(row)
            continue
        key = row["id"]
        marker = mapping[key]
        checks = cases["rust"][marker]
        if marker == "FE107.bark.blocked":
            mode = "touch" if key in ("W24-270", "W24-274") else "mouse"
            checks = [x for x in checks if x["assertion"]["input"] == mode]
        extra = dict(
            stage="FE10.7", commit=snapshot["commit"], testCommit=snapshot["testCommit"], rust=checks
        )
        if key in DIRECT:
            extra.update(kind="directRefusal", python=cases["python"][key])
        else:
            gate = dict(reference=checks[0]["reference"], id=marker, scope=SCOPES[marker])
            extra.update(kind="prerequisiteBlocked", rustPrerequisite=gate)
        joined.append(dict(row, supplement=extra))
    return joined


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--jsonl", action="store_true", help="Export all historical gaps and their supplements"
    )
    group.add_argument("--supplements", action="store_true", help="Export the 16 linked rows as JSONL")
    args = parser.parse_args()
    require(FINAL.is_file(), f"Missing official archive {FINAL.name}")
    archives = {p: read_reports(p) for p in PAIR_ARCHIVES}
    history = {
        p.name: read_reports(p)
        for p in [
            *PROGRESS.parent.glob("frontend-fe[1-9].jsonl"),
            PROGRESS.with_name("frontend-fe10-1.jsonl"),
        ]
    }
    rows = audit(index(read_reports(PROGRESS)), archives, history)
    require(Counter(r["kind"] for r in rows) == EXPECTED, "FE10.2 evidence changed")
    joined = supplement(rows, read_reports(FINAL))
    if args.jsonl or args.supplements:
        for row in joined:
            if args.jsonl or "supplement" in row:
                print(json.dumps(row, ensure_ascii=False))
    else:
        counts = Counter(r.get("supplement", r)["kind"] for r in joined)
        print(json.dumps(dict(counts, total=len(joined), unlinked=counts["unlinked"]), sort_keys=True))


if __name__ == "__main__":
    main()
