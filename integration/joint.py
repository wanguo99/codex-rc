"""Fixed paired-browser inputs for 007 and reviewed full candidates. Preserve each first attempt."""

import argparse
from dataclasses import dataclass
from itertools import product
import json
import os
from pathlib import Path
import sys

from batch import ROOT, read_pins
from evidence import checked_group, context
from paired import CASES, ENGINES, run
from rollup import collect, tls_files
from scripts.build.common import require

PINS = Path(__file__).resolve().parent / "batches/007.json"
BATCH = "0758f07e88b04e8ab9c79280b0d73ac0"
BOTH = ("desktop", "touch")
DESKTOP = ("desktop",)
TOUCH = ("touch",)
CHROMIUM = ("chromium",)


@dataclass(frozen=True)
class Inputs:
    names: str
    groups: str = "ABCD"
    engines: tuple = ENGINES
    views: tuple = BOTH

    @property
    def cases(self):
        return self.names.split()

    def scope(self):
        return set(product(self.groups, ("clients", *self.cases), self.engines, self.views))


# The original failure and the diagnostic must not share a modified fixture.
SUITES = {
    "draft-loss": Inputs("prompt-server"),
    "goal-input": Inputs("goalretain-early goalretain-synced"),
    "priority": Inputs("""
        prompts-current coalesced pending-dismissal detached report timeout receipts
        uploads delivery task-views-start task-views-steer creation-paths activity-history
        activity-earlier competition catalog-round creation-receipts
    """),
    "goal-flows": Inputs("""
        goalflow-early goalflow-synced goalflow-reentry goalflow-recovery goalflow-unchanged
        goalflow-events goalflow-manual goalflow-proposal goalflow-review goalflow-status goalflow-uncertain
    """),
    "goal-edits": Inputs("goalcheck-proposal goalcheck-permission goalcheck-preflight goalcheck-manual"),
    "ranks": Inputs("ranks-temporary ranks-receipt ranks-session ranks-seen ranks-slots"),
    "draft-and-access": Inputs("""
        preference-timeout draft availability-expired availability-forbidden availability-hidden
        availability-missing availability-partial
    """),
    "changes": Inputs("current-release-now current-release-retry"),
    "settings": Inputs(
        "current-appearance-settings current-order-settings current-archives-copy current-archives-pins"
    ),
    "lifecycle": Inputs("""
        selection denied history history-spec search menus retention batch stages order appearance
        plan-order limits focus queue revision events pending-stack interaction-popup
        interaction-inline interaction-mcp interaction-topics interaction-writeStdin
    """),
    "browsing": Inputs("""
        creation-directories creation-followup creation-targets activity-outputs catalog-inspection
        catalog-manage catalog-recovery catalog-review capability-activity capability-children
        capability-receipts-distinct panels-context panels-forms preflight tool-connection tool-workspace
    """),
    "goals": Inputs("""
        goal-adopt-default goal-adopt-paused goal-adopt-start goal-attachment goal-launch goal-lifecycle
        goal-mode goal-quiet goal-receipt goal-switch goal-unbound goal-usage
        task-views-child task-views-entries task-views-follow task-views-navigation task-views-parent
    """),
    "delivery": Inputs("""
        delivery-echo-after delivery-echo-before delivery-echo-lost delivery-echo-many
        delivery-echo-other delivery-echo-text delivery-echo-unknown delivery-retry-enter
        delivery-retry-pointer delivery-retry-replaced delivery-retry-updated delivery-scope-binding
        delivery-scope-epoch delivery-scope-permission delivery-scope-revision delivery-scope-session
        delivery-shortcuts-alt delivery-shortcuts-control delivery-shortcuts-enter delivery-shortcuts-meta
    """),
    "writes": Inputs("writes-batch writes-button writes-enter writes-malformed"),
    "serial": Inputs("writes-serial-button writes-serial-enter"),
    "blank": Inputs("blank-rendered blank-immediate"),
    "discovery": Inputs("catalog-watch catalog-backoff"),
    "wait": Inputs("initial-wait"),
    "accounts": Inputs(
        """
        registry-account registry-administration registry-deadline registry-invitations
        registry-invite-delivery registry-link-entry registry-links registry-members
        registry-recovery registry-recovery-delivery
    """,
        views=DESKTOP,
    ),
    "prompt-repeat": Inputs("prompt-reopen", engines=CHROMIUM),
    "prompt-inspect": Inputs("prompt-review", "AC", CHROMIUM),
    "prompt-devices": Inputs("prompt-both", "AC", CHROMIUM),
    "prompt-first": Inputs("prompt-initial", "A"),
    "loss-sample": Inputs("goalinspect-early goalinspect-synced", engines=CHROMIUM),
    "early": Inputs("early-end", "A", CHROMIUM),
    "cycles": Inputs("trace-activity-history trace-activity-earlier", engines=CHROMIUM),
    "ranks-retired": Inputs("ranks-retired", "CD"),
    "ranks-reads": Inputs("ranks-reads", engines=("chromium", "firefox"), views=DESKTOP),
    "ranks-gesture": Inputs("ranks-gesture", engines=CHROMIUM, views=TOUCH),
    "ranks-point": Inputs("ranks-point", engines=CHROMIUM, views=TOUCH),
    "ranks-live": Inputs("ranks-live", engines=CHROMIUM, views=TOUCH),
    "ranks-sync": Inputs("ranks-sync", engines=CHROMIUM, views=TOUCH),
    "ranks-confirm": Inputs("ranks-confirm", engines=CHROMIUM, views=TOUCH),
    "dismiss": Inputs("goalcheck-dismissed", "BD"),
    "preflight-reads": Inputs("goalcheck-trace", engines=CHROMIUM, views=DESKTOP),
    "preflight-request": Inputs("goalcheck-transport", "CD", CHROMIUM),
    "unavailable": Inputs("registry-links-unavailable", engines=CHROMIUM, views=DESKTOP),
    "account-reference": Inputs(
        "registry-reference-deadline registry-reference-invitations registry-reference-recovery",
        "AC",
        views=DESKTOP,
    ),
    "former-return": Inputs("return-now return-retry", "AB", CHROMIUM),
    "strict-return": Inputs("current-return-now current-return-retry", "CD", CHROMIUM),
    "former-settings": Inputs(
        "appearance-settings order-settings archives-copy archives-pins", engines=CHROMIUM
    ),
    "former-discovery": Inputs("legacy-discovery-backoff legacy-discovery-watch", "CD", CHROMIUM, DESKTOP),
    "former-prompts": Inputs("prompts", engines=CHROMIUM, views=DESKTOP),
}


