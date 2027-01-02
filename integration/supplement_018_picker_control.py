"""INT-011 diagnostic contrasts on 018 A. Keep each original 30-second chooser wait and touch."""

import argparse
from pathlib import Path
import sys

from batch import require
from candidate_controls import bound
from goal_flows import replace_once
from scripts.build.common import digest
import supplement_018_picker_trace as trace

MODES = ("dynamic", "fixed", "reverse")
CASES = {mode: [trace.web.TEST] for mode in MODES}
BASE = "9674a8fbdc71ef0c719e31194868b5d59bf8847eaa63342273a62ec24e634cbd"


def observe(original, mode):
    code = trace.observe(original)
    # Observe both capture and bubble. The original Playwright promise remains
    # the only way the input can be supplied, including with the extra listener.
    code = replace_once(code, "['input','change','focus'", "['cancel','input','change','focus'")
    code = replace_once(
        code,
        "        window.__pickerEvents = events",
        """
        window.__pickerEvents = events
        window.addEventListener('click', event => {
          if (event.target.matches('input[type=file]'))
            events.push([Math.round(performance.now()),event.defaultPrevented?'prevented':'bubble',
                         'file',0,0,+event.isTrusted,0,+!!navigator.userActivation?.isActive])
        }, {passive:true})""",
    )
    if mode == "fixed":
        code = replace_once(
            code,
            "      const stages = [], issues = []",
            """
      const stages = [], issues = [], seen = []
      page.on('filechooser', event => seen.push(event))""",
        )
        code = replace_once(
            code,
            "() => mark('picked')",
            "event => mark(seen.length === stages.length && seen.at(-1) === event ? 'picked' : 'mismatch')",
        )
        code = replace_once(
            code,
            "        const events = await page.evaluate(() => window.__pickerEvents)",
            """        if (seen.length !== stages.filter(s => s.some(p => p[0] === 'picked')).length)
          issues.push('stray')
        const events = await page.evaluate(() => window.__pickerEvents)""",
        )
    if mode == "reverse":
        old = "        [375, 667, 1],\n        [320, 320, 2],"
        code = replace_once(code, old, "\n".join(reversed(old.splitlines())))
    return code


def build(src):
    require(digest(Path(trace.__file__)) == BASE, "Different passive observer")
    source = (src / "tests/workspace/interaction-delivery.mjs").read_text()
    scripts = {}
    for mode in MODES:
        path = "tests/workspace/int-" + mode + ".mjs"
        with (src / path).open("x") as stream:
            stream.write(observe(source, mode))
        scripts[path] = digest(src / path)
    return scripts


def command(mode):
    return [*trace.command("solo")[:-1], "frontend/tests/workspace/int-" + mode + ".mjs"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--jobs", nargs="+", choices=MODES, default=list(MODES))
    cli.add_argument("--repeat", type=int, default=1)
    args = cli.parse_args()
    execute = bound(
        trace.execute, build=build, command=command, tap=bound(trace.tap, SUITES=CASES), __file__=__file__
    )
    sys.exit(
        bound(trace.run, execute=execute)(
            args.matrix.resolve(strict=True), args.output.absolute(), args.jobs, args.repeat
        )
    )
