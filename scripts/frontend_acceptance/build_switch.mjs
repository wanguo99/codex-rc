// Run with two clean local Vite dist directories, e.g.
// PLAYWRIGHT_BROWSER=chromium node scripts/frontend_acceptance/build_switch.mjs old/frontend/dist frontend/dist [--narrow]
// Uses the loopback workspace fixture with synthetic account, socket and operation data.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { cp, mkdir, mkdtemp, readFile, readdir, realpath, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { brotliDecompressSync, gunzipSync } from 'node:zlib'
import { retainAssets } from '../../frontend/scripts/retain-assets.mjs'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const [previous, current, option, ...extra] = process.argv.slice(2)
const narrow = option === '--narrow'
const viewport = narrow ? { width: 390, height: 844 } : { width: 1280, height: 800 }
const report = { engine, viewport, hasTouch: narrow, checks: [] }
let phase = 'inputs'
const hash = (bytes) => createHash('sha256').update(bytes).digest('hex')
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const editor = (page) => page.getByLabel('会话消息输入', { exact: true })
const entry = (page) => page.locator('script[type="module"][src]').first().getAttribute('src')
function storage(owner) {
  const identity = ['central', owner + '-user', owner + '-workspace']
  return {
    appearanceKey: 'codex-rc.workspace.appearance.v1:' + JSON.stringify(identity),
    journalKey: 'codex-rc.unified.operations.' + JSON.stringify([...identity, owner + '-device']),
  }
}
const { appearanceKey, journalKey } = storage('fixture')

// Freeze both builds before opening a browser. Hash only the public files, in
// runtime_pair.verify_dist order. Retained predecessor chunks are staged later.
async function snapshot(source, dist) {
  const files = new Map()
  for (const folder of ['', 'assets', 'icons']) {
    const root = join(source, folder)
    assert.equal(await realpath(root), resolve(root))
    await mkdir(join(dist, folder), { recursive: true })
    for (const file of await readdir(root, { withFileTypes: true })) {
      if (!folder && !['sw.js', 'manifest.webmanifest', 'index.html'].includes(file.name)) continue
      assert.ok(file.isFile())
      const name = join(folder, file.name)
      const bytes = await readFile(join(root, file.name))
      files.set(name, bytes)
      await writeFile(join(dist, name), bytes)
    }
  }
  const manifest = createHash('sha256'),
    compressed = createHash('sha256')
  let publicFiles = 0
  const compressedFiles = { br: 0, gzip: 0 }
  for (const name of [...files.keys()].sort()) {
    if (/\.(?:br|gz)$/.test(name)) {
      assert.ok(files.has(name.slice(0, -3)))
      continue
    }
    publicFiles++
    const bytes = files.get(name)
    manifest.update(name + '\0').update(Buffer.from(hash(bytes), 'hex'))
    for (const [suffix, key, decode] of [
      ['.br', 'br', brotliDecompressSync],
      ['.gz', 'gzip', gunzipSync],
    ]) {
      const copy = files.get(name + suffix)
      if (!copy) continue
      assert.ok(decode(copy).equals(bytes))
      compressed.update(name + suffix + '\0').update(Buffer.from(hash(copy), 'hex'))
      compressedFiles[key]++
    }
  }
  const html = files.get('index.html')
  const path = html.toString().match(/<script type="module"[^>]* src="(\/assets\/index-[\w-]+\.js)"/)?.[1]
  assert.ok(path && files.has(path.slice(1)))
  const menus = [...files.keys()].filter((name) => /^assets\/SettingsDialog-[\w-]+\.js$/.test(name))
  assert.equal(menus.length, 1, 'Use clean, unretained builds')
  const summary = {
    entry: path,
    publicFiles,
    manifestSha256: manifest.digest('hex'),
    compressedFiles,
    compressedSha256: compressed.digest('hex'),
  }
  return { dist, summary, menu: '/' + menus[0], menuHash: hash(files.get(menus[0])), htmlHash: hash(html) }
}

function sideEffects(ctx, messages, saves, logouts = 0) {
  const messagePath = '/targets/east/threads/shared/messages'
  const expected = [
    '/auth/login',
    '/auth/password',
    ...Array(saves).fill('/appearance'),
    ...Array(messages).fill(messagePath),
    ...Array(logouts).fill('/auth/logout'),
  ]
  assert.deepEqual(
    ctx.writes,
    expected.map((path) => ctx.api + path),
  )
  assert.equal(ctx.commandWrites.length, messages)
  assert.equal(ctx.lifecycleWrites.length + ctx.interactionWrites.length + ctx.settingsWrites.length, 0)
}

