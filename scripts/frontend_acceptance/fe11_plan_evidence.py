"""Extract checked observations for the six FE11 plan IDs. This is not a W/F verdict.

Use --rules for the evidence requirements. Feed full service folders from
fe11_services.py to --standard, --supplement and --retention. Optional Python
logs are from unittest -v test_plan_history.PlanHistoryTests and the standalone
fe11_capacity_service.py. Neither log is a browser or Rust result.
"""

import argparse
import ast
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from fe11_service_review import GROUP, complete_lines, review
from matrix import ROOT, require
from pair_evidence import ASSETS, ENGINES

BASE = Path("scripts/frontend_acceptance")
ACCOUNT = "FE3.account.scope"
NATIVE = "FE11.task_views.native"
SCENARIOS = {
    "standard": ("plan", "report", "report-timeout", "report-early-end"),
    "supplement": ("task_views-start", "task_views-steer"),
    "retention": ("retention",),
}
# These are fixture postconditions. They are not separate browser check records.
NATIVE_CHECKS = {
    "plan": ["fe11_plan_pair.py:PlanUpdates.advance", "plan_stages_pair.py:StageTarget.verify"],
    "report": [
        "fe11_report_pair.py:ReportTarget.verify",
        "plan_generation_pair.py:GenerationTarget.verify_sent",
    ],
    "task_views": ["fe11_task_views_pair.py:views", "plan_clarification_pair.py:ClarificationTarget.verify"],
    "retention": ["fe11_retention_pair.py:Retention.verify"],
}

# Each path is a conjunction. Independent paths and counterexamples stay separate.
RULES = {
    "F18-016": dict(
        paths=[["retention"]],
        python=["history"],
        other="同账号重连与服务重启只能证明恢复。账户隔离、加密存储、撤权与删除另查对应后端。",
    ),
    "W19-108": dict(
        paths=[["plan"]],
        python=["history", "capacity"],
        other="核 500 项、4096 字和空表保留。总长 200000 字、非法输入及浏览器错轮隔离另查。",
    ),
    "W19-351": dict(
        paths=[["report"], ["task_views-start", "task_views-steer"]],
        other="逐字比对原生 start 和 steer 的完整输入。另核带附件的未发草稿保留。",
    ),
    "W19-356": dict(
        paths=[["report"]],
        counterexample=["report-early-end"],
        other="核已发送提示、原请求正文、重复清单回执。提前结束的独立反例不能代替严格流程。",
    ),
    "W19-358": dict(
        paths=[["report", "report-timeout", "task_views-start", "task_views-steer"]],
        other="超时须实际等待，重读不重发。另核读回恰好一次、模式切换、失败提示与手工重试。",
    ),
    "W19-778": dict(
        paths=[["plan", "report"]],
        other="核同内容清单的修订稳定、上报号改变和可见确认。另核仅方案变化、无关轮次及早到报告。",
    ),
}


def sequence(scenario, rust):
    """Require the full ordered result, including support checks at every exit."""
    if scenario == "plan":
        checks = [
            "FE11.plan.empty",
            "W19-105.current",
            "W19-109.excerpt",
            "W19-114.previous",
            "W19-117.groups",
            "W19-112.collapse",
        ]
        for name in ("reportId", "hundred", "oneMore", "fiveHundred", "long", "empty"):
            if rust and name != "hundred":
                checks.append(f"FE11.rust.{name}.gap")
            else:
                checks.append("FE11.plan." + ("emptyKeepsConfirmed" if name == "empty" else name))
    elif scenario.startswith("report"):
        checks = ["W19-772.proposal", "W19-773.revision"]
        if scenario == "report-early-end":
            require(not rust, "Main-only counterexample")
            checks.extend(["W19-349.report", "W19-356.earlyEnd.gap"])
        elif rust:
            checks.append("FE11.rust.report.gap")
        else:
            checks.extend(
                [
                    "W19-349.report",
                    "W19-778.repeat",
                    "W19-350.cancel",
                    "W19-357.invalid",
                    "W19-350.replacement",
                ]
            )
        if scenario == "report-timeout":
            checks.append("W19-358.timeout")
    elif scenario == "retention":
        checks = [
            "FE11.retention.confirmed",
            ACCOUNT,
            "FE11.retention.scope.reconnect",
            "W19-115.reconnect",
            ACCOUNT,
            "FE11.retention.scope.restart",
            "W19-115.restart",
        ]
    else:
        method = scenario.split("-")[1]
        checks = ["FE8.early.before", f"W19-777.{method}", f"W19-358.{method}", "W19-777.review"]
        return checks + [ACCOUNT], [NATIVE]
    return checks + [ACCOUNT], []


