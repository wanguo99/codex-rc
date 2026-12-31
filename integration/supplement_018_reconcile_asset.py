"""Follow B touch console entries with exact same-origin asset identities and fixed error classes."""

from types import SimpleNamespace

from candidate_controls import bound
import replay
import replay_trace
import supplement_018_reconcile_console as console
import supplement_018_reconcile_denial as refusal
import upload_018_asset as asset


def prepare(src, scenarios, group):
    refusal.prepare(src, scenarios, group)


if __name__ == "__main__":
    args = replay.parser(__doc__).parse_args()
    refusal.fixed(args.pins)
    args.groups = ["B"]
    args.cases = list(refusal.CASES)
    args.engines = ["chromium"]
    args.views = ["touch"]
    install = bound(asset.instrument, hook=console.instrument)
    observer = SimpleNamespace(__file__=replay_trace.__file__, install=install, check=replay_trace.check)
    raise SystemExit(
        bound(replay.run, replay_trace=observer)(
            args, prepare_extra=prepare, assess=refusal.assess, select_goals=None, cases=None
        )
    )