async function noContent(page, text) {
  assert.ok(
    await page.evaluate(
      (value) => !JSON.stringify([localStorage, sessionStorage, history.state]).includes(value),
      text,
    ),
  )
}

async function sameScope(ctx, build) {
  const { page, origin, controls, versions } = ctx
  await editor(page).waitFor()
  await controls.waitForLiveSelection('east', 'shared')
  assert.equal(page.url(), origin + '/')
  assert.equal(await entry(page), build.summary.entry)
  const state = await page.evaluate(() => history.state)
  assert.equal(state.rcDevice, 'fixture-device')
  const { owner, target, epoch, threadId, archived } = state.codexRcOpenSession
  assert.deepEqual(
    { owner, target, epoch, threadId, archived },
    {
      owner: JSON.stringify(['central', 'fixture-device', 'fixture-user', 'fixture-workspace']),
      target: 'east',
      epoch: versions.east.epoch,
      threadId: 'shared',
      archived: false,
    },
  )
}

async function replaceAssets(ctx, from, to) {
  const { assetServer, page, origin, controls } = ctx
  const before = controls.eventSocket
  await assetServer.switchBuild(to.dist)
  const notice = page.locator('.service-notice')
  const [probe] = await Promise.all([
    page.waitForResponse((res) => res.url() === origin + '/' && res.request().resourceType() === 'fetch'),
    notice.waitFor(),
    controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 })),
  ])
  assert.equal(probe.status(), 200)
  assert.equal(hash(await probe.body()), to.htmlHash)
  await notice.waitFor({ state: 'detached' })
  assert.notEqual(controls.eventSocket, before)
  // Exceed the first 2500 ms automatic refresh deadline while the editor has no focus.
  assert.ok(
    await page.evaluate(
      () =>
        !document.hidden &&
        !document.querySelector('dialog[open],[role="dialog"],:focus:is(input,textarea,[contenteditable])'),
    ),
  )
  await delay(3100)
  assert.equal(await entry(page), from.summary.entry)
}

async function preference(ctx, personal, theme, chatWidth) {
  const { page } = ctx
  await page.waitForFunction(
    ([key, theme, chatWidth]) => {
      const saved = JSON.parse(localStorage.getItem(key))
      return (
        saved?.theme === theme &&
        saved.chatWidth === chatWidth &&
        saved.width === 372 &&
        history.state.codexRcThemePreference === theme &&
        document.documentElement.dataset.theme === (theme === 'system' ? 'light' : theme)
      )
    },
    [appearanceKey, theme, chatWidth],
  )
  assert.equal(personal.settings.theme, theme)
  assert.equal(personal.settings.chatWidth, chatWidth)
}

async function draftSwitch(ctx, personal, from, to, step, theme, chatWidth, saves) {
  const { page, assetServer, sessionRow, showSessionList, controls } = ctx
  const text = '合成未发草稿-' + step
  phase = step + '-draft'
  await editor(page).fill(text)
  await editor(page).blur()
  assert.ok(!assetServer.requests.some((r) => r.path === from.menu))
  assert.equal(await page.evaluate(async (path) => Boolean(await caches.match(path)), from.menu), false)
  await replaceAssets(ctx, from, to)
  assert.equal(await editor(page).inputValue(), text)
  await noContent(page, text)
  sideEffects(ctx, 0, saves - 1)
  report.checks.push(phase)
  phase = step + '-old-menu'
  if (narrow) {
    await showSessionList()
    await button(page, '展开导航侧栏').click()
  }
  const start = assetServer.requests.length
  await button(page, '系统设置').click()
  const menu = page.getByRole('dialog', { name: '系统设置', exact: true })
  await menu.getByRole('tab', { selected: true }).waitFor()
  const served = assetServer.requests.slice(start).find((r) => r.path === from.menu)
  assert.equal(served?.contentType, 'application/javascript')
  assert.ok(['br', 'gzip'].includes(served.encoding))
  const bytes = await page.evaluate(
    async (path) => Array.from(new Uint8Array(await (await fetch(path)).arrayBuffer())),
    from.menu,
  )
  assert.equal(hash(Buffer.from(bytes)), from.menuHash)
  await menu.getByLabel('主题', { exact: true }).selectOption(theme)
  const percent = menu.getByRole('spinbutton', { name: '正文宽度百分比' })
  await percent.fill(String(chatWidth))
  await percent.blur()
  await button(menu, '保存设置').click()
  await menu.getByRole('status').filter({ hasText: '已保存' }).waitFor()
  await button(menu, '关闭设置').click()
  if (narrow) await sessionRow('项目 A').locator('.thread-row').click()
  await page.waitForFunction(
    (value) => document.querySelector('textarea[aria-label="会话消息输入"]')?.value === value,
    text,
  )
  assert.equal(await editor(page).inputValue(), text)
  await preference(ctx, personal, theme, chatWidth)
  sideEffects(ctx, 0, saves)
  report.checks.push(phase)
  phase = step + '-idle-reload'
  controls.liveSelection = null
  const loaded = page.waitForEvent('load')
  await editor(page).fill('')
  await editor(page).blur()
  await loaded
  await sameScope(ctx, to)
  assert.equal(await editor(page).inputValue(), '')
  await preference(ctx, personal, theme, chatWidth)
  sideEffects(ctx, 0, saves)
  report.checks.push(phase)
}

