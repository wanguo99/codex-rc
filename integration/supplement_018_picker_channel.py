"""INT-011. Count Firefox file chooser notifications in a version-pinned diagnostic copy only."""

import argparse
from pathlib import Path

from batch import require
from candidate_controls import bound
from goal_flows import replace_once
from scripts.build.common import digest
import supplement_018_picker_control as control
import supplement_018_picker_trace as trace

CORE = "node_modules/playwright-core/lib/coreBundle.js"
EXPECTED = "4ef8330594818d8f464de939e32bca62b758099e0d0e94a56095406da963f7f1"
CASES = {"observed": trace.TRIO}
REPEATS = 5


def observe(code):
    # The Firefox driver already listens to both events. Never add a public
    # page filechooser listener here: it would force persistent interception.
    base = control.observe(code, "dynamic")
    start = "      const start = performance.now()"
    base = replace_once(
        base,
        start,
        start
        + """
      const signals = []
      const server = page._connection.toImpl(page)
      const driver = server.delegate._session
      assert.ok(driver.listenerCount('Page.fileChooserOpened') > 0)
      assert.ok(server.listenerCount('filechooser') > 0)
      const signal = name => () => signals.push(
        [stages.length, name, Math.round(performance.now()-start), +server.fileChooserIntercepted()])
      driver.on('Page.fileChooserOpened', signal('firefox'))
      server.on('filechooser', signal('relay'))""",
    )
    return replace_once(
        base,
        "        const events = await page.evaluate(() => window.__pickerEvents)",
        """        console.log('INT signals ' + JSON.stringify(signals))
        const events = await page.evaluate(() => window.__pickerEvents)""",
    )


def build(src):
    require(digest(Path(trace.__file__)) == control.BASE, "Changed observer")
    require(digest(src / CORE) == EXPECTED, "Unreviewed Firefox driver")
    return bound(trace.build, observe=observe)(src) | {CORE: EXPECTED}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    execute = bound(trace.execute, build=build, __file__=__file__)
    run = bound(trace.run, execute=execute)
    raise SystemExit(run(args.matrix.resolve(strict=True), args.output.absolute(), tuple(CASES), REPEATS))
