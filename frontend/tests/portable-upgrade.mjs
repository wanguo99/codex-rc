import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const [previous, candidate] = process.argv.slice(2)
assert.ok(previous && candidate, 'Expected the previous and staged candidate dist directories')
const report = JSON.parse(await readFile(join(candidate, 'portable-release.json'), 'utf8'))
const settingsChunk = [...report.retained, ...report.shared].find(({ name }) =>
  /^SettingsDialog-.*\.js$/.test(name),
)
assert.ok(settingsChunk, 'The candidate must retain the old lazy-loaded menu')
const asset = '/assets/' + settingsChunk.name
const hash = (value) => createHash('sha256').update(value).digest('hex')

// Use the previous release's actual deployment schema until the asset switch.
const previousSpec = JSON.parse(await readFile(join(previous, '../../docs/api-v2.json'), 'utf8'))
const oldMarker = 'mode' in previousSpec.components.schemas.DeploymentView.properties
let switched = false
await withWorkspaceFixture(
  async (context) => {
    const { page, assetServer, sessionRow, controls, versions, publish, commandWrites, interactionWrites } =
      context
    await loginWorkspace(context, { previousBuild: true })
    await page.waitForFunction(() => !!navigator.serviceWorker.controller)
    await sessionRow('项目 A').locator('.thread-row').click()
    const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
    await composer.fill('跨版本保留的未发送草稿')
    assert.ok(!assetServer.requests.some(({ path }) => path === asset))
    assert.equal(await page.evaluate(async (path) => Boolean(await caches.match(path)), asset), false)

    await assetServer.switchBuild(candidate)
    switched = true
    const socket = controls.eventSocket
    assert.ok(socket)
    await socket.close({ code: 1001 })
    const deadline = Date.now() + 12000
    while (controls.eventSocket === socket && Date.now() < deadline) await delay(50)
    assert.notEqual(controls.eventSocket, socket, 'The old browser must establish a new event connection')
    assert.equal(await composer.inputValue(), '跨版本保留的未发送草稿')

    await page.getByRole('button', { name: '系统设置', exact: true }).click()
    const menu = page.getByRole('dialog', { name: '系统设置', exact: true })
    await menu.waitFor()
    assert.equal(hash(await readFile(join(previous, 'assets', settingsChunk.name))), settingsChunk.sha256)
    await menu.getByRole('tab', { selected: true }).waitFor()
    const served = assetServer.requests.find(({ path }) => path === asset)
    assert.equal(served?.contentType, 'application/javascript')
    assert.ok(['gzip', 'br'].includes(served?.encoding))
    const bytes = await page.evaluate(
      async (path) => Array.from(new Uint8Array(await (await fetch(path)).arrayBuffer())),
      asset,
    )
    assert.equal(hash(Buffer.from(bytes)), settingsChunk.sha256)
    await menu.getByRole('button', { name: '关闭设置' }).click()

    const preferencesRead = page.waitForResponse(
      (response) => response.url().endsWith('/targets/east/preferences') && response.ok(),
    )
    versions.east = { epoch: 'fixture-after-upgrade', revision: 1 }
    publish()
    await preferencesRead
    await sessionRow('项目 A').locator('.thread-row').click()
    await composer.waitFor()
    assert.equal(await composer.inputValue(), '')
    await page.getByRole('button', { name: '恢复上次草稿', exact: true }).click()
    await page.waitForFunction(
      () => document.querySelector('textarea[aria-label="会话消息输入"]').value === '跨版本保留的未发送草稿',
    )
    assert.equal(commandWrites.length, 0)
    assert.equal(interactionWrites.length, 0)

    const fresh = await page.context().newPage()
    try {
      await fresh.goto(assetServer.origin, { waitUntil: 'domcontentloaded' })
      assert.equal(await fresh.locator('meta[name=codex-rc-build]').getAttribute('content'), report.commit)
      await fresh.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
      const worker = await fresh.evaluate(async () => (await navigator.serviceWorker.ready).scope)
      assert.equal(worker, assetServer.origin + '/')
    } finally {
      await fresh.close()
    }
  },
  {
    assets: previous,
    serviceWorkers: true,
    deployment: () => (!switched && oldMarker ? { mode: 'central', apiVersion: 2 } : undefined),
  },
)
console.log('PASS immutable lazy asset, Service Worker, reconnect, scoped draft and new-version tab')
