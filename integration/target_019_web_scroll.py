"""019 A/C foreground catalog paging with an actual nonzero scroll offset."""

import re

from batch import require
from candidate_controls import bound
from receipt_guard_probe import once
from scripts.build.common import digest
import target_019_web_goal as goal
from target_019_web_pair import verify as original

BROWSER = "abc2cb29d9b0a584483d43118a3bea11712f6348393dc7d8ebdb80f34cfc053b"
PEER = "b4731085a1c7198e6ab5659851ddf5f020c1bf2ce64422465bd579289fd2d898"
SCROLL = """
  const bounds = await list.boundingBox()
  const x = Math.round(bounds.x + bounds.width / 2)
  const y = Math.round(bounds.y + bounds.height * .85)
  const position = () => list.evaluate(e => [e.scrollTop, e.scrollHeight - e.clientHeight])
  const [start, depth] = await position()
  check('INT019.scroll.ready', start === 0 && depth > 120 && await page.evaluate(() => !document.hidden),
    '前台长目录初始位置为零，可实际滚动')
  if (narrow) {
    const cdp = await page.context().newCDPSession(page)
    try {
      const touch = (type,offset) => cdp.send('Input.dispatchTouchEvent', {
        type, touchPoints: type === 'touchEnd' ? [] : [{x,y:y - offset}]
      })
      for (let swipe = 0; swipe < 6; swipe++) {
        if ((await position())[0] >= depth - 1) break
        await touch('touchStart',0)
        for (let step=1; step<=16; step++) {
          await page.evaluate(() => new Promise(requestAnimationFrame))
          await touch('touchMove',Math.round(step * bounds.height * .65 / 16))
        }
        await touch('touchEnd',0)
      }
    } finally {
      await cdp.detach()
    }
  } else {
    await page.mouse.move(x,y)
    await page.mouse.wheel(0,depth)
  }
  await list.locator('.reader-row:disabled').waitFor()
  await page.waitForFunction(node => node.scrollTop >= node.scrollHeight - node.clientHeight - 1,
    await list.elementHandle())
  const [before] = await position()
"""
OFFSET = """
  const [after] = await position()
  check('INT019.scroll.' + Math.round(before) + '.' + Math.round(after) + '.' + Math.floor(elapsed),
    before > 120 && before === after && await page.evaluate(() => !document.hidden),
    '同一目录前台到期，没有重置或移动滚动位置')
"""


def prepare(src, scenarios, group):
    require(group in ("A", "C") and scenarios == ["clients", "history"], "Unexpected scroll profile")
    root = src / "scripts/frontend_acceptance"
    js = root / "fe13_paging_pair.mjs"
    py = root / "catalog_paging_pair.py"
    require(digest(js) == BROWSER and digest(py) == PEER, "Unreviewed paging checks")
    text = once(py.read_text(), "range(5)", "range(17)")
    py.write_text(once(text, "*self.tail[:2]]", "*self.tail[:2], *self.tail[5:]]"))
    text = once(js.read_text(), "first.threads.length === 4", "first.threads.length === 16")
    text = once(text, "首页四行", "首页十六行")
    text = once(
        text,
        "    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })",
        "",
    )
    text = once(
        text, "  await activate(more)\n  await list.locator('.reader-row:disabled').waitFor()", SCROLL
    )
    anchor = "  const advance = async () => {"
    js.write_text(once(text, anchor, OFFSET + anchor))


def verify(profile, row, report):
    if not original("read", row, report):
        return False
    if row["case"] == "clients":
        return True
    observations = [t for t in row["checks"] if t.startswith("INT019.scroll.")]
    if len(observations) != 2 or observations[0] != "INT019.scroll.ready":
        return False
    match = re.fullmatch(r"INT019\.scroll\.(\d+)\.(\d+)\.(\d+)", observations[1])
    return bool(match and match[1] == match[2] and int(match[1]) > 120 and 11600 <= int(match[3]) < 16500)


if __name__ == "__main__":
    main = bound(goal.main, PROFILES={"scroll": ["history"]}, prepare=prepare, verify=verify)
    raise SystemExit(main())
