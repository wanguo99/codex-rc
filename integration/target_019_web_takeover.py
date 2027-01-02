"""INT-003 A. Require one real foreground cursor replacement with the original deadline."""

from batch import require
from candidate_controls import bound
from receipt_guard_probe import once
from scripts.build.common import digest
import target_019_web_depth as depth
import target_019_web_goal as goal
import target_019_web_scroll as scroll

DRIVER = "acfe31583d93b4d7d31ad544076cce0db55b10ff06be9057f740837822d2e847"
RESTART = """
  const [elapsed,previous] = await page.evaluate(() => [window.pageDeadline,window.replacedAt])
  const prior = pages.slice(pages.indexOf(next()[0])+1,pages.indexOf(next()[1])).filter(r => !continuation(r))
  const refreshed = prior.length === 1 ? await prior[0].json() : null
  check('INT019.takeover.'+ Math.floor(previous ?? 0) + '.' + Math.floor(elapsed ?? 0),
    previous > 0 && previous < elapsed && refreshed && prior[0].ok() &&
    refreshed.targetId === first.targetId && refreshed.epoch === first.epoch &&
    refreshed.threads.length === 4 && refreshed.nextCursor && refreshed.nextCursor !== first.nextCursor,
    '原请求取消后，另一首页取代原游标。第二次续页沿用原范围和首次点击时刻')
"""


def prepare(src, scenarios, group):
    require(group == "A" and scenarios == ["clients", "history"], "Only foreground A")
    root = src / "scripts/frontend_acceptance"
    js = root / "fe13_paging_pair.mjs"
    py = root / "catalog_paging_pair.py"
    driver = root / "fe13_paging_pair.py"
    require(
        digest(js) == scroll.BROWSER and digest(py) == scroll.PEER and digest(driver) == DRIVER,
        "Review paging fixtures",
    )
    # The first cursor is abandoned. Only an explicit reuse of the replacement may get the 503.
    marker = "                        self.attempts.append(token)"
    text = once(py.read_text(), marker, marker + depth.NATIVE)
    text = once(
        text, "if len(self.attempts) == 2:", "if len(self.attempts) == 3 and self.attempts[1] == token:"
    )
    py.write_text(
        once(
            text,
            "self.attempts[:3] == self.rejected * 3",
            "self.attempts[0] != self.attempts[1] and self.attempts[1:] == self.rejected * 3",
        )
    )
    driver.write_text(
        once(
            driver.read_text(),
            "assert len(self.attempts) == 3",
            "assert len(self.attempts) == 4 and all(self.depths[k] == 2 for k in self.attempts)",
        )
    )
    text = js.read_text()
    for old, new in [
        (
            "    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })",
            "    let firstStart",
        ),
        ("++count !== 1", "++count > 2"),
        (
            "      const start = performance.now()",
            "      firstStart ??= performance.now()\n      const start = firstStart",
        ),
        (
            "      window.pageDeadline = await elapsed",
            """      const duration = await elapsed
      if (init.signal.reason?.name === 'AbortError') window.replacedAt = duration
      if (init.signal.reason?.name === 'TimeoutError') window.pageDeadline = duration""",
        ),
        ("  const elapsed = await page.evaluate(() => window.pageDeadline)", RESTART),
        (
            "q.get('cursor') === first.nextCursor",
            "q.get('cursor') === (r === next()[0] ? first.nextCursor : refreshed.nextCursor)",
        ),
        ("data.nextCursor !== first.nextCursor", "data.nextCursor !== query(response).get('cursor')"),
        (
            "next().length === 1 &&",
            "next().length === 2 && valid(next()[1]) && (await matches(next()[1])) &&",
        ),
        ("next().length === 2 &&\n      valid(rejected)", "next().length === 3 &&\n      valid(rejected)"),
        ("next().length === 3 &&\n      next().every", "next().length === 4 &&\n      next().slice(1).every"),
    ]:
        text = once(text, old, new)
    js.write_text(text)


def verify(profile, row, report):
    if not scroll.original("read", row, report):
        return False
    return row["case"] == "clients" or sum(t.startswith("INT019.takeover.") for t in row["checks"]) == 1


if __name__ == "__main__":
    main = bound(goal.main, PROFILES={"takeover": ["history"]}, prepare=prepare, verify=verify)
    raise SystemExit(main())
