"""019 INT-003. Count page depths across replacement reads without storing a cursor."""

from candidate_controls import bound
from receipt_guard_probe import once
import target_019_web_goal as goal
import target_019_web_paging as paging

NATIVE = """
                        ordinal = self.attempts.index(token) + 1
                        print("INT019_NATIVE", len(self.attempts), ordinal, self.depths.get(token, 0),
                              file=__import__("sys").stderr, flush=True)
"""
HISTORY = """
  const requests = []
  page.on('request', request => {
    const q = new URL(request.url())
    if (q.origin + q.pathname === path) {
      const value = q.searchParams.get('cursor')
      const index = requests.indexOf(value)
      requests.push(value)
      check('INT019.request.' + requests.length + '.' + (value === null ? 0 : index < 0 ? requests.length : index + 1),
        request.method() === 'GET', '0 仅首页，正整数表示本轮首次出现该游标的请求序号')
    }
  })
"""
SETTLED = """
  // Let queued rendering and trusted scroll events complete before the fixture closes.
  await page.evaluate(() => new Promise(done =>
    requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(done)))))
  const [top] = await position()
  check('INT019.end.' + Math.round(top) + '.' + requests.length,
    Math.round(top) > 0, '追加首行后的滚动量与读取序号，原生端仍要求三次')
"""


def prepare(src, scenarios, group):
    paging.launch("visible")(src, scenarios, group)
    root = src / "scripts/frontend_acceptance"
    py = root / "catalog_paging_pair.py"
    marker = "                        self.attempts.append(token)"
    py.write_text(once(py.read_text(), marker, marker + NATIVE))
    script = root / "fe13_paging_pair.mjs"
    marker = "  const bounds = await list.boundingBox()"
    text = once(script.read_text(), marker, HISTORY + marker)
    end = "}\n\nawait pair(() => fixture(narrow, recovery))"
    script.write_text(once(text, end, SETTLED + end))


def verify(profile, row, report):
    if not paging.verify("visible", row, report):
        return False
    if row["case"] == "clients":
        return True
    requests = [tag for tag in row["checks"] if tag.startswith("INT019.request.")]
    return requests == [f"INT019.request.{i}.1" for i in (1, 2, 3)] and any(
        t.startswith("INT019.end.") for t in row["checks"]
    )


if __name__ == "__main__":
    main = bound(goal.main, PROFILES={"depth": ["history"]}, prepare=prepare, verify=verify)
    raise SystemExit(main())
