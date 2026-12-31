"""021 B only. Trace the original SSH detail pair without retaining browser errors or traffic."""

import argparse
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from decision_services import PINS, fixed
from evidence import context
import restart_018 as restart
from scripts.build.common import digest
from timing_review import change

SOURCE = {
    "connection_pair.mjs": "39c18492bf06eb1ecdd7bfc8dd91b1dcfef6968a183eb9116021b89860d8825b",
    "connection_pair.py": "edbd9b490238ea6c27b590dc4989368209ae137651b5b3423754f524227f110c",
    "registry_fixture.mjs": "db203bce17b183c9b30e6afb6c74bf25c60a2c088d1e9ff4268aa3a1d211b00b",
    "runtime_pair.py": "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e",
}
EVENT = (
    r"^DIAG (?:step [0-3] (?:arm|click|active|status|credentials|visible)|"
    r"(?:H079|H056) [1-9]\d? (?:begin|headers|done|abort|failed|selected)|"
    r"(?:caught|rejection|uncaught) (?:timeout|closed|body|assertion|other) \d{1,3})$"
)
# Observe Node's terminal error before its default exit. Do not install an
# unhandledRejection handler, print the error message or change exit behavior.
MONITOR = r"""
import { writeSync } from 'node:fs'
export const note = (...parts) => writeSync(2, 'DIAG '+parts.join(' ')+'\n')
function failure(error, source) {
  const kind = error?.name === 'TimeoutError' ? 'timeout' :
    error?.name === 'AssertionError' ? 'assertion' :
    /closed/.test(error?.message) ? 'closed' :
    /getResponseBody|response\.json|response\.body/.test(error?.message) ? 'body' : 'other'
  const line = Number(error?.stack?.match(/connection_pair\.mjs:(\d+):/)?.[1] || 0)
  note(source,kind,line)
}
process.on('uncaughtExceptionMonitor',(error, source) =>
  failure(error, source==='unhandledRejection' ? 'rejection' : 'uncaught'))
"""
WATCH = r"""
import { note } from './registry_fixture.mjs'
let opened = 0
const seen = new Map()
function observe(request, event) {
  const marker = seen.get(request)
  if (marker) note(...marker,event)
}
function monitor(page) {
  page.on('request', req => {
    if (req.method() !== 'GET' || !root) return
    const kind = req.url() === root+'/status' ? 'H079' : req.url() === root+'/credentials' ? 'H056' : null
    if (!kind) return
    seen.set(req,[kind,seen.size+1])
    observe(req,'begin')
  })
  page.on('response', res => observe(res.request(),'headers'))
  page.on('requestfinished', req => observe(req,'done'))
  page.on('requestfailed', req => observe(req,req.failure()?.errorText==='net::ERR_ABORTED'?'abort':'failed'))
  page.on('console', event => { if (event.text()==='INT021 Detail Click') note('step',opened,'click') })
  return page.addInitScript(() => document.addEventListener('click', event => {
    if (event.isTrusted && event.target.closest?.('.environment-card button')?.textContent.trim()==='详情')
      console.debug('INT021 Detail Click')
  },true))
}
"""
INVOKE = """output, diagnostic = await asyncio.wait_for(process.communicate(payload), 120)
        import re
        for line in diagnostic.splitlines():
            if re.fullmatch(%r, line):
                print(line.decode("ascii"), flush=True)""" % EVENT.encode()


def instrument(name, text):
    if name == "runtime_pair.py":
        return change(text, "output, _ = await asyncio.wait_for(process.communicate(payload), 120)", INVOKE)
    if name == "registry_fixture.mjs":
        return MONITOR + change(
            text, "    report.failed = stage", "    failure(error,'caught')\n    report.failed = stage"
        )
    require(name == "connection_pair.mjs", "Unexpected script")
    code = WATCH + change(
        text, "  await page.goto(origin)", "  await monitor(page)\n  await page.goto(origin)"
    )
    for old, new in (
        ("  async function details() {", "  async function details() {\n    note('step',++opened,'arm')"),
        (
            "    const result = await (await status).json()",
            """    note('step',opened,'active')
    const read = await status
    observe(read.request(),'selected')
    const result = await read.json()
    note('step',opened,'status')""",
        ),
        (
            "    const saved = await (await credentials).json()",
            """    const keys = await credentials
    observe(keys.request(),'selected')
    const saved = await keys.json()
    note('step',opened,'credentials')""",
        ),
        ("    return { result, saved }", "    note('step',opened,'visible')\n    return { result, saved }"),
    ):
        code = change(code, old, new)
    return code


