"""Exercise native 018 Plan and Goal cases, retaining the stronger paired reentry guards."""

from batch import ROOT, read_pins, require
from candidate_controls import bound
import goal_flows as flows
import replay
from scripts.build.common import digest

# Only the reviewed pair changes: scoped release URLs, and exact goal read counts.
TASKS = {
    "task_fixture_pair.py": "3298f3199f3b28aa5c9b2ac47734e749f2768bd22eed2e81a1f93a55c91210d7",
    "task_fixture_pair.mjs": "da88d0bd8f68e252104a94b4c781703fe69dfa2b32cc76ebbac893a31e74efbc",
}
CASES = {
    "restore-plan": "fe13_plan_restore_pair",
    "plan-release": "plan_return_pair --case immediate",
    "plan-retry": "plan_return_pair --case retry",
    "limit-manual": "goal_limits_pair --case manual",
    "limit-proposal": "goal_limits_pair --case proposal",
    "limit-permission": "goal_limits_pair --case permission",
    "preflight-mode": "goal_preflight_pair",
    **{"guard-" + k: flows.ENTRIES[k] for k in ("early", "synced")},
    **{"scope-" + k: "fe13_goal_scope_pair --case " + k for k in ("preview", "details", "revoke")},
}
MUST = {
    "restore-plan": "W19-053.attached W19-115 W19-054",
    "plan-release": "FE8.return.ready FE8.return.confirmed W19-463 W19-465 FE8.intents",
    "plan-retry": "FE8.return.ready FE8.return.confirmed FE8.return.retry W19-464 W19-465 FE8.intents",
    "limit-manual": "FE8.limits.initial FE8.limits.enabled W19-242 W19-244",
    "limit-proposal": "FE8.limits.initial FE8.limits.enabled W19-270 W19-271 W19-272 W19-273 W19-274",
    "limit-permission": "FE8.limits.initial FE8.limits.enabled W19-022.permission W19-022.afterSignal",
    "preflight-mode": "W19-256 W19-575 W19-576",
}


def prepare(src, scenarios, group):
    folder = src / "scripts/frontend_acceptance"
    require(all(digest(folder / k) == v for k, v in TASKS.items()), "Unreviewed task helpers")
    guards = [case.replace("guard-", "goalretain-") for case in scenarios if case.startswith("guard-")]
    if guards:
        require(len(guards) == len(scenarios) - 1, "Run reentry observations in a fresh fixture")
        require(flows.fingerprint(folder) == flows.REVIEWED_017, "Review changed reentry inputs")
        select = bound(flows.select_flows, COMMON=flows.COMMON | TASKS)
        select(src, guards, group)


def assess(row, report):
    case = row["case"]
    if case == "clients":
        return True
    checks = row["checks"]
    if case.startswith("guard-"):
        return flows.check_flows(case.replace("guard-", "goalretain-"), checks, row["view"])
    if case.startswith("scope-"):
        suffix = "revoked" if case == "scope-revoke" else case[6:]
        required = {"W19-022", "FE13.goalScope.native", "FE13.goalScope." + suffix}
    else:
        required = set(MUST[case].split())
    required.add("FE3.account.scope")
    if case == "restore-plan":
        required.add("W19-489" if row["view"] == "touch" else "W19-488")
    return required <= set(checks) and not any(k.startswith("FE8.Rust") for k in checks)


def main():
    cli = replay.parser(__doc__)
    cli.add_argument("--cases", choices=CASES, nargs="+", required=True)
    cli.add_argument("--groups", choices=list("ABCD"), nargs="+", required=True)
    cli.add_argument("--engines", choices=replay.paired.ENGINES, nargs="+", default=["chromium"])
    cli.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop"])
    args = cli.parse_args()
    require(read_pins(args.pins) == read_pins(ROOT / "integration/batches/018.json"), "Expected batch 018")
    require(
        not any(c.startswith("scope-") for c in args.cases) or set(args.groups) <= set("AB"),
        "Python-only dual target",
    )
    return replay.run(args, cases=CASES, prepare_extra=prepare, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
