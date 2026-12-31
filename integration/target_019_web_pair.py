"""019 A/C original Web. Keep invalid replies, refusal, network loss and natural expiry distinct."""

from pathlib import Path
import argparse

from account_recheck import inject
from batch import require
from paired import ENGINES
from receipt_guard_probe import once
import replay
from scripts.build.common import digest
from target_019_web import PINS, PINS_SHA

DELAYS = {
    "registry-invitations": ("W03-153", "W03-154"),
    "registry-recovery": ("W03-152",),
    "registry-deadline": ("W03-148", "W03-149", "W03-150", "W03-151"),
}
IDENTITY = {f"W03-{n}" for n in range(181, 189)}
PROFILES = {
    "read": ["history", "goal-usage"],
    "identity": ["registry-links"],
    "rate": ["registry-links-unavailable"],
    "network": ["registry-invitations", "registry-recovery"],
    "deadline": list(DELAYS),
}
TARGETS = {
    "invitation_pair": "323ba7a775c2849503cbee507cdeedfebde36c2e3c436e6ca00701c2868573e9",
    "issued_recovery_pair": "3b2b611e5b3985ac39d08a186a45798821e0edb857fb8bd408f06d68233a067c",
    "recovery_deadline_pair": "0118ce2c1d232555ee7bef0705fc18ed9de452467597cb0fa616f574b3689c1a",
}
DELAY = "cbb4d628f7b3ccc765c5cff59e50fd97ff18d6bbd1d3b6a6b4b72e40a681c840"
REGISTRY = "fedc709a77076707a7a88a0f49c8c7ea6e480908a7869234ca0b0dca7bc16173"


def prepare(src, scenarios, group):
    require(group in ("A", "C"), "Original Web only")
    if "registry-invitations" not in scenarios:
        return
    natural = "registry-deadline" in scenarios
    directory = src / "scripts/frontend_acceptance"
    entry = directory / "fe11_registry_pair.py"
    require(
        digest(entry) == REGISTRY and digest(directory / "account_delay.mjs") == DELAY, "Changed timer source"
    )
    if natural:
        marker = '{"RC_FE11_REGISTRY": args.case}'
        entry.write_text(
            once(
                entry.read_text(),
                marker,
                '{"RC_FE11_REGISTRY": args.case, "RC_FE13_ACCOUNT_WALL_CLOCK": "1"}',
            )
        )
    for stem, expected in TARGETS.items():
        path = directory / (stem + ".mjs")
        require(digest(path) == expected, "Changed account test")
        raw = path.read_text()
        if natural:
            # The source uses substring matching. Additionally require the complete reviewed wording.
            text = once(raw, "hasText: '请求超时，结果待核对'", "hasText: /^请求超时，结果待核对$/")
        elif stem != "recovery_deadline_pair":
            text = inject(raw, stem == "invitation_pair", "network")
            text = once(text, "text.includes('网络')", "text === '网络连接异常，请核对操作结果。'")
        else:
            continue
        path.write_text(text)


def valid_timer(record):
    return (
        type(record) is dict
        and set(record) == {"expected", "elapsed"}
        and type(record["expected"]) is int
        and record["expected"] == 15000
        and type(record["elapsed"]) is int
        and 15000 <= record["elapsed"] <= 2**53 - 1
    )


def verify(profile, row, report):
    case = row["case"]
    labels = row["checks"]
    timers = report.get("accountDeadlines", [])
    if not isinstance(timers, list) or not all(map(valid_timer, timers)):
        return False
    if case == "clients":
        return not timers
    require(case in PROFILES[profile], "Unknown case")
    if profile == "deadline":
        expected = DELAYS[case]
        confirmation = [
            "W03-152.readback" if x == "W03-152" else x + ".verified" for x in expected if x != "W03-148"
        ]
        return len(timers) == len(expected) and all(labels.count(x) == 1 for x in (*expected, *confirmation))
    if timers:
        return False
    if profile == "network":
        controls = [tag for tag in labels if tag.startswith("INT.account.")]
        return controls == ["INT.account.network.network", "INT.account.retry"] * len(
            DELAYS[case]
        ) and not set(labels).intersection(DELAYS[case])
    if profile in ("identity", "rate"):
        return IDENTITY.issubset(labels)
    if case == "history":
        return {"FE13.paging.first", "FE13.paging.late", "FE13.R52.notice", "W08-119", "W08-120"}.issubset(
            labels
        )
    return {"FE8.usage.wait", "FE8.usage.hidden", "W19-700", "W19-700.action", "W19-700.manual"}.issubset(
        labels
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("group", choices=["A", "C"])
    cli.add_argument("profile", choices=PROFILES)
    cli.add_argument("--engines", nargs="+", choices=ENGINES, default=["chromium"])
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    require(digest(PINS) == PINS_SHA, "Wrong 019 pins")
    args.pins = PINS
    args.groups = [args.group]
    args.views = ["desktop", "touch"] if args.profile == "read" else ["desktop"]
    args.cases = PROFILES[args.profile]
    args.explain = False

    def assess(row, report):
        return verify(args.profile, row, report)

    return replay.run(args, prepare_extra=prepare, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
