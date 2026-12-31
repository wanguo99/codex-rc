"""INT-077. Attribute continuation GETs to browser events on the actual A list."""

from batch import require
from candidate_controls import bound
from receipt_guard_probe import once
import target_019_web_077 as original
import target_019_web_goal as goal

# No API payloads, coordinates outside the list, selector names, or page text are recorded.
# window.event is inspected only synchronously in Chromium.
FIRST = "09e504ae0a7a5cef7eaac8628cb4bcee7ebff000b2f4d09bc2a5aaf6cf1ecd9c"
SECOND = "7c4d54ea6bdcd0306b611c1753ee868e5026ba810c5fb8aee8135f67ba49adcf"
SKIP = "1ef0d6ecab3546881d13e7c071f3cd87c2a7c9140629c5422a39dfafdb95d29c"
OBSERVER = """
    const kinds = ['scroll','wheel','touchstart','touchend','pointerdown','pointerup',
      'focusin','focusout','click','scrollend','keydown']
    const now = () => Math.round(performance.now())
    const button = node.querySelector('.reader-row')
    const samples = []
    const sample = (kind) => {
      const rect = node.getBoundingClientRect()
      const row = button.getBoundingClientRect()
      const e = window.event
      samples.push([kind, now(), Math.round(node.scrollTop), distance(),
        Math.round(row.bottom - rect.bottom), Number(document.activeElement === button),
        Number(button.disabled), Number(!!node.querySelector('[role="alert"]')),
        kinds.indexOf(e?.type)+1, Number(e?.isTrusted === true),
        Number(e?.target === node),Number(e?.target instanceof Node ? button.contains(e.target) : e?.target ? 2 : 0)])
    }
    kinds.forEach((event, i) =>
      node.addEventListener(event, () => sample(i+1), {capture:true, passive:true}))
    new MutationObserver(() => sample(12)).observe(node, {childList:true,subtree:true,
      attributes:true, attributeFilter:['disabled']})
    window.collectScroll = () => samples.slice(-70)
"""
SAVE = """
    const samples = await page.evaluate(() => window.collectScroll())
    const { writeFileSync } = await import('node:fs')
    writeFileSync(process.env.RC_TRACE_PATH + '.scroll', JSON.stringify({mode:'PROFILE',samples}),
      {flag:'wx', mode:0o600})
"""
TAP = """
  let clicks = 0
  const retry = async () => {
    if (++clicks === 1) return activate(more)
    const [x,y] = await more.evaluate(button => {
      const box = button.getBoundingClientRect()
      const frame = button.closest('.thread-list').getBoundingClientRect()
      const x = Math.round((box.left + box.right)/2)
      const y = Math.round((Math.max(box.top, frame.top)+Math.min(box.bottom, frame.bottom))/2)
      if (!button.contains(document.elementFromPoint(x,y))) throw Error('miss')
      return [x,y]
    })
    return page.touchscreen.tap(x,y)
  }
"""


def prepare(profile, src, scenarios, group):
    require(group == "A" and profile in ("auto", "point"), "Unexpected scroll profile")
    original.prepare(src, scenarios, group)
    js = src / "scripts/frontend_acceptance/fe13_paging_pair.mjs"
    text = js.read_text()
    marker = "    node.addEventListener('scroll',() => record(1),true)"
    text = once(text, marker, OBSERVER + marker)
    text = once(text, "record(5)", "{ sample(13);record(5) }")
    marker = "    const observations = await page.evaluate(() => window.readObservations())"
    text = once(text, marker, SAVE.replace("PROFILE", profile) + marker)
    if profile == "point":
        text = once(text, "  const advance = async () => {", TAP + "  const advance = async () => {")
        text = once(
            text,
            "page.waitForResponse(continuation), activate(more)",
            "page.waitForResponse(continuation), retry()",
        )
    js.write_text(text)


def configure(profile):
    def hook(src, scenarios, group):
        prepare(profile, src, scenarios, group)

    return hook


if __name__ == "__main__":
    import sys

    run = bound(
        goal.main,
        PROFILES={name: ["history"] for name in ("auto", "point")},
        prepare=configure(sys.argv[4] if len(sys.argv) > 4 else ""),
        verify=original.verify,
    )
    raise SystemExit(run())
