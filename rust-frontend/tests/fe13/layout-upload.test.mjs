import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const frames = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const image = {
  name: 'preview.png',
  mimeType: 'image/png',
  buffer: Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
    'base64',
  ),
}
const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from([1, 2, 3]) })

// Do not read geometry in an observer callback. It is the exact reflow under
// investigation, and measuring it there can itself generate the WebKit error.
function traceEditor() {
  const events = (window.uploadTrace = [])
  const event = (...values) => events.push([Date.now(), ...values])
  const editor = '.composer-editor textarea'
  for (const type of ['focusin', 'focusout'])
    document.addEventListener(type, (e) => event(type, e.target.tagName), true)
  for (const type of ['resize', 'scroll'])
    visualViewport.addEventListener(type, () =>
      event(type, visualViewport.width, visualViewport.height, visualViewport.offsetTop),
    )
  window.addEventListener('error', (e) =>
    event('error', /ResizeObserver/i.test(e.message) ? 'resize' : 'other'),
  )
  const selectors = [editor, '.attachment-preview', '.project-upload-progress']
  new MutationObserver((records) => {
    for (const record of records) {
      for (const [action, nodes] of [
        ['mount', record.addedNodes],
        ['remove', record.removedNodes],
      ]) {
        for (const node of nodes) {
          if (node.nodeType !== 1) continue
          for (const key of selectors) if (node.matches(key) || node.querySelector(key)) event(action, key)
        }
      }
    }
  }).observe(document, { childList: true, subtree: true })
  let id = 0
  const observing = new WeakMap()
  const Observer = window.ResizeObserver
  window.ResizeObserver = class extends Observer {
    constructor(callback) {
      super(function (entries, observer) {
        for (const { target, contentRect } of entries)
          if (target.matches(editor)) {
            event('box', observing.get(observer), contentRect.width, contentRect.height, target.isConnected)
          }
        return callback.call(this, entries, observer)
      })
    }
    observe(el, ...options) {
      if (el.matches(editor)) {
        observing.set(this, ++id)
        event('observe', id)
      }
      return super.observe(el, ...options)
    }
    disconnect() {
      if (observing.has(this)) {
        event('disconnect', observing.get(this))
        observing.delete(this)
      }
      return super.disconnect()
    }
  }
}

