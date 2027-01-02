"""Replay the same synthetic two-device probes on one or more groups, using verified Web assets."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, read_pins
from current_contract import CURRENT, select_current
from current_catalog import CATALOG, check_catalog, select_catalog
from goal_flows import FLOWS, RECOVERY, TRACES, check_flows, select_flows
from current_goals import DISMISSED, GOALS, TRANSPORT, check_goals, select_goals
from current_goals import TRACE as GOAL_TRACE
from current_order import FILES as ORDER_FILES, install_order, order_result
from current_order import GEOMETRY, TRACE
from current_receipts import WRITES, check_writes, select_writes
from evidence import checked_group, context
from explain import ACCOUNT_NOTICE, CLAUSES, instrument, observe_cycles, reference_notice
from explain import NOTICE_429, NOTICE_IDS, PROMPT_CASES, PROMPT_IDS, additional_observation
from explain import BLANK, blank_target, blank_result
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest, private, require

CASES = {
    "clients": "fe11_clients_pair",
    "competition": "competing_pair",
    "trace-activity-history": "fe11_activity_pair --case history",
    "trace-activity-earlier": "fe11_activity_pair --case earlier",
    "events": "event_pair",
    "focus": "fe11_pending_pair --case expand",
    "revision": "fe11_pending_pair --case revision",
    "queue": "fe11_pending_pair --case queue",
    "delivery": "fe11_pending_pair --case delivery",
    "coalesced": "fe11_pending_pair --case coalesced",
    "history": "fe13_paging_pair",
    "history-spec": "catalog_spec",
    "menus": "fe13_menus_pair",
    "prompts": "fe13_prompt_pair",
    "prompts-current": "fe13_prompt_pair",
    "denied": "catalog_denied_pair",
    "preference-timeout": "fe13_preference_pair",
    "draft": "draft_pair",
    "retention": "fe11_retention_pair",
    "order-settings": "fe11_preferences_pair --section order",
    "appearance-settings": "fe11_preferences_pair --section appearance",
    "return-now": "plan_return_pair --case immediate",
    "return-retry": "plan_return_pair --case retry",
    "detached": "fe13_detached_pair",
    "appearance": "fe12_appearance_pair",
    "order": "fe11_order_commit_pair",
    "uploads": "fe11_uploads_pair",
    "selection": "fe11_selection_pair",
    "plan-order": "fe12_order_sync_pair",
    "batch": "fe11_catalog_pair --case batch",
    "search": "fe11_catalog_pair --case search",
    "receipts": "fe11_capability_pair --case receipts-same",
    "stages": "fe13_plan_pair --case stages",
    "report": "fe13_plan_pair --case report",
    "early-end": "fe11_report_pair --observe-main-gap",
    "limits": "fe13_plan_pair --case limits",
    "timeout": "fe13_plan_pair --case timeout",
    "initial-wait": "initial_wait_pair",
    "ranks-retired": "temporary_order_pair",
    "legacy-discovery-watch": "catalog_watch_pair",
    "legacy-discovery-backoff": "catalog_backoff_pair",
    **CATALOG,
    **WRITES,
    **GOALS,
    **FLOWS,
    **TRACES,
    **RECOVERY,
    DISMISSED: GOALS["goalcheck-permission"],
    GOAL_TRACE: GOALS["goalcheck-preflight"],
    TRANSPORT: GOALS["goalcheck-preflight"],
}
VARIANTS = {
    "archives": "pins copy",
    "creation": "paths targets receipts followup directories",
    "activity": "history earlier outputs",
    "catalog": "round recovery manage review inspection",
    "panels": "context forms",
    "goal": "mode lifecycle receipt quiet usage launch switch adopt-default adopt-paused adopt-start attachment unbound",
    "tool": "workspace connection",
    "task_views": "entries navigation parent child follow start steer",
    "interaction": "mcp writeStdin topics popup inline",
    "pending": "stack dismissal",
    "capability": "activity children receipts-distinct",
    "registry": "account links invitations administration members recovery deadline invite-delivery recovery-delivery link-entry",
    "delivery": "shortcuts-enter shortcuts-control shortcuts-meta shortcuts-alt echo-before echo-after echo-lost echo-text echo-many echo-other echo-unknown retry-pointer retry-enter retry-replaced retry-updated scope-revision scope-binding scope-permission scope-session scope-epoch",
}
CASES["preflight"] = "fe11_preflight_pair"
for reason in ("expired", "forbidden", "missing", "partial", "hidden"):
    CASES["availability-" + reason] = f"interaction_availability_pair --case {reason}"
for suite, names in VARIANTS.items():
    for choice in names.split():
        CASES[suite.replace("_", "-") + "-" + choice] = f"fe11_{suite}_pair --case {choice}"
for base_case in CURRENT:
    CASES["current-" + base_case] = CASES[base_case.replace("release-", "return-")]
for ref_case in ACCOUNT_NOTICE:
    CASES[ref_case] = CASES[ref_case.replace("-reference-", "-")]
for prompt_case in PROMPT_CASES:
    CASES[prompt_case] = CASES["prompts-current"]
CASES[NOTICE_429] = CASES["registry-links"]
for variant in BLANK:
    CASES["blank-" + variant] = "fe13_blank_pair --case " + variant
for key, (entry, _, _) in ORDER_FILES.items():
    CASES[key] = entry
for key, (base, _, _) in TRACE.items():
    CASES[key] = CASES[base]
for key in GEOMETRY:
    CASES[key] = CASES["ranks-session"]
ENGINES = ("chromium", "firefox", "webkit")
CLIENTS = {"W18-272", "W18-631", "W18-647", "W18-660", "W18-764", "W18-765", "W18-768"}
EVENTS = {
    "INT.E00.reconnected",
    "INT.E03.visibility",
    "INT.E04.versions",
    "INT.E01.scope",
    "INT.E05.initial",
    "INT.E02.E06.pong",
}
PREFERENCES = {
    "W09-096.pending",
    "W09-097.loading",
    "W09-096.grace",
    "W09-096.late",
    "W09-097.ready",
    "W09-097.retry",
    "W09-100.second",
    "W09-097.cooldown",
    "W09-097.resumed",
}
ID = re.compile(r"[A-Za-z0-9_.:-]{1,120}")


def prepare(folder, target, version, group, matrix, browsers):
    """The test harness comes from the FE pin. Only the selected Web occupies frontend/."""
    src = folder / "src"
    web = "frontend" if group in "AC" else "rust-frontend"
    sources = version["sources"]
    extract(ROOT, version["branches"][FE]["commit"], src, ("scripts", "tests"))
    for name in ("competing_pair", "event_pair"):
        for suffix in (".py", ".mjs"):
            fixture = Path(__file__).with_name(name + suffix)
            dest = src / "scripts/frontend_acceptance" / fixture.name
            require(not dest.exists(), "Fixture name collision")
            shutil.copyfile(fixture, dest)
    extract(ROOT, sources["backend"]["commit"], src, ("backend",))
    extract(ROOT, sources[web]["tree"], src / "frontend")
    shutil.copytree(target / "frontend/dist", src / "frontend/dist")
    for name in ("tmp", "home"):
        (folder / name).mkdir()
    env = dict(
        PATH=os.environ["PATH"],
        LANG="C.UTF-8",
        HOME=str(folder / "home"),
        TMPDIR=str(folder / "tmp"),
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
        PLAYWRIGHT_BROWSERS_PATH=str(browsers.resolve(strict=True)),
        PYTHONDONTWRITEBYTECODE="1",
    )
    cache = folder / "npm"
    shutil.copytree(matrix / ".local/builder/downloads/npm/_cacache", cache / "_cacache")
    subprocess.run(
        ["npm", "ci", "--prefix", "frontend", "--offline", "--no-audit", "--no-fund", "--cache", cache],
        cwd=src,
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return src, env


def summarize(report, code, engine, group, scenario, count, view=None):
    """Keep only stable assertion IDs. Never export exceptions, free text, requests or credentials."""
    scenario = scenario.replace("current-release-", "current-return-")
    checks = report.get("checks", [])
    service = report.get("serviceChecks", [])
    ids = [item.get("id") for item in checks + service]
    require(all(isinstance(i, str) and ID.fullmatch(i) for i in ids), "Invalid check identifier")
    encoded = report.get("compressedFiles", {})
    correct = (
        report.get("engine") == engine
        and report.get("backend") == ("python" if group in "AB" else "rust")
        and report.get("publicFiles", 0) + encoded.get("br", 0) + encoded.get("gzip", 0) == count
    )
    gap = next((k for k in ids if k.endswith(".gap")), None)
    ok = (
        scenario != "early-end"
        and not gap
        and code == 0
        and correct
        and bool(checks)
        and not report.get("failed")
        and not any(i.startswith(("BLOCKED", "FE7-RUST-BLOCKED")) for i in ids)
        and (
            not scenario.startswith("current-")
            or not any(i.endswith((".blocked", ".different", ".unsupported")) for i in ids)
        )
        and (not scenario.startswith("current-archives-") or "FE11.archives.native" in ids)
        and (scenario != "current-order-settings" or "FE11.H114.saved" in ids)
        and (scenario != "current-appearance-settings" or "FE11.H016.saved" in ids)
        and (
            not scenario.startswith("current-return-")
            or {"FE8.return.ready", "FE8.return.confirmed", "W19-465", "FE8.intents"}.issubset(ids)
        )
        and (scenario != "current-return-now" or "W19-463" in ids)
        and (scenario != "current-return-retry" or {"FE8.return.retry", "W19-464"}.issubset(ids))
        and (not scenario.startswith("current-") or "FE3.account.scope" in ids)
        and (scenario != "clients" or CLIENTS.issubset(ids))
        and (scenario != "events" or (CLIENTS | EVENTS).issubset(ids))
        and (
            scenario not in PROMPT_CASES
            or (
                PROMPT_IDS.issubset(ids)
                and ids.count("FE3.account.scope") == 2
                and not any(k.startswith("INT.prompt.lost.") for k in ids)
            )
        )
        and (
            scenario not in ("prompt-initial", "prompt-server")
            or {"INT.prompt.first.1", "INT.prompt.first.2"}.issubset(ids)
        )
        and (scenario != NOTICE_429 or NOTICE_IDS.issubset(ids))
        and (not scenario.startswith("blank-") or blank_result(scenario, report))
        and order_result(scenario, ids)
        and check_writes(scenario, ids, checks)
        and check_goals(scenario, ids)
        and check_flows(scenario, ids, view)
        and check_catalog(scenario, ids)
        and (
            scenario != "initial-wait"
            or ids
            == [
                "W19-772.proposal",
                "W19-773.revision",
                "W19-358.timeout",
                "W19-105.afterTimeout",
                "FE3.account.scope",
            ]
        )
        and (
            scenario not in ACCOUNT_NOTICE
            or (group in ("A", "C") and ACCOUNT_NOTICE[scenario][2].issubset(ids))
        )
        and (scenario != "preference-timeout" or PREFERENCES.issubset(ids))
        and (
            scenario != "competition"
            or (
                ids[:2] == ["INT.competition.scope", "INT.competition.receipts"]
                and len(ids) >= 3
                and re.fullmatch(
                    r"INT[.]competition[.](?:confirmed|awaiting_confirmation)[.](?:conflict|rejected)", ids[2]
                )
            )
        )
    )
    result = dict(passed=bool(ok), exit=code, checks=ids, assets=correct)
    if re.fullmatch(r"[\d.]+", str(report.get("browserVersion", ""))):
        result["browser"] = report["browserVersion"]
    if not ok:
        tag = str(gap or report.get("failed", ""))
        result["failure"] = tag if ID.fullmatch(tag) else "unverified"
    return result


def probe(src, env, binary, folder, group, scenario, engine, view, count):
    script, *args = CASES[scenario].split()
    entry = f"scripts/frontend_acceptance/{script}.py"
    if scenario == "history-spec":
        entry = str(Path(__file__).with_name("catalog_spec.py"))
    if group in "CD" and scenario in (
        "history",
        "detached",
        "prompts-current",
        "preference-timeout",
        *PROMPT_CASES,
    ):
        entry = str(Path(__file__).with_name("current_pairs.py"))
        args.insert(0, "prompts-current" if scenario in PROMPT_CASES else scenario)
    if group in "CD":
        args.extend(["--rust-binary", str(binary)])
    if view == "touch":
        args.append("--narrow")
    label = f"{group}-{scenario}-{engine}-{view}"
    command = [sys.executable, "-B", "-W", "error", entry, *args]
    with (folder / (label + ".out")).open("xb") as output, (folder / (label + ".err")).open("xb") as errors:
        job = subprocess.run(
            command,
            cwd=src,
            env=env | {"PLAYWRIGHT_BROWSER": engine},
            stdout=output,
            stderr=errors,
            stdin=subprocess.DEVNULL,
        )
    try:
        report = json.loads((folder / (label + ".out")).read_bytes())
    except json.JSONDecodeError:
        report = {}
    result = summarize(report, job.returncode, engine, group, scenario, count, view)
    print(label, "PASS" if result["passed"] else "FAIL", len(result["checks"]), flush=True)
    return dict(group=group, case=scenario, engine=engine, view=view, **result)


def run(args):
    os.umask(0o077)
    require(os.geteuid() != 0 and __debug__, "Use an unprivileged account with assertions enabled")
    root = args.matrix.absolute()
    pins = read_pins(args.pins)
    source = context(root, pins)
    output = args.output.absolute()
    require(
        output == output.resolve() and not output.is_relative_to(root), "Use a new private evidence directory"
    )
    require(not output.is_relative_to(ROOT) or output.is_relative_to(ROOT / ".local"), "Keep logs private")
    output.mkdir(mode=0o700)
    raw = private(output / "private")
    scenarios = list(dict.fromkeys(["clients", *args.cases]))
    require("early-end" not in scenarios or args.groups == ["A"], "The original behavior probe is A only")
    require(
        not set(scenarios).intersection({"return-now", "return-retry"}) or set(args.groups) <= {"A", "B"},
        "The historical return probe assumes a Rust stub",
    )
    require(
        "touch" not in args.views or not any(s.startswith("registry-") for s in scenarios),
        "Registry pairs choose their own devices",
    )
    require(
        not set(scenarios).intersection(GEOMETRY)
        or (args.engines == ["chromium"] and args.views == ["touch"]),
        "Use the Chromium touch gesture",
    )
    failed = 0
    with (output / "results.jsonl").open("x") as ledger:
        for group in args.groups:
            target, proof = checked_group(root, source, group)
            binary = target / "backend/codex-rc"
            with TemporaryDirectory(prefix="int-") as tmp:
                src, env = prepare(Path(tmp).resolve(), target, source[0], group, root, args.browsers)
                if "initial-wait" in scenarios:
                    script = Path(__file__).with_name("initial_wait_pair.py")
                    dest = src / "scripts/frontend_acceptance" / script.name
                    require(
                        not dest.exists() and not dest.with_suffix(".mjs").exists(), "Fixture name collision"
                    )
                    shutil.copyfile(script, dest)
                select_current(src, scenarios, group)
                install_order(src, scenarios, group)
                select_writes(src, scenarios, group)
                select_goals(src, scenarios, group)
                select_flows(src, scenarios, group)
                select_catalog(src, scenarios, group)
                observe_cycles(src, scenarios)
                reference_notice(src, scenarios, group)
                additional_observation(src, scenarios)
                if group in "CD" and any(s.startswith("blank-") for s in scenarios):
                    blank_target(src)
                if args.explain:
                    instrument(src, [name for name in scenarios if name != "clients"])
                    env["RC_INT_DETAIL"] = "1"
                web = src / "frontend/dist"
                for scenario in scenarios:
                    for engine in args.engines:
                        for view in args.views:
                            require(manifest(web)["sha256"] == proof["frontendSha256"], "Changed Web files")
                            require(digest(binary) == proof["binarySha256"], "Changed service")
                            row = probe(
                                src, env, binary, raw, group, scenario, engine, view, proof["frontendFiles"]
                            )
                            row.update(batch=source[0]["batch"], run=proof["run"])
                            print(json.dumps(row, separators=(",", ":")), file=ledger, flush=True)
                            failed += not row["passed"]
                require(manifest(web)["sha256"] == proof["frontendSha256"], "Changed Web files")
    return int(failed != 0)


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--explain", action="store_true", help="Run a separate diagnostic copy")
    p.add_argument("--groups", nargs="+", choices=list("ABCD"), required=True)
    p.add_argument("--cases", nargs="+", choices=list(CASES), default=["clients"])
    p.add_argument("--engines", nargs="+", choices=ENGINES, default=["chromium"])
    p.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=["desktop"])
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = p.parse_args()
    for key in ("groups", "cases", "engines", "views"):
        if len(set(getattr(args, key))) != len(getattr(args, key)):
            p.error("Duplicate selection: " + key)
    if args.explain and not set(args.cases) <= CLAUSES.keys():
        p.error("Unknown diagnostic case")
    return run(args)


if __name__ == "__main__":
    sys.exit(cli())
