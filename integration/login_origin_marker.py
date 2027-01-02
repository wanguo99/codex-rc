"""Match the startup H027 capability probe independently from the later login status read."""

import argparse
from pathlib import Path

from candidate_controls import bound
from goal_flows import replace_once
import login_origin as original

JOBS = {"C": ["login-probe", "login-chunk", "login-guard"]}
CUT = """
  if (!process.env.RC_TRACE_PATH.includes('-login-probe-')) {
    await page.route(/\\/assets\\/RcApp-[a-zA-Z0-9_-]+\\.js$/, async route=>{
      note('cutChunk')
      await route.abort('connectionreset')
    },{times:1})
  }
"""


def prepare(src, cases, group):
    watch = replace_once(
        original.WATCH, "api + 'auth/session'", "api + 'auth/session?capabilities=browser-login'"
    )
    watch = replace_once(watch, "url.endsWith('session')", "url.includes('session?')")
    bound(original.prepare, WATCH=watch + CUT, JOBS=JOBS)(src, cases, group)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=JOBS, help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    if args.case:
        raise SystemExit(bound(original.run, JOBS=JOBS, prepare=prepare)(args))
    launch = bound(original.launcher.launch, source=original.source, JOBS=JOBS, __file__=__file__)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers.resolve(strict=True)))
