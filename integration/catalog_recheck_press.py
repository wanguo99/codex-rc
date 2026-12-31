"""INT-022. Compare the reconnect control's hit area and identity across a real touch."""

import sys

from goal_flows import replace_once
from catalog_recheck_reconnect import instrument, taps
import replay

WATCH = """
    const presses = []
    let observing = false, start, previous, last, serial
    const target = element => {
      const button = element?.closest('button')
      if (!button) return 0
      const text = button.textContent.trim()
      if (text === '连接') return 1
      if (text === '详情') return 2
      if (text === '断开连接') return 3
      return 4
    }
    function sample(kind, event) {
      if (!observing || presses.length >= 48) return
      const button = [...document.querySelectorAll('.environment-card button')].find(b => target(b) === 1)
      if (button !== previous) { previous = button; serial++ }
      const box = button?.getBoundingClientRect()
      const x = Math.round((box?.x || 0) + (box?.width || 0)/2)
      const y = Math.round((box?.y || 0) + (box?.height || 0)/2)
      const point = event?.changedTouches?.[0] || event
      const px = Math.round(point?.clientX ?? x), py = Math.round(point?.clientY ?? y)
      const state = [serial, Number(!!button), Number(!!button?.disabled), x, y, px, py,
        target(event?.target), target(document.elementFromPoint(px, py)), Number(!!event?.isTrusted)]
      if (kind === 'dom' && String(state) === last) return
      if (kind === 'dom') last = String(state)
      presses.push([kind, Math.round(performance.now()-start), ...state])
    }
    for (const name of ['pointerdown','pointerup','pointercancel','touchstart','touchend','click']) {
      document.addEventListener(name, event => {
        if (name === 'click' && target(event.target) === 3) {
          presses.length = serial = 0
          start = performance.now()
          observing = true
          previous = last = null
        }
        sample(name,event)
        if (name==='click' && target(event.target)!==3) observing = false
      },true)
    }
    new MutationObserver(() => sample('dom')).observe(document, {
      attributes:true, childList:true, characterData:true, subtree:true
    })
    window.readPresses = () => { sample('end'); observing = false; return presses }
"""
REPORT = """
      const presses = await page.evaluate(() => window.readPresses())
      for (const [kind, ...counts] of presses) {
        check('INT.press.' + label + '.' + kind + '.' + counts.join(':'),
          presses.length < 48 && counts.every(Number.isSafeInteger), '重连触点与控件几何观察')
      }
"""


def install(src, scenarios, group):
    taps.install(src, scenarios, group)
    path = src / "scripts/frontend_acceptance/draft_pair.mjs"
    source = instrument(path.read_text(), False, False)
    marker = "    const active = []"
    source = replace_once(source, marker, marker + WATCH)
    marker = "      page.off('request', watch)"
    path.write_text(replace_once(source, marker, marker + REPORT))


def run(args):
    args.cases, args.views, args.engines = ["draft"], ["touch"], ["chromium"]
    return replay.run(args, prepare_extra=install, assess=taps.assess)


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", nargs="+", choices=("B", "D"), default=["B"])
    sys.exit(run(parser.parse_args()))