async function journal(ctx, op, text, count) {
  const { page, versions } = ctx
  const rows = await page.evaluate((key) => JSON.parse(sessionStorage.getItem(key)), journalKey)
  assert.deepEqual(rows, [
    { target: 'east', threadId: 'shared', id: op.operationId, action: 'message', epoch: versions.east.epoch },
  ])
  await noContent(page, text)
  sideEffects(ctx, count, 2)
}

async function outstanding(ctx, personal, from, to, count) {
  const { page, assetServer, controls, commandRecords, commandWrites, reads, api } = ctx
  const prefix = count === 1 ? 'previous-' : 'candidate-'
  const text = '合成消息不允许重放-' + count
  const send = button(page, '发送'),
    review = button(page, '核对操作')
  const delivery = page.locator('.message.user').filter({ hasText: text })
  phase = prefix + 'pending'
  // The loopback server returns a real 503. Hold only the delivery to the
  // application, so browser engines with service workers see the same fault.
  await page.evaluate(() => {
    const original = window.fetch
    window.fetch = async function (input, init) {
      const response = await original.call(window, input, init)
      if (init?.method === 'POST' && response.url.endsWith('/messages')) {
        window.fetch = original
        window.heldStatus = response.status
        await new Promise((resolve) => {
          window.releaseHeld = resolve
        })
      }
      return response
    }
  })
  controls.loseNext = true
  let op
  try {
    await editor(page).fill(text)
    await send.click()
    await page.waitForFunction(() => Boolean(window.releaseHeld))
    assert.equal(await page.evaluate(() => window.heldStatus), 503)
    await editor(page).blur()
    op = commandRecords.at(-1)
    assert.equal(op.state, 'unknown')
    assert.equal(op.operationId, commandWrites[count - 1].body.operationId)
    assert.equal(commandWrites[count - 1].body.text, text)
    await replaceAssets(ctx, from, to)
    assert.ok(await button(page, '发送中').isDisabled())
    assert.equal(await button(page, '发送中').getAttribute('aria-busy'), 'true')
    assert.equal(await review.count(), 0)
    await delivery.getByRole('status', { name: '发送中', exact: true }).waitFor()
    await journal(ctx, op, text, count)
    report.checks.push(phase)
  } finally {
    await page.evaluate(() => window.releaseHeld?.())
  }
  phase = prefix + 'unknown'
  await review.waitFor()
  await editor(page).blur()
  await delivery.getByRole('status', { name: '发送结果待核对', exact: true }).waitFor()
  await delay(2400)
  assert.equal(await entry(page), from.summary.entry)
  assert.ok(await send.isDisabled())
  assert.equal(await delivery.count(), 1)
  await journal(ctx, op, text, count)
  report.checks.push(phase)

  const lookup = api + '/targets/east/operations/' + op.operationId
  async function readback(action, state = 'unknown') {
    const [res] = await Promise.all([
      page.waitForResponse(
        (r) => r.url() === ctx.origin + lookup && r.request().method() === 'GET' && r.ok(),
      ),
      action(),
    ])
    const data = await res.json()
    assert.equal(data.operationId, op.operationId)
    assert.equal(data.state, state)
  }
  for (const [step, build] of [
    ['switch-lookup', to],
    ['return-lookup', from],
  ]) {
    phase = prefix + step
    if (build === from) await assetServer.switchBuild(from.dist)
    const mark = reads.length
    controls.liveSelection = null
    await readback(() => page.reload())
    await sameScope(ctx, build)
    await review.waitFor()
    assert.ok(reads.slice(mark).includes(lookup))
    assert.equal(await editor(page).inputValue(), '')
    assert.equal(await page.getByText(text, { exact: true }).count(), 0)
    await journal(ctx, op, text, count)
    await preference(ctx, personal, 'system', 84)
    report.checks.push(phase)
  }

  phase = prefix + 'identity-lock'
  controls.secondAccount = true
  await assetServer.switchBuild(to.dist)
  const mark = reads.length
  await page.reload()
  const enter = button(page, '重新进入工作台')
  await enter.waitFor()
  await page.getByRole('heading', { name: '登录已变更', exact: true }).waitFor()
  assert.equal(await entry(page), to.summary.entry)
  assert.equal(await page.locator('.workspace').count(), 0)
  assert.equal(await review.count(), 0)
  assert.ok(!reads.slice(mark).includes(lookup))
  report.checks.push(phase)
  phase = prefix + 'identity-isolation'
  const otherStart = reads.length
  await enter.click()
  await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
  const second = await page.evaluate(() => history.state)
  assert.equal(second.rcDevice, 'other-device')
  assert.ok(!second.codexRcOpenSession)
  const isolated = await page.evaluate(({ appearanceKey, journalKey }) => {
    const { theme, chatWidth, width } = JSON.parse(localStorage.getItem(appearanceKey))
    const pending = JSON.parse(sessionStorage.getItem(journalKey) ?? '[]')
    return { theme, chatWidth, width, pending }
  }, storage('other'))
  assert.deepEqual(isolated, { theme: 'dark', chatWidth: 90, width: 348, pending: [] })
  assert.ok(!reads.slice(otherStart).some((path) => path.startsWith(api + '/targets/east/')))
  assert.equal(await page.getByText(text, { exact: true }).count(), 0)
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
  assert.equal(await page.locator('.thread-entry').count(), 0)
  assert.equal(await review.count(), 0)
  assert.ok(!reads.slice(mark).includes(lookup))
  await journal(ctx, op, text, count)
  report.checks.push(phase)

  phase = prefix + 'identity-return'
  controls.secondAccount = false
  await assetServer.switchBuild(from.dist)
  await page.reload()
  await enter.waitFor()
  const start = reads.length
  controls.liveSelection = null
  await readback(() => enter.click())
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await sameScope(ctx, from)
  await review.waitFor()
  assert.ok(reads.slice(start).includes(lookup))
  await journal(ctx, op, text, count)
  await preference(ctx, personal, 'system', 84)
  report.checks.push(phase)
  phase = prefix + 'confirmed'
  await readback(() => {
    op.state = 'confirmed'
  }, 'confirmed')
  await review.waitFor({ state: 'detached' })
  await page.waitForFunction(
    (key) => JSON.parse(sessionStorage.getItem(key) ?? '[]').length === 0,
    journalKey,
  )
  assert.equal(op.reviewed, false)
  sideEffects(ctx, count, 2)
  report.checks.push(phase)
}

