"""019 A. Locate control reads relative to a cancelled Firefox touch navigation."""

import argparse
from pathlib import Path
import socket

from batch import require
from candidate_controls import bound
import navigation_019 as original
import quota_navigation as probe
import replay

JOBS = {"A": ["nav-cut", "cut-repeat"]}
SERVICE = """
            if path.endswith("/control") and host.calls("turn/start"):
                wire("controlStart")
                async def trace_control(message):
                    await send(message)
                    if message["type"] == "http.response.start":
                        wire("control200" if message["status"] == 200 else "controlOther")
                    elif not message.get("more_body"):
                        wire("controlEnd")
                return await app(scope,receive,trace_control)
"""
PAGE = """
  const controls=new WeakMap()
  let count=0
  page.on('request', q=>{
    if (q.url().endsWith('/control')) {
      controls.set(q,++count)
      note('request'+count)
    }
  })
  page.on('response', r=>{
    const id=controls.get(r.request())
    if(id) note('status'+r.status()+'_'+id)
  })
  for (const kind of ['requestfailed','requestfinished']) page.on(kind,q=>{
    if(controls.has(q)) note(kind+controls.get(q))
  })
"""


def prepare(src, scenarios, group):
    require(group == "A" and scenarios == ["clients", *JOBS[group]], "Wrong control cases")
    original.install(src, ["clients", "nav-cut"], group)
    for ext in original.FIXTURES:
        path = src / "scripts/frontend_acceptance" / f"fe13_blank_pair.{ext}"
        require(path.resolve() == path and path.stat().st_nlink == 1, "Private fixture required")
        text = probe.instrument(ext, path.read_text())
        if ext == "py":
            tag = '            path = scope["path"]'
            text = probe.replace(text, tag, tag + SERVICE)
        else:
            tag = "async function observeNavigation(page) {"
            text = probe.replace(text, tag, tag + PAGE)
        path.write_text(text)


def check(row, report):
    return row["case"] == "clients" or original.assess(dict(row, case="nav-cut"), report)


def run(args):
    require(
        {k for _, k in socket.if_nameindex()} == {"lo"} and args.output == Path("/r") and args.case == "A",
        "Private only",
    )
    probe.source(args.matrix)
    args.groups, args.views, args.engines = ["A"], ["touch"], ["firefox"]
    args.output /= "A"
    args.cases = JOBS["A"]
    args.pins, args.explain = probe.PINS, False
    return replay.run(
        args,
        cases={case: original.CASES["nav-cut"] for case in args.cases},
        prepare_extra=prepare,
        assess=check,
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
    launch = bound(probe.launcher.launch, source=probe.source, JOBS=JOBS, __file__=__file__)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers.resolve(strict=True)))