def rules():
    required = {}
    for group, scenarios in SCENARIOS.items():
        for name in scenarios:
            for backend in ("python", "rust"):
                if backend == "rust" and name == "report-early-end":
                    continue
                checks, native = sequence(name, backend == "rust")
                required.setdefault(name, {})[backend] = dict(
                    suite=group,
                    checks=checks,
                    serviceChecks=native,
                    gaps=[key for key in checks if key.endswith(".gap")],
                    minimumSeconds=60 if name == "report-timeout" else 0,
                )
    return dict(requirements=RULES, scenarios=required, native=NATIVE_CHECKS)


def python_log(path, suite):
    """Only accept the two specific verbose runs. Keep stderr text private."""
    source = Path("tests/test_plan_history.py") if suite == "history" else BASE / "fe11_capacity_service.py"
    name = "PlanHistoryTests" if suite == "history" else "Capacity"
    module = "test_plan_history" if suite == "history" else "__main__"
    data = (ROOT / source).read_bytes()
    (cls,) = [n for n in ast.parse(data).body if isinstance(n, ast.ClassDef) and n.name == name]
    tests = {
        n.name: n.lineno
        for n in cls.body
        if isinstance(n, ast.AsyncFunctionDef) and n.name.startswith("test_")
    }
    count = 9 if suite == "history" else 1
    require(len(tests) == count, "Unexpected ASGI test set")
    raw = path.read_bytes()
    pending = None
    seen = {}
    lines = raw.decode().splitlines()
    for number, line in enumerate(lines, 1):
        if line.startswith("test_"):
            key = line.partition(" ")[0]
            prefix = f"{key} ({module}.{name}.{key}) ... "
            require(
                key in tests and not pending and key not in seen and line.startswith(prefix),
                "Unknown or duplicate ASGI case",
            )
            pending = key
            seen[key] = dict(line=number, check=f"{source}:{tests[key]}")
            line = line[len(prefix) :]
        if line.startswith("Executing <Task ") or not line or line.startswith("----"):
            continue
        if line == "ok" and pending:
            pending = None
        elif number != len(lines) or line != "OK":
            require(
                re.fullmatch(rf"Ran {count} test{'s' if count > 1 else ''} in [0-9.]+s", line)
                and number == len(lines) - 2,
                "Failed ASGI log",
            )
    require(
        not pending and tests.keys() == seen.keys() and lines[-1] == "OK" and lines[-3].startswith("Ran "),
        "Incomplete ASGI results",
    )
    return dict(logSha256=sha256(raw).hexdigest(), sourceSha256=sha256(data).hexdigest(), tests=seen)


def validate(scenario, group, width, finding, row):
    """A recorded gap may be a correct measurement, never a positive requirement."""
    require(
        scenario in {s for suite in SCENARIOS.values() for s in suite} and width in ("default", "narrow"),
        "Unknown service case",
    )
    require(finding["status"] == row["status"], "Changed service status")
    if finding["status"] == "failed":
        require(not (row.get("checks") or row.get("serviceChecks")), "Partial failed run")
        return finding
    require(scenario != "report-early-end" or group == "A", "Counterexample on a different build")
    checks, native = sequence(scenario, group in "CD")
    entries = finding["checks"]
    service = finding.get("serviceChecks", [])
    require(
        [i for i, _ in entries] == checks and [i for i, _ in service] == native,
        "Incomplete or wrong scenario",
    )
    require([[c["id"], c["check"]] for c in row["checks"]] == entries + service, "Changed check locations")
    require(
        type(row["elapsed"]) in (float, int) and math.isfinite(row["elapsed"]) and row["elapsed"] > 0,
        "Invalid elapsed time",
    )
    if scenario == "report-timeout":
        require(row["elapsed"] >= 60, "Shorter than sixty seconds")
    browser = {"width": 390, "height": 844} if width == "narrow" else {"width": 1360, "height": 840}
    tag = scenario.split("-")[0]
    module = "plan_clarification_pair.mjs" if tag == "task_views" else f"fe11_{tag}_pair.mjs"
    for c in row["checks"]:
        file = c["check"].rsplit(":", 1)[0]
        if c["id"] == NATIVE:
            require(
                file == str(BASE / "fe11_task_views_pair.py") and c["column"] == "serviceChecks",
                "Wrong host assertion",
            )
        else:
            expected = "registry_fixture.mjs" if c["id"] == ACCOUNT else module
            require(file == str(BASE / expected) and c["column"] == "checks", "Wrong browser assertion")
            require(
                c["viewport"] == browser and c["input"] == ("touch" if width == "narrow" else "mouse"),
                "Wrong viewport",
            )
    gaps = sorted(c for c in checks if c.endswith(".gap"))
    require(finding["gaps"] == gaps == finding["negative"], "Changed negative results")
    return dict(
        status="gap" if gaps else "observed",
        elapsed=row["elapsed"],
        version=finding["version"],
        checks=entries,
        serviceChecks=service,
        gaps=gaps,
    )