// Discard the delivered logout and verification replies. Confirm the
// original lock survives both directions before allowing a GET to finish.
async function logoutLock(ctx, old, next) {
  const { page, assetServer, api, reads } = ctx
  phase = 'logout-lock'
  const key = 'codex-rc.logout.v1.central'
  function loseReplies(key) {
    const original = window.fetch
    window.lostReplies = []
    window.fetch = async function (input, init) {
      const response = await original.call(window, input, init)
      if (
        !window.onlineAgain &&
        sessionStorage.getItem(key) &&
        /\/auth\/(logout|session)$/.test(response.url)
      ) {
        window.lostReplies.push([init?.method, response.status])
        throw new TypeError('Synthetic reply lost')
      }
      return response
    }
  }
  await page.addInitScript(loseReplies, key)
  await page.evaluate(loseReplies, key)
  if (narrow) {
    await ctx.showSessionList()
    await button(page, '展开导航侧栏').click()
  }
  await page.getByRole('button', { name: /用户账户菜单$/ }).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  for (const build of [null, next, old]) {
    if (build) {
      await assetServer.switchBuild(build.dist)
      await page.reload()
    }
    await page.getByText('退出结果未确认，请恢复连接后核对。', { exact: true }).waitFor()
    assert.equal(await entry(page), (build ?? old).summary.entry)
    // Count normal session reads only. Deployment negotiation also uses
    // /auth/session?capabilities=browser-login when a document starts.
    assert.deepEqual(
      await page.evaluate(() => window.lostReplies),
      build
        ? [['GET', 200]]
        : [
            ['POST', 200],
            ['GET', 200],
          ],
    )
    assert.equal(await page.locator('.workspace').count(), 0)
    assert.deepEqual(await page.evaluate((k) => JSON.parse(sessionStorage.getItem(k)), key), {
      mode: 'central',
      device: 'fixture-device',
    })
  }
  report.checks.push(phase)
  phase = 'logout-confirmed'
  const start = reads.length
  const [verified] = await Promise.all([
    page.waitForResponse(
      (r) => r.url() === ctx.origin + api + '/auth/session' && r.request().method() === 'GET' && r.ok(),
    ),
    page.evaluate(() => {
      window.onlineAgain = true
      window.dispatchEvent(new Event('online'))
    }),
  ])
  assert.equal((await verified.json()).authenticated, false)
  await page.getByRole('heading', { name: '登录工作台' }).waitFor()
  assert.ok(reads.slice(start).includes(api + '/auth/session'))
  assert.equal(await page.evaluate((k) => sessionStorage.getItem(k), key), null)
  sideEffects(ctx, 2, 2, 1)
  report.checks.push(phase)
}

