"""Recheck 023 FE waits with genuine and deliberately interrupted navigation, one group per run."""

from hashlib import sha256
import json
from types import SimpleNamespace

from batch import ROOT, git, require
from candidate_controls import bound
import replay
import replay_trace
from scripts.build.common import digest
import waits_022

LOCK = "1d49eeb2ecb2b722dcbef20207900e481128938a1acd65b0217b21c9886e24f9"
BATCH = "9c1010a622fe47028f65f421caf1ce2a"
PREVIOUS = "529256d7ae5b4dce1200e725f1a1b69c1feeed3e"
SOURCES = {
    "interaction_pair": "1336588a0755065b252368fa350838b24c712f820140996b5f5989d87ebc35bc",
    "fe11_selection_pair": "fcd05553dfbebde28ac1ff7f8ecef1a08ffa7dab46a1cf077c6c994c05858aa0",
    "registry_fixture": "f51c8f48691c3fce72f4ac4469ed352693cc804c9317b1a6f6b3615b746b84e6",
    "held_response": "38217771236ef17e6cd335865862bede2daf803424da4d6535112ee9a5239e2f",
}
MODES = ("normal", "before", "after")
NAVIGATE = "await page.goto(origin)"
INJECT = "throw new Error('synthetic navigation failure')"


def script(name):
    return f"scripts/frontend_acceptance/{name}.mjs"


def fixture(text, name, mode):
    require(mode in MODES and sha256(text.encode()).hexdigest() == SOURCES.get(name), "Changed 023 wait")
    if mode == "normal" or name == "held_response":
        return text
    if mode == "before":
        old = git(ROOT, "show", PREVIOUS + ":" + script(name)).decode()
        return waits_022.adapt(old, name, "before")
    if name == "registry_fixture":
        return text
    require(text.count(NAVIGATE) == 1, "Unexpected navigation site")
    return text.replace(NAVIGATE, INJECT)


def registry(mode):
    require(mode in MODES, "Unknown comparison")
    return replay_trace.REGISTRY_019 if mode == "before" else SOURCES["registry_fixture"]


def run(args):
    group, separator, mode = args.output.name.partition("-")
    require(
        digest(args.pins) == LOCK
        and json.loads((args.matrix / "versions.json").read_bytes())["batch"] == BATCH
        and group in {"B", "D"}
        and separator
        and mode in MODES,
        "Expected 023 and B-normal, B-before, B-after or D equivalents",
    )
    args.groups, args.cases = [group], ["clients", "selection"]
    args.engines, args.views = ["chromium"], ["touch"]

    def prepare(src, scenarios, selected):
        require(selected == group and scenarios == args.cases and not (src / ".git").exists(), "Wrong slot")
        for name in SOURCES:
            path = src / script(name)
            require(path.resolve() == path and path.stat().st_nlink == 1, "Expected private copy")
            text = path.read_text()
            changed = fixture(text, name, mode)
            if changed != text:
                path.write_text(changed)

    # Scope each registry digest to this attempt. The shared historical reader stays unchanged.
    install = bound(replay_trace.install, REGISTRY=registry(mode))
    trace = SimpleNamespace(**(vars(replay_trace) | {"install": install}))
    execute = bound(replay.run, replay_trace=trace)
    return execute(args, prepare_extra=prepare, select_goals=None, cases=None, assess=None)


if __name__ == "__main__":
    raise SystemExit(run(replay.parser(__doc__).parse_args()))
