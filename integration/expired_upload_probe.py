"""Only exercise the frozen 010 D Web assets with in-memory workspace replies."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from batch import FE, ROOT, git, require
from candidate_controls import assembly
from paired import ENGINES
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from upload_async_callers import asynchronous
from upload_callers import check_chunk
from upload_controls import UPLOAD
from web_lab import run_browser, setup_web

JOB = "frontend/tests/fe13/expired-upload.mjs"
CALLERS = Path(__file__).with_name("upload_callers.mjs")
PROBE = r"""
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const path = '/api/v2/targets/east/threads/shared'
const action = (page, name) => page.getByRole('button', { name, exact: true })
const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('fixture bytes') })
const paint = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

// The existing Chromium observer records only caller offsets in the verified 010 page bundle.
async function observe(page) {
  if (engine !== 'chromium') return []
  __CALLERS__
  return callers
}

async function scenario(ctx, state) {
  const { page, controls } = ctx
  page.setDefaultTimeout(7000)
  state.version = page.context().browser().version()
  ctx.updateAttention(false, undefined, false)
  state.phase = 'workspace'
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await controls.waitForLiveSelection('east', 'shared')
  await page.locator('.attachment-upload-toggle:enabled').waitFor()
  await page.getByLabel('更多附件选项').click()
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    action(page, '上传到工程目录').click(),
  ])
  state.phase = 'observe'
  const callers = await observe(page)
  await page.evaluate(() => {
    window.expiryEvents = 0
    window.addEventListener('codex-rc:auth-expired', () => window.expiryEvents++)
  })
  const step = (req) => {
    const u = new URL(req.url())
    if (req.method() === 'GET' && u.pathname === path + '/control') return 'H086'
    if (req.method() === 'POST' && u.pathname === path + '/project-files') return 'H101'
    if (req.method() === 'GET' && u.pathname === '/api/v2/auth/session' && !u.searchParams.has('capabilities'))
      return 'H027'
    return null
  }
  let sent401 = false
  // All API calls use the synthetic page fixture. No service, cookie or token is involved.
  await page.route('**/api/v2/**', async (route) => {
    const op = step(route.request())
    if (op === 'H101') {
      sent401 = true
      return route.fulfill({ status: 401, json: { detail: 'Fixture device expired' } })
    }
    if (op === 'H027' && sent401) return route.fulfill({ status: 200, json: { authenticated: false } })
    return route.fallback()
  })
  page.on('request', (req) => {
    const key = step(req)
    if (key) state.requests.push(key)
    if (key === 'H101') {
      const value = req.headers()['x-rc-file-name']
      state.files.push(value === 'expired.bin' ? 'first' : value === 'never.bin' ? 'second' : 'other')
    }
  })
  page.on('response', (res) => {
    const key = step(res.request())
    if (key) state.replies.push([key, res.status()])
    else if (res.status() === 401) state.other401++
  })
  if (state.deny === 'H086') controls.expireOnRead = path + '/control'
  state.phase = 'choose'
  const verify = page.waitForResponse((r) => step(r.request()) === 'H027').catch(() => null)
  await picker.setFiles([file('expired.bin'), file('never.bin')])
  state.phase = 'login'
  await action(page, '登录').waitFor()
  state.phase = 'session'
  const answer = await verify
  state.anonymous = answer ? (await answer.json()).authenticated === false : null
  await paint(page)
  state.login = await action(page, '登录').isVisible()
  state.workspaces = await page.locator('.workspace').count()
  state.events = await page.evaluate(() => window.expiryEvents)
  state.writes = [ctx.commandWrites.length, ctx.interactionWrites.length, ctx.lifecycleWrites.length]
  state.readSites = callers.map((sites) => sites.filter((k) => [33009, 33856, 34996].includes(k)))
  state.phase = 'complete'
}

for (const view of ['desktop', 'touch']) {
  for (const deny of ['H086', 'H101']) {
    const hasTouch = view === 'touch'
    const viewport = hasTouch ? { width: 390, height: 844 } : { width: 1360, height: 840 }
    const state = { engine, view, deny, phase: 'setup', requests: [], replies: [], files: [], other401: 0 }
    try {
      await withWorkspaceFixture((ctx) => scenario(ctx, state), { viewport, hasTouch })
      const sent = deny === 'H101'
      const replies = sent ? [['H086',200],['H101',401],['H027',200]] : [['H086',401],['H027',200]]
      const same = (a,b) => JSON.stringify(a) === JSON.stringify(b)
      state.matched = state.login && state.workspaces === 0 && state.events === 1 && state.anonymous &&
        same(state.files, sent ? ['first'] : []) && same(state.writes, [0,0,0]) &&
        same(state.requests, replies.map(([op]) => op)) && same(state.replies, replies) &&
        state.other401 === 0 && (engine !== 'chromium' || same(state.readSites, [[33856]]))
    } catch (error) {
      state.matched = false
      state.timeout = error.name === 'TimeoutError'
    }
    if (!state.matched) process.exitCode = 1
    console.log('EXPIRED ' + JSON.stringify(state))
  }
}
"""


def script(chunk, async_callers=False, commit=None):
    observer = CALLERS.read_text()
    require(observer.count("__CHUNK__") == PROBE.count("__CALLERS__") == 1, "Changed observer")
    if async_callers:
        source = git(ROOT, "show", f"{commit}:rust-{UPLOAD}")
        text = asynchronous(source, chunk).decode()
        start = text.index("      const session = await page.context().newCDPSession(page)")
        stop = text.index("      const sequence = []", start)
        observer = text[start:stop]
    else:
        observer = observer.replace("__CHUNK__", chunk)
    return PROBE.replace("__CALLERS__", observer).encode()


def run(matrix, folder, async_callers):
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    require(
        os.geteuid()
        and sys.prefix != sys.base_prefix
        and __debug__
        and folder.resolve() == folder
        and not any(folder.is_relative_to(p) for p in (browsers, matrix, ROOT, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use private venv and new folder outside checkout",
    )
    pins, header, programs = assembly("010", matrix, "D")
    target, proof = programs["D"]
    # B only selects the new frontend fixture sources. Dist comes from the verified D assembly.
    src, dist = setup_web(folder, matrix, pins, target, "B")
    data = script(check_chunk(dist, "010"), async_callers, pins[FE])
    with (src / JOB).open("xb") as stream:
        stream.write(data)
    exits = {}
    logs = {}
    for engine in ("chromium",) if async_callers else ENGINES:
        require(
            (src / JOB).read_bytes() == data and manifest(dist)["sha256"] == proof["frontendSha256"],
            "Changed D assets",
        )
        result = run_browser(src, browsers, folder, engine, engine, ["node", JOB])
        exits[engine] = result.returncode
        logs[engine] = digest(folder / (engine + ".log"))
        print(engine, result.returncode, flush=True)
    require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed D assets")
    with (folder / "source.json").open("x") as out:
        json.dump(
            dict(
                batch=header["batch"],
                pins=pins,
                group="D",
                run=proof["run"],
                web=proof["frontendSha256"],
                probe=digest(Path(__file__)),
                job=sha256(data).hexdigest(),
                exit=exits,
                logs=logs,
            ),
            out,
            sort_keys=True,
        )
    return int(any(exits.values()))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--async-callers", action="store_true")
    args = cli.parse_args()
    sys.exit(run(args.matrix.resolve(strict=True), args.output.absolute(), args.async_callers))
