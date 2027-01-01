// Measure the same browser journey against each production build. Official
// bundle budgets still run separately and use each build's dependency graph.
import assert from 'node:assert/strict'
import { stat } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const builds = [
  ...process.argv.slice(2).map((path) => resolve(path)),
  fileURLToPath(new URL('../dist', import.meta.url)),
]

async function payload(root, requests) {
  let bytes = 0
  const files = []
  const encodings = {}
  for (const { path, encoding } of requests) {
    if (path !== '/' && !/\.(js|css)$/.test(path)) continue
    const file = path === '/' ? 'index.html' : path.slice(1)
    const suffix = { br: '.br', gzip: '.gz', '': '' }[encoding]
    assert.notEqual(suffix, undefined)
    const size = (await stat(join(root, file + suffix))).size
    bytes += size
    const codec = encoding || 'identity'
    encodings[codec] = (encodings[codec] ?? 0) + 1
    files.push(file)
  }
  return { bytes, encodings, files }
}

for (const [index, assets] of builds.entries()) {
  for (const mobile of [false, true]) {
    const viewport = mobile ? { width: 390, height: 844 } : { width: 1360, height: 840 }
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, assetServer, origin } = ctx
        const failed = []
        let boundary
        page.on('requestfailed', (r) => {
          if (r.url().startsWith(origin + '/assets/')) failed.push(r.resourceType())
        })
        page.on('request', (r) => {
          if (r.url() === origin + '/api/v2/auth/login' && r.method() === 'POST') {
            assert.equal(boundary, undefined)
            boundary = assetServer.requests.length
          }
        })
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const selected = ctx.sessionRow('项目 A').locator('.thread-row')
        if (mobile) await selected.tap()
        else await selected.click()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await page.locator('.attach-button:enabled').waitFor()
        assert.ok(boundary > 0)
        const requests = assetServer.requests.slice()
        const login = await payload(assets, requests.slice(0, boundary))
        const workspace = await payload(assets, requests.slice(boundary))
        assert.ok(login.files.includes('index.html'))
        assert.ok(login.files.some((path) => path.includes('/RcApp-')))
        assert.ok(!login.files.some((path) => path.includes('/SessionWorkspace-')))
        assert.ok(workspace.files.some((path) => path.includes('/SessionWorkspace-')))
        for (const path of [...login.files, ...workspace.files])
          assert.doesNotMatch(path, /\/(TaskProgress|SshTerminal)-/)
        assert.deepEqual(failed, [])
        assert.deepEqual(ctx.commandWrites, [])
        console.log(
          JSON.stringify({ engine, index, viewport, login, workspace, total: login.bytes + workspace.bytes }),
        )
      },
      { assets, viewport, hasTouch: mobile },
    )
  }
}
