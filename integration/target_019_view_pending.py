"""INT-029 diagnosis. Separate initial status-bar folding from pending file reads."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, git, require
from candidate_controls import bound
from goal_flows import replace_once
import target_019_view_controls as controls
from target_019_layout import selected

ORIGINAL = "commercial-ui/composer.test"
READY = "commercial-ui/composer.ready"
SUITES = {key: controls.SUITES[ORIGINAL] for key in ("commercial-ui/composer.observe", READY)}
CAPTURE = """async function snapshot(page, step) {
  const sizes = await page.evaluate(() => {
    const el = (key) => document.querySelector('.chat ' + key)
    return [el('.transcript').clientHeight, el('.composer').offsetHeight, el('textarea').offsetHeight,
      el('.session-status-bar').offsetHeight, !!el('button[aria-label="展开会话状态"]')]
  })
  console.log('PANE ' + JSON.stringify([step, ...sizes]))
}
"""


def instrument(raw, ready):
    require(sha256(raw).hexdigest() == controls.SCRIPTS[ORIGINAL], "Changed composer fixture")
    text = CAPTURE + raw.decode()
    before = "    const height = await paneHeight()"
    barrier = (
        """    await page.evaluate(() => document.fonts.ready)
    await page.getByRole('button', { name: '展开会话状态', exact: true }).waitFor()
    await snapshot(page, 'folded')
"""
        if ready
        else ""
    )
    text = replace_once(text, before, "    await snapshot(page, 'initial')\n" + barrier + before)
    prefix = "  await chooser.setFiles({ name: 'fixture.txt'"
    text = replace_once(text, prefix, "  await snapshot(page, 'chooser')\n" + prefix)
    assertion = (
        "    assert.equal(await paneHeight(), height, 'pending attachment must keep the transcript stable')"
    )
    return replace_once(text, assertion, "    await snapshot(page, 'pending')\n" + assertion).encode()


def scripts():
    raw = git(ROOT, "show", selected("019")["main"] + ":frontend/tests/" + ORIGINAL + ".mjs")
    return {name: sha256(instrument(raw, name == READY)).hexdigest() for name in SUITES}


def setup(*args):
    src, dist = controls.setup_web(*args)
    path = src / "frontend/tests"
    raw = (path / (ORIGINAL + ".mjs")).read_bytes()
    for name in SUITES:
        with (path / (name + ".mjs")).open("xb") as stream:
            stream.write(instrument(raw, name == READY))
    return src, dist


def record(name, text, code):
    counts = bound(controls.outcome, SUITES=SUITES)
    data = bound(controls.record, counts=counts)(name, text, code)
    samples = [json.loads(line) for line in re.findall(r"^# PANE (.+)$", text, re.M)]
    labels = (
        ["initial", "folded", "chooser", "pending"] if name == READY else ["initial", "chooser", "pending"]
    )
    require([row[0] for row in samples] == labels, "Incomplete geometry")
    for _, pane, composer, editor, strip, folded in samples:
        require(
            all(type(n) is int and n > 0 for n in (pane, composer, editor, strip)) and type(folded) is bool,
            "Invalid measurement",
        )
    data["samples"] = samples
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("matrix18", "matrix19", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    run = bound(
        controls.run, setup_web=setup, record=record, SUITES=SUITES, SCRIPTS=scripts(), __file__=__file__
    )
    raise SystemExit(
        run(args.matrix18.resolve(strict=True), args.matrix19.resolve(strict=True), args.output.absolute())
    )
