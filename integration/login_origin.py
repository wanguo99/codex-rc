"""018 C. Abort only the first anonymous reads before a synthetic login."""

import argparse
import json
from pathlib import Path
import socket

from batch import require
from candidate_controls import bound
from goal_flows import replace_once
import order_023 as launcher
import paired
import priority_018 as main
import replay
from scripts.build.common import digest

JOBS = {"C": ["login-clean", "login-cut", "login-guard"]}
PLAN = "16411f9d7c2195d8c933a5a511344a4a5d84ee09975df203b78edd59453dd846"
WATCH = """
  const cut = !process.env.RC_TRACE_PATH.includes('-login-clean-')
  const urls = new Set([api + 'auth/session', api + 'deployment'])
  const note = (kind) => appendFileSync(process.env.RC_TRACE_PATH+'.states', kind+' '+Date.now()+'\\n')
  for(const url of urls) if(cut) await page.route(url, async route => {
    note(url.endsWith('session') ? 'cutSession':'cutDeployment')
    await route.abort('connectionreset')
  }, {times:1})
  await page.addInitScript(()=>{
    let last=''
    const observe=()=>{
      const name=document.querySelector('#login-name')
      const password=document.querySelector('#login-password')
      const visible=el=>el?.getClientRects().length>0
      const state=(!name || !password) ? 'absent' :
        !(visible(name) && visible(password)) ? 'hidden' :
        name.disabled || password.disabled ? 'disabled' : 'ready'
      if(state!==last){console.debug('login-state-'+state);last=state}
    }
    new MutationObserver(observe).observe(document,{subtree:true,attributes:true,childList:true})
  })
  page.on('console',m=>{
    if(/^login-state-(ready|absent|hidden|disabled)$/.test(m.text())) note(m.text())
  })
  note('begin')
"""


def source(matrix):
    require(
        digest(main.PINS) == main.PINS_SHA
        and json.loads((matrix / "versions.json").read_bytes())["batch"]
        == "6a8307a74bd44900a0c20c5c0cc4cd73",
        "Wrong 018 source",
    )


def prepare(src, cases, group):
    require(group == "C" and cases == ["clients", *JOBS["C"]], "Unexpected scope")
    path = src / "scripts/frontend_acceptance/plan_fixture.mjs"
    require(
        path.resolve() == path and path.stat().st_nlink == 1 and digest(path) == PLAN, "Changed plan fixture"
    )
    text = path.read_text()
    tag = "  const initial = page.waitForResponse(api + 'targets')"
    text = replace_once(
        text,
        tag,
        WATCH
        + """
  const guard=process.env.RC_TRACE_PATH.includes('-login-guard-')
  const real=page.waitForResponse(api + 'targets')
  const initial=guard?real.then(value=>({value}),error=>({error})):real""",
    )
    text = replace_once(text, "  await page.goto(origin)", "  await page.goto(origin)\n  note('loaded')")
    text = replace_once(
        text,
        "  const t = (await (await initial).json()).items[0]",
        """  note('loginReturned')
  const reply=await initial
  if(guard && reply.error)throw reply.error
  const t=(await (guard?reply.value:reply).json()).items[0]""",
    )
    path.write_text("import { appendFileSync } from 'node:fs'\n" + text)


def check(row, report):
    return main.assess(dict(row, case="report" if row["case"] != "clients" else "clients"), report)


def run(args):
    require(
        {k for _, k in socket.if_nameindex()} == {"lo"} and args.output == Path("/r") and args.case == "C",
        "Private only",
    )
    source(args.matrix)
    args.groups, args.views, args.engines = ["C"], ["touch"], ["chromium"]
    args.output /= "C"
    args.cases = JOBS["C"]
    args.pins, args.explain = main.PINS, False
    return replay.run(
        args, cases={case: paired.CASES["report"] for case in args.cases}, prepare_extra=prepare, assess=check
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=JOBS, help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    if args.case:
        raise SystemExit(run(args))
    launch = bound(launcher.launch, source=source, JOBS=JOBS, __file__=__file__)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers.resolve(strict=True)))
