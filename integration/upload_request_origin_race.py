"""Force a read-only command refresh beside the second directory GET, never a second upload."""

from functools import partial
from hashlib import sha256

from batch import FE, ROOT, git, require
from candidate_controls import bound
from goal_flows import replace_once
import replay
from upload_018 import OBSERVER, fixed
import upload_request_origin as origin

RACE = """
  const witness = {}
  let allow
  const refreshed = new Promise(resolve => { allow = resolve })
  function afterCommand(record) {
    if (!record || record.kind !== 'H086' || !witness.trigger || record.start < witness.trigger) return
    if (record.frame < profile.spans[2][0] || record.frame >= profile.spans[2][1]) return
    if (witness.control) return
    witness.control = record.start
    allow()
  }
  function extraRead() {
    if (this.status !== 201) return
    witness.trigger = stamp()
    gate.extra(scope).then(() => { witness.completed = true }, () => { witness.completed = false })
  }
"""


def fixtures(group, strict):
    source = git(ROOT, "show", fixed()[FE] + ":" + OBSERVER)
    require(
        sha256(source).hexdigest() == "3579c0b435c2e3bca5248de39724532a98cee9ba989391d8f38562d0ab4d448f",
        "Unknown workspace helper",
    )
    helper = source.decode()
    helper = helper[helper.index("  function mountedPort(") : helper.index("  const calls = []")]
    files = origin.fixtures(group, strict)
    text = files[origin.paths.PAIR].decode()

    def patch(old, new):
        nonlocal text
        text = replace_once(text, old, new)

    patch("  const requests = []", RACE + "  const requests = []")
    patch("      requests: requests.map(", "      witness,\n      requests: requests.map(")
    patch(
        "      requests.push(upload)",
        """      requests.push(upload)
      if (upload.sent === 0) this.addEventListener('load', extraRead, {capture:true, once:true})""",
    )
    patch(
        "  const directPicker =",
        "  await page.evaluate(() => {\n"
        + helper
        + """
    window.destinationGate.extra = scope => port.readCommandControl(
      {target:scope.target, epoch:scope.epoch, threadId:scope.thread}, new AbortController().signal,
    )
  })
  const directPicker =""",
    )
    # Both selectors see the same ordering. A real command H086 reaches the filter
    # before the already dispatched second-directory reply can proceed.
    patch(
        "    if (paused && !(gate.allowControl",
        """    if (origin?.kind === 'H086' && origin.sent === 1 &&
        origin.frame >= profile.spans[1][0] && origin.frame < profile.spans[1][1]) {
      await refreshed
      witness.resume = stamp()
    }
    if (paused && !(gate.allowControl""",
    )
    patch("        await older", "        afterCommand(origin)\n        await older")
    patch("    if (origin) origin.delivered", "    afterCommand(origin)\n    if (origin) origin.delivered")
    return files | {origin.paths.PAIR: text.encode()}


def observations(raw, group, case):
    page = dict(raw, origin=dict(raw["origin"]))
    witness = page["origin"].pop("witness")
    require(
        witness.keys() <= {"trigger", "control", "resume", "completed"}
        and all(type(v) is int and 0 < v < 10000 for k, v in witness.items() if k != "completed")
        and type(witness.get("completed", False)) is bool,
        "Invalid read-order evidence",
    )
    return dict(origin.observations(page, group, case), witness=witness)


def matches(case, page, host):
    witness = page["witness"]
    return (
        origin.matches(case, page, host)
        and witness.get("completed") is True
        and witness["trigger"] < witness["control"] < witness["resume"]
        and any(
            r["kind"] == "H086"
            and r["role"] == "command"
            and r["start"] == witness["control"]
            and r.get("status") == 200
            for r in page["requests"]
        )
    )


def driver(group, strict):
    d = origin.driver(group, strict)
    d.__file__ = __file__
    d.fixtures = partial(fixtures, group, strict)
    d.readout = bound(origin.paths.readout, observations=observations, matches=matches)
    return d


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("group", choices=("C", "D"))
    cli.add_argument("--strict", action="store_true")
    with replay.interruptible():
        raise SystemExit(bound(origin.run, driver=driver, __file__=__file__)(cli.parse_args()))
