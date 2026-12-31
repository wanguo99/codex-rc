"""Repeat the B touch refusal with the same assertions and only sanitized console categories."""

from types import SimpleNamespace

from candidate_controls import bound
import replay
import replay_trace
import supplement_018_reconcile_denial as refusal
from upload_018_console import extend


def instrument(src, contracts):
    active = replay_trace.install(src, contracts)
    extend(src / "scripts/frontend_acceptance/replay_trace.mjs")
    return active


def prepare(src, scenarios, group):
    refusal.prepare(src, scenarios, group)


if __name__ == "__main__":
    args = replay.parser(__doc__).parse_args()
    refusal.fixed(args.pins)
    args.groups = ["B"]
    args.cases = list(refusal.CASES)
    args.engines = ["chromium"]
    args.views = ["touch"]
    observer = SimpleNamespace(__file__=replay_trace.__file__, install=instrument, check=replay_trace.check)
    raise SystemExit(
        bound(replay.run, replay_trace=observer)(
            args, prepare_extra=prepare, assess=refusal.assess, select_goals=None, cases=None
        )
    )
