"""Keep an early rejection observable until its original await in 022 paired fixtures."""

from hashlib import sha256
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
from decision_022 import LOCK
import paired
import replay
import replay_trace
from scripts.build.common import digest

# Observe at registration, throw the same error at consumption. The promise
# never rejects between the caller's navigation and login steps.
EARLY = """
function heldResponse(promise) {
  const outcome = promise.then(value => () => value, error => () => { throw error })
  return async () => (await outcome)()
}
"""
SOURCES = {
    "interaction_pair": ("targets", "8d3af1986ac4219b13f91007e2ddee2d88417735bb1b420dfe6ea4f7e791f409"),
    "fe11_selection_pair": ("first", "0274c94b5cfa0cd32142be074b2e212ee6d4dcc6030599dbaef836e172263ca4"),
    "registry_fixture": ("ready", replay_trace.REGISTRY_019),
}


def adapt(text, name, mode):
    var, expected = SOURCES[name]
    require(sha256(text.encode()).hexdigest() == expected, "Review changed paired input")
    session = name == "registry_fixture"
    address = "auth + 'session'" if session else "api + 'targets'"
    wait = f"page.waitForResponse({address})"
    consume = f"(await {var}).json()"
    require(text.count(wait) == text.count(consume) == 1, "Unexpected await")
    require(mode in {"normal", "before", "after"}, "Unknown diagnostic mode")
    if not session and mode != "normal":
        # Fail after arming H045. Teardown rejects the still-pending response.
        anchor = "await page.goto(origin)"
        require(text.count(anchor) == 1, "Unknown navigation")
        text = text.replace(anchor, "throw new Error('synthetic navigation failure')")
    if mode == "before":
        return text
    return text.replace(wait, f"heldResponse({wait})").replace(consume, f"(await {var}()).json()") + EARLY


def run(args):
    require(
        digest(args.pins) == LOCK
        and args.groups == ["B", "D"]
        and args.cases == ["clients", "selection"]
        and args.engines == ["chromium"]
        and args.views == ["touch"]
        and not args.explain,
        "Expected 022 B/D Chromium touch",
    )
    mode = args.output.name
    require(mode in {"normal", "before", "after"}, "Use a distinct diagnostic directory")
    registry = set()

    def prepare(src, scenarios, group):
        for name in SOURCES:
            path = src / f"scripts/frontend_acceptance/{name}.mjs"
            require(path.is_relative_to(src) and path.resolve() == path, "Unexpected fixture")
            path.write_text(adapt(path.read_text(), name, mode))
            if name == "registry_fixture":
                registry.add(digest(path))

    def install(src, contracts):
        require(len(registry) == 1, "Mixed registry versions")
        return bound(replay_trace.install, REGISTRY=next(iter(registry)))(src, contracts)

    trace = SimpleNamespace(**(vars(replay_trace) | {"install": install}))
    execute = bound(replay.run, replay_trace=trace)
    return execute(args, prepare_extra=prepare, select_goals=None, cases=None, assess=None)


if __name__ == "__main__":
    raise SystemExit(bound(paired.cli, run=run)())
