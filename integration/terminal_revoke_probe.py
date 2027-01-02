"""Isolated B-only controls. Keep the original assertion failure even when cleanup succeeds."""

from hashlib import sha256
import json

from batch import require
from scripts.build.common import digest
import terminal_revoke as base

LANE = "observer"
MODES = ("passive", "early", "late", "matched")
HELPER = "terminal_revoke_observer.mjs"
OBSERVER = "4d91ce73650531a04425400ab7a705535944b4e711d17bea5ff9030716e8ac6b"
FIXTURE = "workspace/revoke-fixture.mjs"


def suite(mode):
    require(mode in MODES, "Unknown control")
    lines = base.original(base.SUITE).decode().splitlines(keepends=True)

    def change(n, marker, new):
        require(lines[n - 1].count(marker) == 1, "Changed control source")
        lines[n - 1] = lines[n - 1].replace(marker, new)

    change(4, "../workspace/fixture.mjs", "../" + FIXTURE)
    change(4, "\n", f"\nimport {{ observe }} from './{HELPER}'\n")
    change(
        63,
        "check, closed",
        """check, closed, counters: () => ({
      connections, bytes, opens: controls.filter(Array.isArray).length,
      closes: controls.filter(x => x === 'close').length, total: controls.length,
      commands: ctx.commandWrites.length, lifecycle: ctx.lifecycleWrites.length,
      settings: ctx.settingsWrites.length,
    })""",
    )
    change(
        72,
        "const { pane, entry, check, closed }",
        f"""const probe = observe(ctx, {json.dumps(mode)})
        let originalFailure
        const {{ pane, entry, check, closed, counters }}""",
    )
    change(
        75,
        "check([open])",
        """check([open])
        try {
          await probe.prepare(closed)""",
    )
    change(85, "east.manageable = false", "{ east.manageable = false; probe.mark() }")
    change(89, "'**/api/v2/targets'", "probe.condition")
    change(90, "ctx.publish()", "ctx.publish(); probe.release()")
    change(
        91,
        "const fresh = (await (await roster).json()).items.find((target) => target.id === 'east')",
        """const response = await roster
          const fresh = (await response.json()).items.find((target) => target.id === 'east')
          probe.select(response, fresh)""",
    )
    # On a first-response mismatch record the original assertion, execute only
    # the existing passive close checks, and rethrow. Never dispatch a new action.
    change(
        93,
        "assert.equal(fresh.manageable, change !== 'revoked')",
        """try {
            assert.equal(fresh.manageable, change !== 'revoked')
          } catch (error) {
            probe.data.mismatched = true
            originalFailure = error
          }""",
    )
    change(95, "\n", "\n        probe.data.detached = true\n")
    change(
        100,
        "check([open, 'close'])",
        """check([open, 'close'])
        probe.data.checked = true
        if (originalFailure) throw originalFailure
        } finally {
          await probe.finish(pane, counters)
        }""",
    )
    return "".join(lines).encode()


def projected():
    path = base.HERE / HELPER
    require(path.resolve() == path and digest(path) == OBSERVER, "Changed observer")
    fixture = base.original(base.FIXTURE).decode()
    old = "\n      await route.fulfill({ json })\n    }\n    if (options.serviceWorkers)"
    require(fixture.count(old) == 1, "Different API fixture")
    before = """
      if (req.method() === 'GET' && path === api + '/targets' && globalThis.rosterObservation) {
        const pending = globalThis.rosterObservation(req, json)
        if (pending) {
          const snapshot = structuredClone(json)
          await pending
          return route.fulfill({ json: snapshot })
        }
      }"""
    return {
        FIXTURE: fixture.replace(old, before + old).encode(),
        "fe13/" + HELPER: path.read_bytes(),
        **{f"fe13/revoke-{m}.test.mjs": suite(m) for m in MODES},
    }


def fingerprints():
    return dict(
        **base.fingerprints(),
        observer=digest(base.HERE / "terminal_revoke_probe.py"),
        probes={k: sha256(v).hexdigest() for k, v in projected().items()},
    )


def binding(matrix):
    targets, meta = base.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Unexpected mode")
    return [f"B-{e}-{m}" for e in base.batch.lab.ENGINES for m in MODES]


def arguments(lane, label):
    require(label in profiles(lane), "Unknown observer profile")
    _, engine, mode = label.split("-")
    return base.command(engine, f"fe13/revoke-{mode}.test.mjs")


def verify(src, meta, group):
    base.verify(src, meta, group)
    for name, content in projected().items():
        path = src / base.FE / name
        require(path.resolve() == path, "Linked observer")
        if not path.exists():
            with path.open("xb") as f:
                f.write(content)
        require(digest(path) == meta["probes"][name], "Different observation")


if __name__ == "__main__":
    raise SystemExit(base.cli(LANE, globals()))
