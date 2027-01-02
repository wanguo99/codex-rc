"""INT-022. Keep the preference error observable when reconnect fails at the same deadline."""

import sys

from batch import require
import catalog_recheck_draft as taps
from goal_flows import replace_once
import replay

START = "    const pending = settings()"
RESULT = "    const verified = await (await pending).json()"
FAULT = """    if (label === 'changed') {
      await page.route(next.url, route => route.abort('failed'), { times: 1 })
    }
"""
PROTECTED = """    const pending = settings().then(
      response => ({ response }),
      error => ({ error }),
    )"""
READ = """    const result = await pending
    if ('error' in result) throw result.error
    const verified = await result.response.json()"""


def instrument(source, fault, legacy):
    require(fault or not legacy, "The unmodified control has its own runner")
    arm = "    step = 'reconnect'\n" + (FAULT if fault else "") + (START if legacy else PROTECTED)
    source = replace_once(source, START, arm)
    return source if legacy else replace_once(source, RESULT, READ)


def run(args):
    args.cases, args.views, args.engines = ["draft"], ["touch"], ["chromium"]

    def install(src, scenarios, group):
        taps.install(src, scenarios, group)
        path = src / "scripts/frontend_acceptance/draft_pair.mjs"
        path.write_text(instrument(path.read_text(), args.fault, args.legacy))

    def assess(row, report):
        # A negative control cannot be declared a successful product run.
        return row["case"] == "clients" or (not args.fault and taps.assess(row, report))

    return replay.run(args, prepare_extra=install, assess=assess)


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", nargs="+", choices=("B", "D"), default=["B"])
    parser.add_argument(
        "--fault", action="store_true", help="Abort the second reconnect. Expect nonzero exit"
    )
    parser.add_argument("--legacy", action="store_true", help="Reproduce the unhandled timeout with --fault")
    sys.exit(run(parser.parse_args()))