def sources(folder, suite):
    """Verify the isolated fixture code used to interpret dynamic IDs and native dispatch."""
    files = {
        "standard": ["fe11_plan_pair", "fe11_report_pair", "plan_generation_pair.py", "plan_stages_pair.py"],
        "supplement": ["fe11_task_views_pair", "plan_clarification_pair", "fe11_report_pair.py"],
        "retention": ["fe11_retention_pair"],
    }
    digests = {}
    for name in [*files[suite], "registry_fixture.mjs"]:
        for path in [BASE / name] if "." in name else [BASE / (name + suffix) for suffix in (".py", ".mjs")]:
            content = (folder.parent.parent / path).read_bytes()
            require(content == (ROOT / path).read_bytes(), f"Different plan probe {path}")
            digests[str(path)] = sha256(content).hexdigest()
    return digests


def bindings(group, folders, binary, partial, manifest):
    snapshot = None
    traces = {}
    digests = {}
    versions = {}
    for suite, folder in folders.items():
        if not folder:
            continue
        folder = folder.resolve(strict=True)
        info, rows = review(
            group, folder, binary, partial, supplement=suite == "supplement", retention=suite == "retention"
        )
        identity = {k: info[k] for k in ("group", *ASSETS, "rustSha256") if k in info}
        if manifest:
            require(identity["manifestSha256"] == manifest, "Unexpected frontend manifest")
        if snapshot is None:
            snapshot = identity
        require(snapshot == identity, "Do not join different builds")
        digests.update(sources(folder, suite))
        original = {
            (r["name"], r["engine"]): (n, r)
            for n, r in enumerate(complete_lines(folder / "results.jsonl", partial), 1)
        }
        for (name, engine), finding in rows.items():
            scenario, width = name.rsplit("-", 1)
            if scenario not in SCENARIOS[suite]:
                continue
            stem = name + "-" + engine
            if finding["status"] == "pending":
                traces[stem] = finding
                continue
            number, row = original[name, engine]
            entry = validate(scenario, group, width, finding, row)
            trace = dict(entry, resultLine=number, suite=suite)
            if "version" in entry:
                require(
                    versions.setdefault(engine, entry["version"]) == entry["version"],
                    "Different engine versions",
                )
                trace["sha256"] = sha256((folder / (stem + ".jsonl")).read_bytes()).hexdigest()
            traces[stem] = trace
    return snapshot, digests, traces


def records(group, traces):
    for engine in ENGINES:
        for width in ("default", "narrow"):
            for key, rule in RULES.items():
                suffix = "-" + width + "-" + engine

                def path(names):
                    return {
                        n + suffix: traces.get(n + suffix, {"status": "missing"})["status"] for n in names
                    }

                paths = [path(names) for names in rule["paths"]]
                item = dict(id=key, engine=engine, width=width, paths=paths)
                if group == "A" and rule.get("counterexample"):
                    item["counterexample"] = path(rule["counterexample"])
                if key == "W19-358":
                    item["timeoutObserved"] = any(
                        c == "W19-358.timeout"
                        for c, _ in traces.get("report-timeout" + suffix, {}).get("checks", [])
                    )
                yield item


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", nargs="?", choices=sorted(GROUP))
    parser.add_argument("--rules", action="store_true")
    for suite in SCENARIOS:
        parser.add_argument("--" + suite, type=Path)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--manifest", help="Expected frontend manifest SHA-256")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--python-checks", type=Path, nargs=2, metavar=("HISTORY_LOG", "CAPACITY_LOG"))
    args = parser.parse_args()
    if args.rules:
        print(json.dumps(rules(), ensure_ascii=False, indent=2))
        return
    require(args.group and args.standard, "Supply a group and its standard service run")
    require(not args.python_checks or args.group in "AB", "Python logs cannot cover Rust")
    snapshot, fixtures, traces = bindings(
        args.group, {k: getattr(args, k) for k in SCENARIOS}, args.rust_binary, args.partial, args.manifest
    )
    logs = {
        name: python_log(path, name) for name, path in zip(("history", "capacity"), args.python_checks or ())
    }
    result = dict(
        snapshot=snapshot,
        partial=args.partial,
        requirements=RULES,
        fixtures=fixtures,
        native=NATIVE_CHECKS,
        pythonChecks=logs,
        observations=traces,
        results=list(records(args.group, traces)),
    )
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