async function run(root) {
  assert.ok(previous && current && (!option || narrow) && extra.length === 0)
  const old = await snapshot(previous, join(root, 'previous', 'dist'))
  const next = await snapshot(current, join(root, 'candidate', 'dist'))
  assert.notEqual(old.summary.entry, next.summary.entry)
  assert.notEqual(old.menu, next.menu)
  report.previous = old.summary
  report.candidate = next.summary
  const rollback = { ...old, dist: join(root, 'rollback', 'dist') }
  await cp(old.dist, rollback.dist, { recursive: true })
  await retainAssets(next.dist, rollback.dist, true)
  await retainAssets(old.dist, next.dist, true)
  report.checks.push(phase)
  phase = 'login'
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, origin, controls, sessionRow } = ctx
      page.setDefaultTimeout(12000)
      const foreign = []
      await page.context().route('**/*', (route) => {
        if (new URL(route.request().url()).origin === origin) return route.continue()
        foreign.push(route.request().method())
        return route.abort()
      })
      let navigations = 0
      page.on('request', (r) => {
        if (r.isNavigationRequest() && r.frame() === page.mainFrame()) navigations++
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx, { previousBuild: true })
      await page.waitForFunction(() => Boolean(navigator.serviceWorker?.controller))
      await sessionRow('项目 A').locator('.thread-row').click()
      await sameScope(ctx, old)
      sideEffects(ctx, 0, 0)
      report.checks.push(phase)
      const initial = navigations
      await draftSwitch(ctx, personal, old, next, 'upgrade', 'dark', 76, 1)
      assert.equal(navigations, initial + 1)
      await draftSwitch(ctx, personal, next, rollback, 'rollback', 'system', 84, 2)
      assert.equal(navigations, initial + 2)
      await outstanding(ctx, personal, rollback, next, 1)
      phase = 'candidate-start'
      await ctx.assetServer.switchBuild(next.dist)
      controls.liveSelection = null
      await page.reload()
      await sameScope(ctx, next)
      await preference(ctx, personal, 'system', 84)
      sideEffects(ctx, 1, 2)
      await outstanding(ctx, personal, next, rollback, 2)
      const ids = ctx.commandWrites.map(({ body }) => body.operationId)
      assert.equal(new Set(ids).size, 2)
      await logoutLock(ctx, next, rollback)
      assert.deepEqual(foreign, [])
      report.writes = {
        messages: ctx.commandWrites.length,
        distinctOperationIds: new Set(ids).size,
        preferences: personal.revision,
        logouts: ctx.writes.filter((path) => path.endsWith('/auth/logout')).length,
      }
    },
    { assets: old.dist, serviceWorkers: true, viewport, hasTouch: narrow, personal },
  )
}

const root = await mkdtemp(join(tmpdir(), 'codex-rc-switch-'))
try {
  await run(root)
  console.log(JSON.stringify({ ...report, passed: true }))
} catch (error) {
  console.error(
    JSON.stringify({
      ...report,
      passed: false,
      phase,
      kind: error.name,
      frames: error.stack?.match(/build_switch\.mjs:\d+:\d+/g),
    }),
  )
  process.exitCode = 1
} finally {
  await rm(root, { recursive: true, force: true })
}
