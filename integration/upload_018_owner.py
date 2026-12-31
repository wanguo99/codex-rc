"""Isolate 018 directory owners after cross-file races. Retain the HTTP and SFTP assertions."""

from functools import partial
from hashlib import sha256
import json
from types import SimpleNamespace

from batch import FE, ROOT, git, require
from candidate_controls import bound
from goal_flows import replace_once
import replay
from upload_018 import OBSERVER, fixed
import upload_018_paths as paths
import upload_018_paths_results as results

# Only move the second H086 delivery barrier. Keep observing every actual HTTP request and result.
MOUNT = """
    ownership: { reads: [], refreshes: 0 },
    mount(port) {
      const owner = this.ownership
      const command = port.readCommandControl
      const directory = port.readProjectDirectory
      port.readCommandControl = function (...args) {
        owner.refreshes++
        return command.apply(this, args)
      }
      port.readProjectDirectory = async function (ref, ...args) {
        const started = stats.sentSizes.length
        const selection = tracking.counters.choices
        const reply = await directory.call(this, ref, ...args)
        const matching = ref.target === scope.target && ref.epoch === scope.epoch &&
          ref.threadId === scope.thread && reply.cwd === '/workspace' && reply.version === scope.version
        owner.reads.push([started, selection, stats.sentSizes.length, matching])
        if (arm && started === scope.index) {
          stats.heldVersion = matching
          arm = false
          stats.held++
          if (late) gate.pause()
          await older
          stats.released++
        }
        return reply
      }
    },
"""
CONFIRM = """
        const details = await page.evaluate(() => window.destinationGate.ownership)
        counts.owner = details
        check('INT.destination.owner',
          JSON.stringify(details.reads) === JSON.stringify([[0,1,0,true],[1,1,1,true]]),
          '两次真实逐件读取分别在首件前和第二件前核对当前目标、代次、会话与版本')
"""


def fixtures(*, observe=False):
    source = git(ROOT, "show", fixed()[FE] + ":" + OBSERVER)
    require(
        sha256(source).hexdigest() == "3579c0b435c2e3bca5248de39724532a98cee9ba989391d8f38562d0ab4d448f",
        "Review 018 observer",
    )
    helper = source.decode()
    helper = helper[helper.index("  function mountedPort(") : helper.index("  const calls = []")]
    files = paths.fixtures()
    text = files[paths.PAIR].decode()
    start = text.index("      if (arm && original && row")
    end = text.index("      if (!original) stats.movedControl++", start)
    mount = MOUNT
    if observe:
        # Keep the old fetch barrier. Record whether the real second read
        # had even started when the old filter picked a response to hold.
        block = mount[mount.index("        if (arm && started") : mount.index("        return reply")]
        mount = replace_once(mount, block, "")
        mount = replace_once(mount, "reads: [], refreshes: 0", "reads: [], refreshes: 0, started: 0")
        mount = replace_once(
            mount, "        const started =", "        owner.started++\n        const started ="
        )
        text = replace_once(
            text,
            "        stats.heldPhase = row.phase",
            "        gate.ownership.heldAt = gate.ownership.started\n        stats.heldPhase = row.phase",
        )
    else:
        text = replace_once(text, text[start:end], "")
    text = replace_once(text, "    begin(data) {", mount + "    begin(data) {")
    text = replace_once(
        text,
        "  const directPicker =",
        "  await page.evaluate(() => {\n"
        + helper
        + "    window.destinationGate.mount(port)\n  })\n  const directPicker =",
    )
    text = replace_once(
        text,
        "        await note.waitFor()\n        await more.waitFor()",
        "        await note.waitFor()\n" + CONFIRM + "        await more.waitFor()",
    )
    text = replace_once(
        text,
        "    if (!counts.transport) counts.transport = await snapshot()",
        """    counts.owner = await page.evaluate(() => window.destinationGate.ownership)
    if (!counts.transport) counts.transport = await snapshot()""",
    )
    return files | {paths.PAIR: text.encode()}


def observations(input_page, group, case):
    page = dict(input_page)
    owner = page.pop("owner", None)
    safe = paths.observations(page, group, case)
    if owner is not None:
        require(
            {"reads", "refreshes"} <= owner.keys() <= {"reads", "refreshes", "started", "heldAt"}
            and all(type(owner[k]) is int and owner[k] >= 0 for k in ("started", "heldAt") if k in owner)
            and type(owner["refreshes"]) is int
            and owner["refreshes"] >= 0
            and isinstance(owner["reads"], list)
            and all(
                type(matches) is bool and all(type(n) is int and n >= 0 for n in (start, chosen, end))
                for start, chosen, end, matches in owner["reads"]
            ),
            "Unexpected directory owner",
        )
        safe["owner"] = owner
    return safe


def matches(case, page, host):
    return (
        case in ("visibleAfterFirst", "afterFirst")
        and page.get("owner", {}).get("reads") == [[0, 1, 0, True], [1, 1, 1, True]]
        and ("started" not in page["owner"] or page["owner"].get("heldAt") == page["owner"]["started"] == 2)
        and page["transport"]["held"] == 1
        and paths.matches(case, page, host)
    )


def main(args):
    args.cases = ["visibleAfterFirst", "afterFirst"]
    args.engine = "chromium"
    args.view = "desktop"
    readout = bound(paths.readout, observations=observations, matches=matches)
    scope = dict(
        fixtures=partial(fixtures, observe=args.observe_original), readout=readout, __file__=__file__
    )
    code = bound(paths.run, **scope)(args)
    reviewed = SimpleNamespace(**scope, BATCH=paths.BATCH, paired=paths.paired, CASES_018=args.cases)
    rows = list(bound(results.export, paths=reviewed)(args.matrix.resolve(strict=True), [args.output]))
    with (args.output / "diagnosis.jsonl").open("x") as out:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=out)
    return code


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("group", choices=tuple("ABCD"))
    cli.add_argument("--observe-original", action="store_true")
    with replay.interruptible():
        raise SystemExit(main(cli.parse_args()))
