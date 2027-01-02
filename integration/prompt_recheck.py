"""INT-007 and INT-050. Separate startup reads, opening the dialog and two explicit commits."""

from candidate_controls import bound
from explain import CLAUSES
import paired
import replay
from receipt_guard_probe import once
from batch import require
from scripts.build.common import digest

# Bind a response to a request observed after the waiter was armed. A late initial
# GET cannot satisfy an open, conflict or online refresh on the same endpoint.
RESPONSES = """const response = (method) => {
        const requests = new Set()
        const capture = r => {
          if (r.url() === endpoint && r.method() === method) requests.add(r)
        }
        page.on('request', capture)
        return page.waitForResponse(r => requests.has(r.request()))
          .finally(() => page.off('request', capture))
      }"""
PHASE = """const startup = traffic.splice(0)
      check('INT.prompts.startup.' + index + '.' + startup.length,
        startup.length > 0 && startup.every(m => m === 'GET'), '打开前只允许读取')
      """
END = """check('INT.prompts.complete.' + index,
        same(traffic, index === 1 ? ['GET', 'PUT', 'PUT'] : ['GET', 'PUT', 'GET', 'GET', 'PUT']),
        '编辑、保存、关闭后无额外写入或重发')"""


def install(src, scenarios, group):
    require(set(scenarios) == {"clients", "prompts-current"}, "Isolate changed prompt expectations")
    name, expected, *_ = CLAUSES["prompts-current"]
    path = src / "scripts/frontend_acceptance" / (name + ".mjs")
    require(digest(path) == expected, "Review changed prompt fixture")
    text = once(
        path.read_text(),
        """const response = (method) =>
        page.waitForResponse((r) => r.url() === endpoint && r.request().method() === method)""",
        RESPONSES,
    )
    anchor = "const [fresh] = await Promise.all("
    text = once(text, anchor, PHASE + anchor)
    text = once(
        text,
        "index === 1 ? ['GET', 'GET', 'PUT', 'PUT'] : ['GET', 'GET', 'PUT', 'GET', 'GET', 'PUT']",
        "index === 1 ? ['GET', 'PUT', 'PUT'] : ['GET', 'PUT', 'GET', 'GET', 'PUT']",
    )
    anchor = "assert.equal(writes.filter((url) => url.endsWith('/messages')).length, 0)"
    path.write_text(once(text, anchor, anchor + "\n      " + END))


def assess(row, report):
    if row["case"] == "clients":
        return True
    checks = row["checks"]
    return (
        checks.count("FE3.account.scope") == 2
        and all(
            checks.count(tag) == 1
            for tag in (
                "W15-158.direct",
                "W15-131.recheck",
                "W15-165.followup1",
                "W15-165.followup2",
                "INT.prompts.complete.1",
                "INT.prompts.complete.2",
            )
        )
        and all(
            sum(tag.startswith(f"INT.prompts.startup.{device}.") for tag in checks) == 1 for device in (1, 2)
        )
    )


def run(args):
    return replay.run(args, prepare_extra=install, assess=assess)


if __name__ == "__main__":
    raise SystemExit(bound(paired.cli, run=run)())