ARM = """    const status = wait(page, root + '/status')
    const credentials = completedRead(page, root + '/credentials')
    await activate(button(card, '详情'))
    note('step',opened,'active')
    const read = await status
    observe(read.request(),'selected')
    const result = await read.json()
    note('step',opened,'status')
    const keys = await credentials
    observe(keys.request(),'selected')
    const saved = await keys.json()
    note('step',opened,'credentials')"""
BOUND = """    let firstStatus
    const eligible = new Set()
    const capture = req => {
      if (activated !== opened || req.method() !== 'GET') return
      if (req.url() === root + '/status') firstStatus ??= req
      if (req.url() === root + '/credentials') eligible.add(req)
    }
    page.on('request',capture)
    let result, saved
    try {
      const status = page.waitForResponse(r => r.request() === firstStatus)
      const credentials = completedRead(page, root + '/credentials',eligible)
      const consume = async (pending, step) => {
        const response = await pending
        observe(response.request(),'selected')
        const value = await response.json()
        note('step',opened,step)
        return value
      }
      ;[result,saved] = await Promise.all([
        consume(status,'status'),consume(credentials,'credentials'),
        activate(button(card, '详情')).then(()=>note('step',opened,'active'))
      ])
    } finally {
      page.off('request',capture)
    }"""
CUT = """  let cut = false
  await page.route('**/status',route => {
    const req = route.request()
    if (!cut && activated === 2 && req.url() === root+'/status' && req.method() === 'GET') {
      cut = true
      return route.abort('aborted')
    }
    return route.fallback()
  })"""


def bind_read(code, abort):
    for old, new in (
        ("let opened = 0", "let opened = 0, activated = 0"),
        ("note('step',opened,'click')", "{ activated=opened; note('step',opened,'click') }"),
        (ARM, BOUND),
        ("async function completedRead(page, url)", "async function completedRead(page, url, eligible)"),
        (
            "(r) => r.method() === 'GET' && r.url() === url",
            "(r) => eligible.has(r) && r.method() === 'GET' && r.url() === url",
        ),
    ):
        code = change(code, old, new)
    if abort:
        code = change(code, "  await monitor(page)", "  await monitor(page)\n" + CUT)
    return code


def stage(*args, mode):
    src = restart.stage(*args)
    folder = src / "scripts/frontend_acceptance"
    for name, expected in SOURCE.items():
        file = folder / name
        require(digest(file) == expected, "Check changed FE fixture")
        if name != "connection_pair.py":
            code = instrument(name, file.read_text())
            if mode != "observe" and name == "connection_pair.mjs":
                code = bind_read(code, mode == "abort")
            file.write_text(code)
    return src


def events(out):
    return [line for line in out.read_text().splitlines() if re.fullmatch(EVENT, line)]


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--mode", choices=("observe", "bound", "abort"), default="observe")
    cli.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=["desktop", "touch"])
    args = cli.parse_args()
    pins = fixed("021")
    args.matrix = args.matrix.resolve(strict=True)
    require(context(args.matrix, pins)[0]["batch"] == PINS["021"][1], "Wrong batch")
    args.groups = ["B"]
    args.cases = ["details"]
    args.browsers = Path.home() / ".cache/ms-playwright"
    args.observe_forms = False
    return bound(restart.run, reviewed=lambda _: (pins, None), stage=lambda *a: stage(*a, mode=args.mode))(
        args
    )


if __name__ == "__main__":
    raise SystemExit(main())