def selection(names):
    require(names and len(set(names)) == len(names), "Choose distinct suites")
    return [(name, SUITES[name]) for name in names]


def execute(args, jobs, pins=PINS):
    require(args.group and not args.publish, "Choose one group per isolated run")
    require(all(args.group in choices.groups for _, choices in jobs), "Check applicable pair")
    dest = args.private.resolve()
    require(
        not dest.is_relative_to(ROOT) and not dest.is_relative_to(args.matrix.resolve()),
        "Use private scratch",
    )
    require(not any((dest / f"{key}-{args.group}").exists() for key, _ in jobs), "Keep first attempts")
    dest.mkdir(mode=0o700, exist_ok=True)
    failed = []
    for key, choices in jobs:
        code = run(
            argparse.Namespace(
                pins=pins,
                matrix=args.matrix,
                output=dest / f"{key}-{args.group}",
                explain=False,
                groups=[args.group],
                cases=choices.cases,
                views=list(choices.views),
                engines=list(choices.engines),
                browsers=args.browsers,
            )
        )
        if code:
            failed.append(key)
        print("observed", key, args.group, code, flush=True)
    return int(bool(failed))


def export(args, jobs, matrix, source, batch=BATCH):
    require(not args.group, "Publish every applicable group together")
    builds = {}
    for g in "ABCD":
        target, proof = checked_group(matrix, source, g)
        builds[g] = proof, tls_files(target / "frontend/dist")
    for key, choices in jobs:
        folders = [args.private / f"{key}-{g}" for g in choices.groups]
        rows = collect(folders, choices.scope(), batch, builds)
        with (args.publish / (key + ".jsonl")).open("x") as file:
            for row in rows:
                print(json.dumps(row, separators=(",", ":")), file=file)
        print(key, len(rows), sum(not row["passed"] for row in rows))
    return 0


def main():
    from candidate_series import CANDIDATES, joint_sources

    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("matrix", type=Path)
    p.add_argument("private", type=Path)
    p.add_argument("suites", choices=tuple(SUITES), nargs="+")
    p.add_argument("--number", choices=("007", *CANDIDATES), default="007")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--group", choices=tuple("ABCD"))
    mode.add_argument("--publish", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = p.parse_args()
    jobs = selection(args.suites)
    require(all(set(c.cases) <= CASES.keys() for _, c in jobs), "Unknown scenario")
    matrix = args.matrix.absolute()
    if args.number == "007":
        pins, batch = PINS, BATCH
        source = context(matrix, read_pins(PINS))
        require(source[0]["batch"] == BATCH, "Wrong joint batch")
    else:
        pins, batch, source = joint_sources(args.number, matrix)
    if args.publish:
        return export(args, jobs, matrix, source, batch)
    return execute(args, jobs, pins)


if __name__ == "__main__":
    sys.exit(main())