async function upload(ctx, hasTouch) {
  const { page, commandWrites } = ctx
  page.setDefaultTimeout(10000)
  ctx.updateAttention(false, undefined, false)
  const activate = (el) => (hasTouch ? el.tap() : el.click())
  async function choose(name) {
    const [picker] = await Promise.all([page.waitForEvent('filechooser'), activate(button(page, name))])
    return picker
  }
  const network = [],
    errors = []
  const routeOf = (url) =>
    new URL(url).pathname.match(/\/(project-files|messages|transcript|AttachmentPreview-[^/]+\.js)$/)?.[1]
  for (const event of ['request', 'response'])
    page.on(event, (item) => {
      const route = routeOf(item.url())
      if (route)
        network.push([
          Date.now(),
          event,
          route.startsWith('AttachmentPreview-') ? 'bundle' : route,
          event === 'request' ? item.method() : item.status(),
        ])
    })
  page.on('pageerror', (e) => errors.push(/ResizeObserver/.test(e.message) ? 'resize' : e.name))
  await page.addInitScript(traceEditor)
  await loginWorkspace(ctx)
  await activate(ctx.sessionRow('项目 A').locator('.thread-row'))
  await page.locator('.attachment-upload-toggle:enabled').waitFor()
  const editor = page.getByRole('textbox', { name: '会话消息输入', exact: true })
  const draft = '上传结束保留草稿'
  const names = []
  const versions = []
  const projectDirectoryVersion = 'a'.repeat(64)
  const gate = Promise.withResolvers()
  const previewGate = Promise.withResolvers()
  const bundle = /\/assets\/AttachmentPreview-[^/]+\.js$/
  await page.route(bundle, async (route) => {
    await previewGate.promise
    await route.continue()
  })
  try {
    await editor.fill(draft)
    const picker = await choose('添加附件')
    await frames(page)
    const geometry = () =>
      editor.evaluate((el) => [
        document.querySelector('.transcript').clientHeight,
        el.clientWidth,
        el.clientHeight,
      ])
    const before = await geometry()
    const pending = page.waitForRequest(bundle)
    await picker.setFiles(image)
    await pending
    // Hold the first lazy preview across a paint. The editor must not briefly
    // disappear or switch to the attachment layout before its CSS is available.
    await frames(page)
    const status = page.getByRole('status').filter({ hasText: '正在处理附件…' })
    await status.waitFor()
    assert.deepEqual(await geometry(), before)
    assert.ok(await button(page, '添加附件').isDisabled())
    assert.ok(await button(page, '更多附件选项').isDisabled())
    assert.ok(
      await status.evaluate((el) => {
        const slot = el.closest('.attachment-split').getBoundingClientRect()
        const range = document.createRange()
        range.selectNodeContents(el)
        const text = range.getBoundingClientRect()
        return (
          text.width > 0 &&
          text.height > 0 &&
          text.top >= slot.top - 1 &&
          text.bottom <= slot.bottom + 1 &&
          text.left >= slot.left - 1 &&
          text.right <= slot.right + 1
        )
      }),
    )
    const waiting = {
      visible: await editor.isVisible(),
      attachmentLayout: await page.locator('.composer.has-attachments').count(),
    }
    previewGate.resolve()
    const preview = page.locator('.composer .attachment-preview')
    await preview.waitFor()
    await status.waitFor({ state: 'detached' })
    const [height, width, inputHeight] = await geometry()
    assert.ok(height < before[0])
    assert.deepEqual([width, inputHeight], before.slice(1))
    assert.equal(await editor.inputValue(), draft)
    assert.ok(await editor.isVisible())
    await activate(button(preview, '移除'))
    await preview.waitFor({ state: 'detached' })
    await frames(page)
    assert.deepEqual(await geometry(), before)
    await page.route('**/project-files?*', async (route) => {
      const headers = route.request().headers()
      const name = decodeURIComponent(headers['x-rc-file-name'])
      names.push(name)
      versions.push(headers['x-rc-project-directory-version'])
      await gate.promise
      await route.fulfill({ status: 201, json: { name, size: 3, projectDirectoryVersion } })
    })
    await activate(button(page, '更多附件选项'))
    const files = await choose('上传到工程目录')
    const arrival = page.waitForRequest('**/project-files?*')
    await files.setFiles([file('first.bin'), file('second.bin')])
    await arrival
    const progress = page.getByRole('progressbar', { name: '工程文件上传进度', exact: true })
    await progress.waitFor()
    await frames(page)
    assert.deepEqual(names, ['first.bin'])
    gate.resolve()
    await page.getByText('已上传到工程目录 2/2 · second.bin', { exact: true }).waitFor()
    await progress.waitFor({ state: 'detached' })
    assert.equal(await editor.inputValue(), draft)
    assert.deepEqual(names, ['first.bin', 'second.bin'])
    assert.deepEqual(versions, [projectDirectoryVersion, projectDirectoryVersion])
    assert.deepEqual(
      network.filter((e) => e[2] === 'project-files').map((e) => e[3]),
      ['POST', 201, 'POST', 201],
    )
    assert.deepEqual(
      network.filter((e) => e[2] === 'messages'),
      [],
    )
    assert.deepEqual(commandWrites, [])
    await page.setViewportSize({ width: 1360, height: 840 })
    await page.locator('.workspace:not(.mobile-layout)').waitFor()
    await page.getByRole('button', { name: /用户账户菜单$/ }).press('Enter')
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).press('Enter')
    await page.getByRole('heading', { name: '登录工作台', exact: true }).waitFor()
    await frames(page)
    const events = await page.evaluate(() => window.uploadTrace)
    const ids = (action) => events.filter((e) => e[1] === action).map((e) => e[2])
    assert.ok(ids('observe').length > 0)
    assert.deepEqual(ids('disconnect'), ids('observe'))
    for (const key of ['.attachment-preview', '.project-upload-progress', '.composer-editor textarea']) {
      assert.ok(ids('mount').includes(key) && ids('remove').includes(key))
    }
    assert.deepEqual(errors, [])
    assert.deepEqual(ids('error'), [])
    assert.deepEqual(waiting, { visible: true, attachmentLayout: 0 })
  } finally {
    previewGate.resolve()
    gate.resolve()
    console.log(
      JSON.stringify({
        engine,
        hasTouch,
        network,
        errors,
        writes: commandWrites.length,
        events: await page.evaluate(() => window.uploadTrace),
      }),
    )
  }
}

for (const hasTouch of [false, true]) {
  test(
    'FE13.11 preview, two upload receipts and editor teardown on ' + (hasTouch ? 'touch' : 'desktop'),
    () =>
      withWorkspaceFixture((ctx) => upload(ctx, hasTouch), {
        hasTouch,
        viewport: hasTouch ? { width: 390, height: 844 } : { width: 1360, height: 840 },
      }),
  )
}
