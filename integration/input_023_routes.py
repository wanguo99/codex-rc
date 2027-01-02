"""INT-078. Hold an unrelated GET in the original context guard while removing a page route."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

from batch import ROOT, require
import input_023
from scripts.build.common import digest
from web_lab import run_browser

CORE = "4ef8330594818d8f464de939e32bca62b758099e0d0e94a56095406da963f7f1"
LOCK = "b3a3a66c6fb7ebc66e94da8c53206f93501e657d2579002ac05a1eaf503488e7"
PROBE = r"""
import { chromium } from './frontend/node_modules/playwright/index.mjs'
import { createServer } from 'node:http'
import assert from 'node:assert/strict'
const deadline = setTimeout(() => process.exit(2), 25000)
let gets = 0
const server = createServer((req, res) => {
  assert.equal(req.method, 'GET')
  if (req.url === '/control') ++gets
  res.end(req.url === '/' ? '<html></html>' : 'ok')
})
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
assert.ok(![7002,8001].includes(server.address().port))
const origin = 'http://127.0.0.1:' + server.address().port
const url = origin + '/control'
const base = ''
const submissions = []
let blocked = false
const guard = GUARD
async function run(browser, mode) {
  const ctx = await browser.newContext({serviceWorkers:'block'})
  const page = await ctx.newPage()
  await page.goto(origin)
  const entered = Promise.withResolvers()
  const release = Promise.withResolvers()
  const done = Promise.withResolvers()
  const events = []
  let handled = 0, requests = 0
  const before = gets
  await ctx.route('**/*', async route => {
    if (route.request().url() !== url) return guard(route)
    assert.equal(++handled, 1)
    events.push('context-held')
    entered.resolve()
    await release.promise
    events.push('continue')
    try {
      await guard(route)
      events.push('continued')
    } catch (err) {
      assert.match(err.message, /^route\.continue: Route is already handled!$/)
      events.push('already-handled')
    }
    done.resolve()
  })
  const endpoint = mode === 'exact' ? origin + '/project-files' : MATCH
  await page.route(endpoint, () => assert.fail('unrelated request entered upload handler'))
  page.on('request', req => { if (req.url() === url) requests++ })
  const received = page.evaluate(async u => (await fetch(u)).text(), url)
  await entered.promise
  assert.equal(gets, before)
  const remove = async () => {
    events.push('remove')
    if (mode === 'wait') await page.unrouteAll({behavior:'wait'})
    else await page.unroute(endpoint)
  }
  const read = async () => {
    assert.equal(await received, 'ok')
    events.push('received')
  }
  if (mode !== 'after') await remove()
  if (mode === 'early' || mode === 'wait') await read()
  release.resolve()
  await done.promise
  if (mode === 'after' || mode === 'exact') await read()
  if (mode === 'after') await remove()
  await ctx.close()
  assert.equal(blocked, false)
  assert.equal(submissions.length, 0)
  console.log(JSON.stringify({mode, version:browser.version(), handled, requests, gets: gets - before, events}))
}
let browser
try {
  browser = await chromium.launch({args:['--no-proxy-server']})
  for (const mode of ['early','wait','after','exact']) await run(browser, mode)
} finally {
  await browser?.close()
  server.close()
  clearTimeout(deadline)
}
"""


def probe(lab):
    source = lab / "scripts/rust_input_browser.mjs"
    require(
        digest(source) == input_023.INPUTS[source.name]
        and digest(lab / "frontend/package-lock.json") == LOCK
        and digest(lab / "frontend/node_modules/playwright-core/lib/coreBundle.js") == CORE,
        "Wrong fixture or Playwright version",
    )
    text = source.read_text()
    guard = text.split("await context.route('**/*', ")[1].split(")\n    await context.routeWebSocket")[0]
    match = text.split("const endpoint = ")[1].splitlines()[0]
    require("return route.continue()" in guard and "/project-files" in match, "Changed route")
    return PROBE.replace("GUARD", guard).replace("MATCH", match)


def run(lab, output):
    os.umask(0o077)
    parent = output.parent.stat()
    require(
        os.geteuid()
        and parent.st_uid == os.geteuid()
        and not parent.st_mode & 0o077
        and output == output.resolve()
        and output.parent == lab.parent.parent
        and output.is_relative_to(ROOT / ".local"),
        "Use a private sibling of the original run",
    )
    source = probe(lab)
    output.mkdir(mode=0o700)
    command = ["node", "--input-type=module", "--eval", source]
    browser = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    code = run_browser(lab, browser, output, "chromium", "routes", command).returncode
    with (output / "result.json").open("x") as stream:
        print(
            json.dumps(
                dict(exit=code, script=sha256(source.encode()).hexdigest(), log=digest(output / "routes.log"))
            ),
            file=stream,
        )
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raise SystemExit(run(args.run.resolve(strict=True) / "lab", args.output.absolute()))
