"""INT-061. Verify FE13's actual receipt and channel checks using the same Python baseline."""

from batch import FE, ROOT, read_pins, require
from goal_flows import replace_once
import paired
import replay
from review_016 import CHECKS


GUARD = "receipt-scope"
BINDING = "binding-close"
LEGACY = "receipt-legacy"
DETAIL = """  recordFailureCounts({
    unknown: Number(await unknown.isVisible()),
    cards: await card.count(),
    pending: Number(await pending(page, a)),
    draft: Number(await draft()),
    denied: Number(await denial.isVisible()),
    marked: Number(await marked()),
    disabled: Number(await sendButton.isDisabled()),
    review: Number(await review.isVisible()),
    quiet: Number(quiet()),
  })
"""
COMMANDS = {GUARD: "fe13_receipt_guard_pair", BINDING: "fe13_binding_exit"}
MENU = ["FE13.binding.menu", "W23-014", "FE3.account.scope"]
HISTORICAL = ["W21-129", "W21-130", "W17-077", "W21-007", "FE3.account.scope"]
HIDDEN = dict(unknown=0, cards=0, pending=1, draft=1, denied=1, marked=0, disabled=1, review=1, quiet=1)

# Preserve the FE runner's deferred error check, both WSS and native post-checks,
# plus the final exit code. Relay its browser report for paired's TLS checks.
EXPORT = """    import sys

    browser = report.get("browser", {})
    details = report.pop("paired", {})
    tags = browser.get("categories", [])
    clues = [tag for tag in tags if tag in ("timeout", "uncaught", "routeFetch", "routeFulfill")]
    if "nodeExit" in report:
        print("RC_NODE " + json.dumps([report["nodeExit"], bool(browser.get("output")), clues]),
              file=sys.stderr, flush=True)
    summary = dict(details, backend="python", **report.pop("assets", {}), binding=report)
    print(json.dumps(summary, separators=(",", ":")), flush=True)"""


def install(src, scenarios, group):
    require(
        group in ("A", "B")
        and not (src / ".git").exists()
        and set(scenarios) in ({"clients", *COMMANDS}, {"clients", GUARD, LEGACY}),
        "Run both independent FE13 probes on a private Python pair",
    )
    if LEGACY in scenarios:
        guard = src / "scripts/frontend_acceptance/fe13_receipt_guard_pair.mjs"
        require(
            paired.digest(guard) == "7097c580f713c6401b36b71486d774d7b045db1553ac49dbd1e27eb324f46213",
            "Review changed guard",
        )
        marker = "  check(\n    'FE13.guard.W17-086',"
        guard.write_text(
            "import { recordFailureCounts } from './registry_fixture.mjs'\n"
            + replace_once(guard.read_text(), marker, DETAIL + marker)
        )
        return
    path = src / "scripts/frontend_acceptance/fe13_binding_exit.py"
    require(
        paired.digest(path) == "75fab064ba3bb5ffa09ddb3b6ef58d4c7c6ffcd01e52463f6f88ba7d5ae42cdc",
        "Review changed binding verifier",
    )
    original = '            if result["nodeExit"] or not result["validated"]:'
    code = replace_once(
        path.read_text(),
        original,
        "            if out:\n                report['paired'] = json.loads(out)\n" + original,
    )
    code = replace_once(code, '    print(json.dumps(report, separators=(",", ":")), flush=True)', EXPORT)
    path.write_text(code)


def assess(row, report):
    if row["case"] == "clients":
        return True
    if row["case"] == LEGACY:
        return row["checks"] == HISTORICAL
    if row["case"] == GUARD:
        if "failureCounts" in report:
            counts = report["failureCounts"]
            if counts != HIDDEN or not all(type(v) is int for v in counts.values()):
                return False
        return row["checks"] == [*CHECKS, "FE3.account.scope"]
    observed = report.get("binding", {})
    app = observed.get("service", {})
    channels = observed.get("channels", {})
    browser = observed.get("browser", {})
    expected = "manual" if row["group"] == "A" else "automatic"
    return (
        row["case"] == BINDING
        and row["checks"] == MENU
        and browser.get("validated") is True
        and browser.get("stderr") is False
        and browser.get("menu") == expected
        and observed.get("nodeExit") == 0
        and observed.get("failures") == []
        and all(app.get(key) is True for key in ("checked", "verified", "distinct"))
        and all(app.get(key) == 2 for key in ("links", "closed", "sinks"))
        and app.get("bytes") == 0
        and app.get("fresh") == 1
        and all(channels.get(key) == 2 for key in ("started", "accepted", "returned", "closeRequested"))
        and all(channels.get(key) in (1000, 1001, 1005) for key in ("disconnect1", "disconnect2"))
        and channels.get("otherClose", 0) == 0
    )


def main():
    parser = replay.parser(__doc__)
    parser.add_argument("--group", choices=list("AB"), required=True)
    parser.add_argument("--engines", choices=paired.ENGINES, nargs="+", default=["firefox"])
    parser.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop"])
    parser.add_argument(
        "--detail", action="store_true", help="Separate denial observations and original guard"
    )
    args = parser.parse_args()
    require(
        read_pins(args.pins)[FE] == read_pins(ROOT / "integration/batches/017.json")[FE],
        "Review the FE13 receipt and terminal script revisions",
    )
    args.groups = [args.group]
    args.cases = list(COMMANDS)
    menu = "manual" if args.group == "A" else "automatic"
    commands = COMMANDS | {BINDING: COMMANDS[BINDING] + " --menu " + menu}
    if args.detail:
        commands = {GUARD: COMMANDS[GUARD], LEGACY: "receipt_publication_pair --case guard"}
        args.cases = list(commands)
    return replay.run(args, prepare_extra=install, cases=commands, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
