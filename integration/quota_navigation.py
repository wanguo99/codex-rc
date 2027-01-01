"""Reproduce Firefox 019 input races with isolated wire, fetch and Playwright clocks."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import socket

from batch import ROOT, require
from candidate_controls import bound
import navigation_019 as history
import order_023 as launcher
from scripts.build.common import digest
import replay

PINS = ROOT / "integration/batches/019.json"
BATCH = "ff23fea8d6d2488abcb3e72a2455af0f"
MODES = {"nav-raw": "nav-cancel", "nav-wait": "nav-cancel", "nav-hold": "nav-body", "nav-prefix": "nav-body"}
JOBS = {"A": list(MODES), "B": ["nav-raw"]}
WIRE = """
    import time
    trace = Path(os.environ["RC_TRACE_PATH"])
    def wire(kind):
        with Path(str(trace)+".wire").open("a") as out:
            print(kind,time.time_ns()//1000000,file=out)
    prefix = "-nav-prefix-" in trace.name
"""
PREFIX = """
                if prefix:
                    if message["type"]=="http.response.start":
                        assert message["status"]==200 and not observed["held"] and not reloading.is_set()
                        observed["held"] += 1
                        await send(message)
                        wire("headers")
                        return
                    payload.extend(message.get("body",b""))
                    if message.get("more_body"):
                        return
                    assert 1<len(payload)<65536
                    await send(dict(message,body=bytes(payload[:-1]),more_body=True))
                    wire("prefix")
                    await asyncio.wait_for(reloading.wait(),timeout=9)
                    await asyncio.sleep(0.06)
                    await send(dict(message,body=bytes(payload[-1:])))
                    wire("last")
                    return
"""
PAGE = """
import { appendFileSync } from 'node:fs'
const ledger = process.env.RC_TRACE_PATH + '.page'
const fence = ledger.includes('-nav-wait-')
const note = (name) => appendFileSync(ledger, name+' '+Date.now()+'\\n')
const completed = Promise.withResolvers()
let navigation
async function observeNavigation(page) {
  page.on('request', q => {
    if (events.confirmedSend && q.isNavigationRequest() && q.frame()===page.mainFrame()) {
      if (!navigation) { navigation=q; note('firstRequest') }
      else note('secondRequest')
    }
  })
  page.on('response', r => {
    if (r.request()===navigation) note(r.status()===204 ? 'response204':'otherDocument')
    if (r.url().endsWith('/limits')) note('observedLimits')
  })
  for (const kind of ['requestfinished','requestfailed']) page.on(kind,q=>{
    if (q===navigation) { note(kind); completed.resolve() }
  })
  page.on('console', msg=>{
    const value=msg.text()
    if (['fetchStart','fetchHeaders','fetchError','fetchAbort'].includes(value)) note(value)
  })
  await page.addInitScript(()=>{
    const fetch=window.fetch
    window.fetch=function(path, options){
      const task=fetch.apply(this,arguments)
      if (typeof path==='string' && path.endsWith('/limits')) {
        console.debug('fetchStart')
        options?.signal?.addEventListener('abort',()=>console.debug('fetchAbort'),{once:true})
        task.then(()=>console.debug('fetchHeaders'),()=>console.debug('fetchError'))
      }
      return task
    }
  })
}
async function waitForFirst(){
  if (!fence) return
  const budget=AbortSignal.timeout(10000)
  await Promise.race([completed.promise,new Promise((_,reject)=>budget.addEventListener('abort',()=>reject(budget.reason)))])
  note('settled')
}
async function reload(page) {
  note('secondCall')
  try { return await page.reload() }
  catch(e) {
    note(/NS_BINDING_ABORTED/.test(e.message)?'bindingAborted':
      /interrupted by another navigation/i.test(e.message)?'interrupted':
      /NS_ERROR_ABORT/.test(e.message)?'nsAbort':
      /navigation aborted|navigation failed/i.test(e.message)?'navigationFailed':
      /Timeout/.test(e.message)?'timeout':'exception')
    throw e
  }
}
"""


def replace(text, before, after):
    require(text.count(before) == 1, "Unexpected 019 fixture")
    return text.replace(before, after)


def instrument(ext, text):
    if ext == "py":
        text = replace(text, "    reloading = asyncio.Event()", WIRE + "    reloading = asyncio.Event()")
        text = replace(
            text,
            "                    reloading.set()",
            '                    wire("document")\n                    reloading.set()',
        )
        text = replace(
            text,
            '                        observed["cancelled"] += 1',
            '                        wire("sent204")\n                        observed["cancelled"] += 1',
        )
        text = replace(
            text,
            "            async def after_reload(message):",
            "            payload=bytearray()\n            async def after_reload(message):" + PREFIX,
        )
        return replace(
            text,
            "                        await send(message)\n                    await asyncio.wait_for",
            '                        await send(message)\n                        wire("headers")\n                    await asyncio.wait_for',
        )
    text = replace(
        text,
        "async function observe(page) {",
        "async function observe(page) {\n  await observeNavigation(page)",
    )
    text = replace(text, "  events.confirmedSend++", "  note('sent')\n  events.confirmedSend++")
    text = replace(
        text,
        "    const freshRead = (url) => page.waitForResponse((r) => r.url() === url && fresh.has(r.request()))",
        """    const freshRead = (url) => page.waitForResponse((r) => r.url() === url && fresh.has(r.request())).then(r=>{
      note(['control','operations','targets','limits'][urls.indexOf(url)])
      return r
    })""",
    )
    text = replace(
        text, "  reloading = true", "  note('cancelPassed')\n  await waitForFirst()\n  reloading = true"
    )
    return PAGE + replace(text, "      () => page.reload(),", "      () => reload(page),")


def prepare(src, scenarios, group):
    require(scenarios == ["clients", *JOBS[group]], "Wrong navigation inputs")
    history.install(src, [MODES[c] for c in JOBS[group]], group)
    for ext in history.FIXTURES:
        path = src / "scripts/frontend_acceptance" / ("fe13_blank_pair." + ext)
        require(path.resolve() == path and path.stat().st_nlink == 1, "Private copy required")
        data = instrument(ext, path.read_text())
        path.write_text(data)
        require(digest(path) == sha256(data.encode()).hexdigest(), "Changed probe")


def source(matrix):
    require(
        digest(PINS) == "ce0a12bf57504a7869d82be6422b74775e35dd3c741e11a790af4fcbef36635f"
        and json.loads((matrix / "versions.json").read_bytes())["batch"] == BATCH,
        "019 only",
    )


def check(row, report):
    return row["case"] == "clients" or history.assess(dict(row, case=MODES[row["case"]]), report)


def run(args):
    require(
        {k for _, k in socket.if_nameindex()} == {"lo"} and args.output == Path("/r"),
        "Private namespace required",
    )
    source(args.matrix)
    args.groups, args.views, args.engines = [args.case], ["desktop"], ["firefox"]
    args.cases = JOBS[args.case]
    args.output /= args.case
    args.pins, args.explain = PINS, False
    cases = {k: history.CASES[v] for k, v in MODES.items()}
    return replay.run(args, cases=cases, prepare_extra=prepare, assess=check)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    p.add_argument("--case", choices=JOBS, help=argparse.SUPPRESS)
    options = p.parse_args()
    options.matrix = options.matrix.resolve(strict=True)
    if options.case:
        raise SystemExit(run(options))
    launch = bound(launcher.launch, source=source, JOBS=JOBS, __file__=__file__)
    raise SystemExit(launch(options.matrix, options.output.absolute(), options.browsers.resolve(strict=True)))
