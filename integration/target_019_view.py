"""INT-029. Run the original WebKit A/C full upload fixture with one 019 registry export."""

from types import SimpleNamespace

from batch import ROOT, require
from candidate_controls import bound
import replay
import replay_trace
from scripts.build.common import digest
import target_019_layout as layout
import upload_018

PINS = ROOT / "integration/batches/019.json"
EXPORTED = "7a8e28885754c2a2b7a0603e07335014b2845cce91e29d367e75a9b697304ae5"
TRACED = "c61decb5d01bb4c70f53d5339b44d4200d4e0923b474cacb85fa05402cc36907"
OBSERVER = "3a27a5e83f9cab9d61f3b4d5b987916cdbf79c16fa096d374d27ecf6957933f7"


def prepare(src, scenarios, group):
    require(
        group in ("A", "C") and scenarios == ["clients", "uploads"] and not (src / ".git").exists(),
        "Run the fixed 019 A/C inputs in an isolated harness",
    )
    folder = src / "scripts/frontend_acceptance"
    registry = folder / "registry_fixture.mjs"
    require(digest(registry) == replay_trace.REGISTRY_019, "Changed 019 registry")
    with registry.open("a") as stream:
        stream.write("\nexport { report }\n")
    require(digest(registry) == EXPORTED, "Unexpected 019 registry export")
    upload_018.attachments(folder)
    require(digest(folder / "upload_018_probe.mjs") == OBSERVER, "Changed attachment observer")


def main():
    cli = replay.parser(__doc__)
    args = cli.parse_args()
    layout.selected("019")
    require(args.pins.resolve() == PINS, "Use 019")
    args.groups, args.engines, args.views, args.cases = (
        list("AC"),
        ["webkit"],
        ["desktop", "touch"],
        ["uploads"],
    )
    trace = SimpleNamespace(
        __file__=replay_trace.__file__,
        check=replay_trace.check,
        install=bound(replay_trace.install, REGISTRY=EXPORTED),
    )
    return bound(replay.run, replay_trace=trace)(
        args, prepare_extra=prepare, assess=upload_018.assess, cases=None, select_goals=None
    )


if __name__ == "__main__":
    raise SystemExit(main())
