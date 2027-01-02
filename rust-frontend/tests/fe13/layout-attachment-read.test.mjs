import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

// Complete the synthetic file read as the browser delivers the real transcript
// resize. The observer still runs, and uncaught page errors remain failures.
function releaseAtResize() {
  const state = (window.readTrace = { events: [] })
  const record = (...args) => state.events.push([Date.now(), ...args])
  const original = File.prototype.arrayBuffer
  let release
  File.prototype.arrayBuffer = function () {
    if (this.name !== 'delayed.txt') return original.call(this)
    record('pending')
    return new Promise((resolve) => {
      release = () => {
        record('release')
        resolve(new Uint8Array([255]).buffer)
      }
    })
  }
  const Native = window.ResizeObserver
  window.ResizeObserver = class extends Native {
    constructor(callback) {
      super(function (entries, observer) {
        const result = callback.call(this, entries, observer)
        for (const entry of entries) {
          if (!entry.target.matches('.transcript')) continue
          record('transcript', entry.contentRect.height)
          const finish = release
          release = undefined
          finish?.()
        }
        return result
      })
    }
  }
  window.addEventListener('error', (e) =>
    record('error', /ResizeObserver/.test(e.message) ? 'resize' : 'other'),
  )
  new MutationObserver((records) => {
    for (const record of records)
      for (const [action, list] of [
        ['added', record.addedNodes],
        ['removed', record.removedNodes],
      ]) {
        for (const node of list)
          if (node.nodeType === 1 && node.matches('.attachment-error'))
            state.events.push([Date.now(), action])
      }
  }).observe(document, { childList: true, subtree: true })
}

for (const hasTouch of [false, true]) {
  test(
    'FE13.11 W16-073 a read completing during transcript resize cannot cause a loop on ' +
      (hasTouch ? 'touch' : 'desktop'),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page } = ctx
          page.setDefaultTimeout(10000)
          ctx.updateAttention(false, undefined, false)
          const activate = (el) => (hasTouch ? el.tap() : el.click())
          const errors = [],
            writes = []
          page.on('pageerror', (e) => errors.push(/ResizeObserver/.test(e.message) ? 'resize' : e.name))
          page.on('request', (r) => {
            if (/\/(project-files|messages)$/.test(new URL(r.url()).pathname)) writes.push(r.method())
          })
          await page.addInitScript(releaseAtResize)
          await loginWorkspace(ctx)
          await activate(ctx.sessionRow('项目 A').locator('.thread-row'))
          const editor = page.getByLabel('会话消息输入', { exact: true })
          await editor.fill('保留草稿')
          const error = page.locator('.attachment-error')
          async function attach(name) {
            const [picker] = await Promise.all([
              page.waitForEvent('filechooser'),
              activate(page.getByRole('button', { name: '添加附件', exact: true })),
            ])
            await picker.setFiles({ name, mimeType: 'text/plain', buffer: Buffer.from([255]) })
          }
          try {
            await attach('first.pdf')
            await error.waitFor()
            await attach('delayed.txt')
            await page.waitForFunction(() => window.readTrace.events.some((e) => e[1] === 'pending'))
            // The first resize can predate File.arrayBuffer. A viewport change
            // in that ordering gives the pending read a fresh native delivery.
            if (!(await page.evaluate(() => window.readTrace.events.some((e) => e[1] === 'release')))) {
              const { width, height } = page.viewportSize()
              await page.setViewportSize({ width, height: height - 24 })
            }
            await page.waitForFunction(() => window.readTrace.events.some((e) => e[1] === 'release'))
            await error.waitFor()
            await page.evaluate(
              () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))),
            )
            assert.equal(await error.innerText(), '请选择 UTF-8 文本文件。')
            assert.equal(await editor.inputValue(), '保留草稿')
            assert.deepEqual(ctx.commandWrites, [])
            assert.deepEqual(writes, [])
            const events = await page.evaluate(() => window.readTrace.events)
            assert.equal(events.filter((e) => e[1] === 'release').length, 1)
            assert.deepEqual(
              events.filter((e) => e[1] === 'error'),
              [],
            )
            assert.deepEqual(errors, [])
          } finally {
            console.log(
              JSON.stringify({
                engine,
                hasTouch,
                writes,
                errors,
                events: await page.evaluate(() => window.readTrace.events),
              }),
            )
          }
        },
        { hasTouch, viewport: hasTouch ? { width: 390, height: 844 } : { width: 1360, height: 840 } },
      ),
  )
}
