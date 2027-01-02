"""INT-049 negative control on D. Only import the reviewed Rust timeout diagnostic."""

import argparse
from hashlib import sha256
import os
from pathlib import Path

from batch import BE, ROOT, git, require
from candidate_controls import bound
import order_023_seen as original
from scripts.build.common import digest
import service_018 as service

DELTA = "2da325d38ffebfdb13003df4c1f85576db4ff28a"
SEEN = "e92c69f6b6787702e19e0bdca0f752646ffbb1615c706386bf0cb4d11492efa6"
POLLING = "0a22ab825eed5762985af78953be4884edaa4af55d79ced246d9473b20499390"
FILES = {
    "rust_order_seen.mjs",
    "rust_update_polling.mjs",
    "test_rust_import_recovery.py",
    "test_rust_models.py",
    "test_rust_order.py",
    "test_rust_order_revocation.py",
    "test_rust_p0_routes.py",
}
REGISTER = """
import sys
sys.path.insert(0, "scripts")
import rust_regression as driver
assert "order_seen" not in driver.SELF_ISOLATED and "order_seen" not in driver.OPTIONS
driver.OPTIONS["order_seen"] = ["--candidate-only", "--case", "failed"]
driver.main()
"""

# This entry point runs in the private Playwright fixture, never in the page.
# Only the reported function name changes. Preserve the actual counters, offsets,
# network traffic, product JS, read model and original timeout assertion.
CONTROL = r"""
import { chromium } from '../frontend/node_modules/playwright/index.mjs'
const launch = chromium.launch.bind(chromium)
let masked = 0, version
chromium.launch = async (...args) => {
  const browser = await launch(...args)
  version = browser.version()
  const create = browser.newContext.bind(browser)
  browser.newContext = async (...args) => {
    const ctx = await create(...args)
    const attach = ctx.newCDPSession.bind(ctx)
    ctx.newCDPSession = async (...args) => {
      const cdp = await attach(...args)
      const send = cdp.send.bind(cdp)
      cdp.send = async (method, ...args) => {
        const result = await send(method, ...args)
        if (method === 'Profiler.takePreciseCoverage') {
          for (const script of result.result) {
            if (!script.url.endsWith('/assets/' + coordinator)) continue
            for (const fn of script.functions) {
              if (fn.functionName === 'markSeen' && fn.ranges[0].count > 0) {
                masked++
                fn.functionName = 'testHiddenMark'
              }
            }
          }
        }
        return result
      }
      return cdp
    }
    return ctx
  }
  return browser
}
const print = console.error
console.error = (...args) => {
  print(...args)
  if (args.length === 1 && args[0]?.outcome === 'failed') {
    print('RC_DIAG ' + JSON.stringify({masked, version, diagnostic: args[0]}))
  }
}
const coordinator = 'COORDINATOR_ASSET'
await import('./delta-order.mjs')
"""


def change(pins):
    base = pins[BE]
    require(git(ROOT, "rev-parse", DELTA + "^").decode().strip() == base, "Different parent")
    paths = git(ROOT, "diff", "--name-only", base, DELTA).decode().splitlines()
    require(set(paths) == {"scripts/" + name for name in FILES}, "Review changed test-only delta")
    raw = git(ROOT, "show", DELTA + ":scripts/rust_order_seen.mjs")
    require(sha256(raw).hexdigest() == SEEN, "Unexpected diagnostic")
    return raw


def control(dist):
    [asset] = (dist / "assets").glob("sessionPreferences-*.js")
    require(asset.name.isascii() and asset.stem.replace("-", "").replace("_", "").isalnum(), "Unknown asset")
    return CONTROL.replace("COORDINATOR_ASSET", asset.name).encode()


def stage(output, matrix, target, proof, pair, pins, env):
    lab = original.stage(output, matrix, target, proof, pair, pins, env)
    scripts = lab / "scripts"
    with (scripts / "delta-order.mjs").open("xb") as f:
        f.write(change(pins))
    entry = scripts / "rust_order_seen.mjs"
    require(entry.stat().st_nlink == 1 and entry.resolve() == entry, "Private copy required")
    entry.write_bytes(control(lab / "frontend/dist"))
    require(digest(scripts / "delta-order.mjs") == SEEN, "Staged diagnostic changed")
    return lab


def run(args):
    args.matrix = args.matrix.resolve(strict=True)
    pins, _, _, _ = original.candidate(args.matrix)
    change(pins)
    args.pair, args.suite = "D", original.SUITES
    parent = args.output.absolute().parent.stat()
    require(parent.st_uid == os.geteuid() and not parent.st_mode & 0o077, "Use a private directory")
    execute = bound(
        service.execute,
        stage=stage,
        command=bound(service.command, REGISTER=REGISTER),
        INVENTORY=original.INVENTORY,
    )
    return bound(
        service.run,
        reviewed=original.reviewed,
        execute=execute,
        INVENTORY=original.INVENTORY,
        __file__=__file__,
    )(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
