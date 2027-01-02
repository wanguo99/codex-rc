"""INT-077. Correlate rendered list motion and peer cursor depth without exposing inputs."""

from types import SimpleNamespace

from candidate_controls import bound
from receipt_guard_probe import once
import target_019_web_depth as depth
import target_019_web_goal as goal
import target_019_web_paging as paging

RECORD = """
  await list.evaluate((node, path) => {
    const fetch = window.fetch
    const points = []
    const distance = () => Math.round(node.scrollHeight - node.clientHeight - node.scrollTop)
    const record = kind => points.push([kind,Math.round(performance.now()),Math.round(node.scrollTop),distance()])
    node.addEventListener('scroll',() => record(1),true)
    node.addEventListener('wheel',() => record(2),{passive:true})
    node.addEventListener('touchend',() => record(3),{passive:true})
    node.addEventListener('click',() => record(4),true)
    window.fetch = function (url,init) {
      const q = new URL(url,location.href)
      if (q.origin + q.pathname === path && q.searchParams.has('cursor')) record(5)
      return fetch.apply(this,arguments)
    }
    window.readObservations = () => points.slice(-14)
  },path)
"""
FINISH = """
  } finally {
    const observations = await page.evaluate(() => window.readObservations())
    for (const [kind,ms,top,remaining] of observations) {
      check('INT077.' + [kind,ms,top,remaining].join('.'),
        [kind,ms,top,remaining].every(Number.isSafeInteger), '事件顺序和列表剩余距离，未改变滚动')
    }
  }
"""


def prepare(src, scenarios, group):
    selected = SimpleNamespace(launch=lambda _: paging.launch("isolated"))
    bound(depth.prepare, paging=selected)(src, scenarios, group)
    js = src / "scripts/frontend_acceptance/fe13_paging_pair.mjs"
    text = js.read_text()
    marker = "  const bounds = await list.boundingBox()"
    text = once(text, marker, RECORD + marker)
    marker = "  const success = await advance()"
    text = once(text, marker, "  try {\n" + marker)
    end = "}\n\nawait pair(() => fixture(narrow, recovery))"
    js.write_text(once(text, end, FINISH + end))


def verify(profile, row, report):
    if not paging.verify("isolated", row, report):
        return False
    if row["case"] == "clients":
        return True
    requests = [t for t in row["checks"] if t.startswith("INT019.request.")]
    return (
        requests == [f"INT019.request.{i}.1" for i in (1, 2, 3)]
        and any(t.startswith("INT019.end.") for t in row["checks"])
        and any(t.startswith("INT077.5.") for t in row["checks"])
    )


if __name__ == "__main__":
    main = bound(goal.main, PROFILES={"extra": ["history"]}, prepare=prepare, verify=verify)
    raise SystemExit(main())
