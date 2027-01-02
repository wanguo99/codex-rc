"""INT-060. Distinguish a cancelled navigation, interrupted body, and a real H064 failure."""

from batch import require, ROOT, read_pins
import replay_refresh
import replay
from scripts.build.common import digest

FLAGS = {
    "nav-cancel": ("--hold-limits", 4000),
    "nav-body": ("--hold-limits-body", 950),
    "nav-fast": ("--hold-limits-body", 120),
    "nav-cut": ("--cut-limits-body", 950),
    "nav-disconnect": ("--cut-limits-body", 950),
}
CASES = {
    name: f"fe13_blank_pair --case immediate --cancel-reload {flag} --reload-ms {delay}"
    + (" --observe-reconnect" if name == "nav-disconnect" else "")
    for name, (flag, delay) in FLAGS.items()
}
FIXTURES = {
    "py": "4918e0ea72e7672fe8b4e873c143ebacb82db8eae4dd24294d3eafe0953b292a",
    "mjs": "52727480863645fe0f2fef2765641026d8499dda914308943206330a53faeba5",
}


def install(src, scenarios, group):
    require(
        group in ("A", "B") and set(scenarios) <= {"clients", *FLAGS}, "Python navigation fixture required"
    )
    for ext, sha in FIXTURES.items():
        require(
            digest(src / "scripts/frontend_acceptance" / ("fe13_blank_pair." + ext)) == sha,
            "Review navigation input",
        )


def assess(row, report):
    name = row["case"]
    if name == "clients":
        return True
    flag, delay = FLAGS[name]
    timing = dict(held=1, delayMs=delay, cancelled=1, reloads=2)
    events = report.get("events", {})
    if flag == "--cut-limits-body":
        timing["truncated"] = 1
    if name == "nav-disconnect":
        # One credential-free entry probe on reconnect, separate from the two navigations.
        timing["entryReads"] = 1
    if report.get("timing") != timing or not all(type(v) is int for v in report["timing"].values()):
        return False
    if name != "nav-cancel" and not (
        events.get("limitsHeaders") == 200
        and events.get("limitsInterrupted") == 1
        and not events.get("limitsFinished")
    ):
        return False
    page = {"F16-011.cancel"}
    if name == "nav-disconnect":
        if not (
            events.get("connections") == 2
            and events.get("disconnected") == 1
            and events.get("quotaReads") == 2
            and events.get("quotaInterval", 0) >= 30000
            and events.get("quotaAt1", 0) > 0
            and events.get("quotaAt2", 0) - events["quotaAt1"] == events["quotaInterval"]
        ):
            return False
        page = page | {"W20-057/066"}
    return "INT-035.pending" in row["checks"] and replay_refresh.blank_result("blank-immediate", report, page)


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    cli.add_argument("--groups", nargs="+", choices=["A", "B"], required=True)
    args = cli.parse_args()
    require(read_pins(args.pins) == read_pins(ROOT / "integration/batches/019.json"), "Expected 019")
    args.views = ["desktop", "touch"]
    args.engines = ["firefox"]
    raise SystemExit(replay.run(args, cases=CASES, prepare_extra=install, assess=assess))
