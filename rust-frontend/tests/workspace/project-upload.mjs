import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

async function open(ctx) {
  const { page } = ctx
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await page.locator('.attachment-upload-toggle:enabled').waitFor()
  const editor = page.getByLabel('会话消息输入')
  await editor.fill('未发送的草稿')
  return editor
}

async function choose(page) {
  await page.getByLabel('更多附件选项').click()
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '上传到工程目录' }).click(),
  ])
  return picker
}

const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from([1, 2, 3]) })
const originalVersion = 'a'.repeat(64)
const nextVersion = 'b'.repeat(64)

function uploadReceipt(route, name, projectDirectoryVersion = originalVersion, headers) {
  assert.equal(route.request().headers()['x-rc-project-directory-version'], projectDirectoryVersion)
  return route.fulfill({ status: 201, headers, json: { name, size: 3, projectDirectoryVersion } })
}

async function changeDirectory(ctx, cwd, projectDirectoryVersion = originalVersion) {
  const { page, controls, versions } = ctx
  controls.controlStatusOverride = { cwd, projectDirectoryVersion }
  const control = new URL(ctx.api + '/targets/east/threads/shared/control', ctx.origin).href
  const epoch = versions.east.epoch
  // A control read for the original directory may already be in flight.
  const check = page.waitForResponse(async (response) => {
    if (response.url() !== control || response.request().method() !== 'GET' || !response.ok()) return false
    const data = await response.json()
    return (
      data.targetId === 'east' &&
      data.epoch === epoch &&
      data.thread?.id === 'shared' &&
      data.thread.cwd === cwd &&
      data.projectDirectoryVersion === projectDirectoryVersion
    )
  })
  versions.east.revision++
  ctx.publish()
  await check
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  )
}

test('W16-160,162,179: direct file selection cannot cross a work-directory update', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, commandWrites } = ctx
    let uploads = 0
    await page.route('**/project-files?*', (route) => {
      uploads++
      return route.abort()
    })
    const editor = await open(ctx)
    const picker = await choose(page)
    await changeDirectory(ctx, '/fixture/changed')
    await picker.setFiles(file('original.bin'))
    await page.getByText(/工作目录已变化，请重新选择/).waitFor()
    assert.equal(uploads, 0)
    assert.equal(await editor.inputValue(), '未发送的草稿')
    assert.deepEqual(commandWrites, [])
  }))

test('INT-055 a version change at the same path requires a fresh project file choice', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a, commandWrites } = ctx
    const uploads = []
    await page.route('**/project-files?*', (route) => {
      const name = route.request().headers()['x-rc-file-name']
      uploads.push(name)
      return uploadReceipt(route, name, nextVersion)
    })
    const editor = await open(ctx)
    const picker = await choose(page)
    await changeDirectory(ctx, a.cwd, nextVersion)
    await picker.setFiles(file('stale.bin'))
    await page.getByText(/工作目录已变化，请重新选择/).waitFor()
    assert.deepEqual(uploads, [])
    await (await choose(page)).setFiles(file('fresh.bin'))
    await page.getByText('已上传到工程目录 · fresh.bin', { exact: true }).waitFor()
    assert.deepEqual(uploads, ['fresh.bin'])
    assert.equal(await editor.inputValue(), '未发送的草稿')
    assert.deepEqual(commandWrites, [])
  }))

test('INT-054 returning to the original directory version cannot revive an overflow offer', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a, commandWrites } = ctx
    const editor = await open(ctx)
    const uploads = []
    page.on('request', (request) => {
      if (request.url().includes('/project-files?')) uploads.push(request.method())
    })
    const picker = page.waitForEvent('filechooser')
    await page.getByRole('button', { name: '添加附件', exact: true }).click()
    await (
      await picker
    ).setFiles([
      { name: 'inline.txt', mimeType: 'text/plain', buffer: Buffer.from('ok') },
      { name: 'excess.txt', mimeType: 'text/plain', buffer: Buffer.alloc(1024 * 1024, 97) },
    ])
    const offer = page.getByRole('dialog', { name: '附件超限' })
    const confirm = offer.getByRole('button', { name: '上传原文件' })
    await confirm.and(page.locator(':enabled')).waitFor()
    await changeDirectory(ctx, a.cwd, nextVersion)
    await confirm.and(page.locator(':disabled')).waitFor()
    await changeDirectory(ctx, a.cwd, originalVersion)
    assert.ok(await confirm.isDisabled())
    assert.equal(await offer.locator('code').innerText(), a.cwd)
    await offer.getByRole('button', { name: '取消' }).click()
    await page.locator('.attached-file').getByText('inline.txt').waitFor()
    assert.equal(await editor.inputValue(), '未发送的草稿')
    assert.deepEqual([uploads, commandWrites], [[], []])
  }))

test('INT-055 a delayed clipboard read cannot offer to upload into a newer directory', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a, commandWrites } = ctx
    const editor = await open(ctx)
    const uploads = []
    page.on('request', (request) => {
      if (request.url().includes('/project-files?')) uploads.push(request.method())
    })
    await page.evaluate(() => {
      const clipboard = Promise.withResolvers()
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          read() {
            window.finishPaste = () =>
              clipboard.resolve(
                ['inline.txt', 'excess.txt'].map((name, index) => ({
                  types: ['text/plain'],
                  getType: async () =>
                    new File(['a'.repeat(index ? 1024 * 1024 : 2)], name, { type: 'text/plain' }),
                })),
              )
            return clipboard.promise
          },
        },
      })
    })
    await page.locator('.paste-button').click()
    await page.waitForFunction(() => !!window.finishPaste)
    await changeDirectory(ctx, a.cwd, nextVersion)
    await page.evaluate(() => window.finishPaste())
    const offer = page.getByRole('dialog', { name: '附件超限' })
    await offer
      .getByRole('alert')
      .filter({ hasText: /工作目录已变化/ })
      .waitFor()
    assert.ok(await offer.getByRole('button', { name: '上传原文件' }).isDisabled())
    await offer.getByRole('button', { name: '取消' }).click()
    await page.locator('.attached-file').getByText('inline.txt').waitFor()
    assert.equal(await editor.inputValue(), '未发送的草稿')
    assert.deepEqual([uploads, commandWrites], [[], []])
  }))

test('W16-186,189,202: stub upload receipts cannot confirm a file or advance the batch', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      const uploads = []
      await page.route('**/project-files?*', async (route) => {
        const name = decodeURIComponent(route.request().headers()['x-rc-file-name'])
        uploads.push(name)
        await uploadReceipt(route, name, originalVersion, { 'X-RC-Stub': 'true' })
      })
      const editor = await open(ctx)
      const picker = await choose(page)
      await picker.setFiles([file('first.bin'), file('second.bin')])
      await page.getByText(/已完成 0\/2.*first.bin.*暂不支持/).waitFor()
      assert.equal(await page.locator('.project-upload-progress').count(), 0)
      assert.deepEqual(uploads, ['first.bin'])
      assert.equal(await editor.inputValue(), '未发送的草稿')
      assert.deepEqual(commandWrites, [])
    },
    { hasTouch: true, viewport: { width: 375, height: 812 } },
  ))

async function holdPreview(page) {
  const gate = Promise.withResolvers()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.name))
  const bundle = /\/assets\/AttachmentPreview-[^/]+\.js$/
  const pending = page.waitForRequest(bundle)
  await page.route(bundle, async (route) => {
    await gate.promise
    await route.continue()
  })
  async function release() {
    const loaded = page.waitForResponse(bundle)
    gate.resolve()
    const response = await loaded
    assert.ok(response.ok())
    await response.finished()
  }
  return { pending, release, errors }
}

test('W16-005,083,086: a delayed preview keeps the narrow editor visible until the files mount', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      const { pending, release, errors } = await holdPreview(page)
      const editor = await open(ctx)
      const composer = page.locator('.chat .composer')
      const layout = () => composer.evaluate((el) => getComputedStyle(el).display)
      const initial = await layout()
      const preview = composer.locator('.attachment-preview')
      const name = 'held.txt'
      try {
        const [picker] = await Promise.all([
          page.waitForEvent('filechooser'),
          page.getByRole('button', { name: '添加附件', exact: true }).tap(),
        ])
        const png = Buffer.from(
          'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
          'base64',
        )
        await picker.setFiles([
          { name: 'held.png', mimeType: 'image/png', buffer: png },
          { name, mimeType: 'text/plain', buffer: Buffer.from('text') },
        ])
        await pending
        assert.equal(await composer.locator('.attachment-preview,.attached-files').count(), 0)
        assert.equal(await page.locator('.composer.has-attachments').count(), 0)
        assert.ok(await page.getByText('正在处理附件…', { exact: true }).isVisible())
        assert.ok(await composer.locator('button.send').isDisabled())
        assert.equal(await layout(), initial)
        assert.ok(await editor.isVisible())
      } finally {
        await release()
      }
      await preview.waitFor()
      const removeFile = page.getByRole('button', { name: '移除文件 ' + name, exact: true })
      await removeFile.waitFor()
      assert.equal(await layout(), 'flex')
      await preview.getByRole('button', { name: '移除', exact: true }).tap()
      assert.equal(await preview.count(), 0)
      assert.ok(await removeFile.isVisible())
      await removeFile.tap()
      await page.locator('.chat .composer.has-attachments').waitFor({ state: 'detached' })
      assert.equal(await layout(), initial)
      assert.equal(await editor.inputValue(), '未发送的草稿')
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(errors, [])
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  ))

test('W16-012: dismiss a pending preview by changing the selected thread', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      const input = await open(ctx)
      const { pending, release, errors } = await holdPreview(page)
      async function select(name) {
        await ctx.showSessionList()
        await ctx.sessionRow(name).locator('.thread-row').click()
        await page.locator('.chat-heading').getByText(name, { exact: true }).waitFor()
      }
      try {
        const [picker] = await Promise.all([
          page.waitForEvent('filechooser'),
          page.getByRole('button', { name: '添加附件', exact: true }).click(),
        ])
        await picker.setFiles([{ name: 'expired.txt', mimeType: 'text/plain', buffer: Buffer.from('old') }])
        await pending
        await select('辅助项目')
        assert.equal(await input.inputValue(), '')
        await select('项目 A')
      } finally {
        await release()
      }
      await page.evaluate(
        () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
      )
      assert.equal(await page.locator('.chat .attached-file').count(), 0)
      assert.equal(await input.inputValue(), '未发送的草稿')
      assert.ok(await page.locator('.composer button.send').isEnabled())
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(errors, [])
    },
    { holdVersions: () => true },
  ))

test('W16-154/162 W08-032 a different control configuration suspends editing until the catalog catches up', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, targets, sessionRow, commandWrites } = ctx
      page.setDefaultTimeout(9000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const target = targets.find((row) => row.id === 'east')
      const revision = target.configRevision + 1
      const items = targets.map((row) => (row === target ? { ...row, configRevision: revision } : row))
      const release = Promise.withResolvers()
      let checks = 0,
        controls = 0,
        identity = 0,
        uploads = 0
      page.on('request', (r) => {
        if (r.url().endsWith('/auth/session')) identity++
        if (r.url().endsWith('/east/threads/shared/control')) controls++
        if (r.url().includes('/project-files?')) uploads++
      })
      await page.route('**/api/v2/targets', async (route) => {
        if (++checks > 1) await release.promise
        return route.fulfill({ json: { items } })
      })
      const rechecking = page.waitForRequest((r) => checks === 1 && r.url().endsWith('/api/v2/targets'))
      const editor = page.getByLabel('会话消息输入', { exact: true })
      const toggle = page.getByLabel('更多附件选项')
      const attachment = page.getByRole('button', { name: '添加附件' })
      try {
        await sessionRow('项目 A').locator('.thread-row').click()
        await rechecking
        assert.equal(
          await page.evaluate(() => history.state.codexRcOpenSession.revision),
          target.configRevision,
        )
        for (const control of [
          editor,
          toggle,
          attachment,
          page.locator('.paste-button'),
          page.locator('button.send'),
        ])
          assert.equal(await control.isDisabled(), true)
        await editor.evaluate((el) => {
          const files = [new File(['fixture'], 'blocked.txt', { type: 'text/plain' })]
          for (const type of ['dragover', 'drop', 'paste']) {
            const event = new Event(type, { cancelable: true, bubbles: true })
            Object.defineProperty(event, type === 'paste' ? 'clipboardData' : 'dataTransfer', {
              value: { files },
            })
            el.dispatchEvent(event)
          }
        })
        await page.waitForTimeout(550) // Two scheduler intervals cannot start another mismatch check.
        assert.deepEqual([checks, controls, identity, uploads], [2, 1, 0, 0])
        assert.equal(await editor.inputValue(), '')
        assert.equal(await page.locator('.attached-file').count(), 0)
      } finally {
        release.resolve()
      }
      await page.waitForFunction((value) => history.state?.codexRcOpenSession?.revision === value, revision)
      await attachment.and(page.locator(':enabled')).waitFor()
      assert.equal(await toggle.isEnabled(), true)
      await editor.fill('新配置下的草稿')
      await page.locator('button.send:enabled').waitFor()
      assert.equal(await editor.inputValue(), '新配置下的草稿')
      assert.equal(await page.locator('.attached-file').count(), 0)
      assert.deepEqual([uploads, commandWrites], [0, []])
    },
    { holdVersions: () => true },
  ))

test('W16-154 a pending control allows a new draft and an authorized upload does not require message permission', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const hold = Promise.withResolvers()
    const pattern = '**/targets/east/threads/shared/control'
    await page.route(pattern, async (route) => {
      await hold.promise
      return route.fallback()
    })
    controls.controlStatusOverride = { needsAttention: true, blockingAttention: true, pendingCount: 1 }
    const checking = page.waitForRequest(pattern)
    const editor = page.getByLabel('会话消息输入', { exact: true })
    try {
      await sessionRow('项目 A').locator('.thread-row').click()
      await checking
      await editor.fill('仍可输入文字')
      assert.ok(await page.getByLabel('更多附件选项').isDisabled())
    } finally {
      hold.resolve()
    }
    await page.locator('.attachment-upload-toggle:enabled').waitFor()
    assert.equal(await editor.inputValue(), '仍可输入文字')
    assert.ok(await page.locator('button.send').isDisabled())
    assert.ok(await page.locator('.attach-button').isDisabled())
    const uploads = []
    await page.route('**/project-files?*', (route) => {
      uploads.push(route.request().method())
      return uploadReceipt(route, 'ready.bin')
    })
    await (await choose(page)).setFiles(file('ready.bin'))
    await page.getByText('已上传到工程目录 · ready.bin', { exact: true }).waitFor()
    assert.deepEqual([uploads, ctx.commandWrites], [['POST'], []])
  }))

for (const [change, action] of [
  ['configuration', 'text'],
  ['account', 'file'],
  ['configuration', 'cut'],
]) {
  test(
    'W15-209/211 W16-012 a delayed ' +
      action +
      ' clipboard operation cannot cross the ' +
      change +
      ' replacement',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, versions, targets, preferences } = ctx
        const editor = await open(ctx)
        const draft = action === 'cut' ? '重复的草稿' : ''
        await editor.fill(draft)
        await page.evaluate((kind) => {
          const hold = () =>
            new Promise((resolve) => {
              window.completeClipboard = () =>
                resolve(
                  kind === 'file'
                    ? [
                        {
                          types: ['text/plain'],
                          getType: async () => new File(['fixture'], 'late.txt', { type: 'text/plain' }),
                        },
                      ]
                    : '旧配置下的粘贴',
                )
            })
          Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: kind === 'file' ? { read: hold } : { readText: hold, writeText: hold },
          })
        }, action)
        const button = page.locator(action === 'cut' ? '.cut-button' : '.paste-button')
        await button.click()
        await page.waitForFunction(() => !!window.completeClipboard)
        const target = targets.find((row) => row.id === 'east')
        if (change === 'account') {
          preferences.east.scope = 'c'.repeat(64)
          versions.east.preferencesRevision = 1
        } else target.configRevision++
        versions.east.revision++
        // Refresh the catalog promptly with a peer rollover in this frame. East keeps the same epoch.
        versions.west.epoch = 'new-west'
        ctx.publish()
        await page.waitForFunction(
          ({ revision, account }) => {
            const saved = history.state?.codexRcOpenSession
            return saved?.account === account && saved.revision === revision
          },
          { revision: target.configRevision, account: preferences.east.scope },
        )
        await page.locator('.attach-button:enabled').waitFor()
        await editor.fill(draft)
        await page.evaluate(async () => {
          window.completeClipboard()
          await new Promise(requestAnimationFrame)
        })
        await page.getByText('正在处理附件…', { exact: true }).waitFor({ state: 'detached' })
        assert.equal(await button.getAttribute('aria-busy'), 'false')
        assert.equal(await editor.inputValue(), draft)
        assert.equal(await page.locator('.attached-file').count(), 0)
        assert.deepEqual(ctx.commandWrites, [])
      }),
  )
}

test('W08-032 a stale control cannot discard input on a peer with the same thread ID', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, targets, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      let reads = 0
      await page.route('**/api/v2/targets', (route) => {
        if (++reads !== 1) return route.fallback()
        const items = targets.map((t) =>
          t.id === 'east' ? { ...t, configRevision: t.configRevision + 1 } : t,
        )
        return route.fulfill({ json: { items } })
      })
      // A resolved response may still be delivered after the signal is aborted.
      await page.evaluate(() => {
        const fetch = window.fetch
        window.fetch = async (url, options) => {
          if (!String(url).endsWith('/east/threads/shared/control')) return fetch(url, options)
          window.fetch = fetch
          const response = await fetch(url, options)
          await new Promise((resolve) => {
            window.releaseControl = resolve
          })
          return response
        }
      })
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.waitForFunction(() => !!window.releaseControl)
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.locator('.attachment-upload-toggle:enabled').waitFor()
      const editor = page.getByLabel('会话消息输入', { exact: true })
      await editor.fill('另一目标仍在编辑')
      await page.evaluate(() => window.releaseControl())
      await page.waitForTimeout(550)
      assert.equal(await editor.inputValue(), '另一目标仍在编辑')
      assert.equal(await editor.isEnabled(), true)
      assert.equal(await page.getByLabel('更多附件选项').isEnabled(), true)
      assert.deepEqual([reads, ctx.commandWrites], [2, []])
    },
    { holdVersions: () => true },
  ))

for (const waiting of [false, true])
  test('W16-154/162/180 catalog replacement invalidates prior control, checking=' + waiting, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, targets, versions, preferences, sessionRow, controls } = ctx
      page.setDefaultTimeout(7000)
      ctx.updateAttention(false, undefined, false)
      // Temporary native preferences have no account scope to rebind a transcript cache.
      preferences.east.scope = null
      preferences.east.writable = false
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const toggle = page.getByLabel('更多附件选项')
      await toggle.and(page.locator(':enabled')).waitFor()
      await controls.waitForLiveSelection('east', 'shared')
      const control = '**/targets/east/threads/shared/control'
      const directory = '**/targets/east/active-threads*'
      const old = Promise.withResolvers(),
        current = Promise.withResolvers()
      const uploads = []
      await page.route('**/project-files?*', (r) => {
        uploads.push(r.request().method())
        return r.abort()
      })
      try {
        if (waiting) {
          const checking = page.waitForRequest(control)
          await page.route(
            control,
            async (route) => {
              await old.promise
              await route.fallback()
            },
            { times: 1 },
          )
          versions.west.epoch = 'west-checking'
          ctx.publish()
          await checking
          assert.equal(await toggle.isEnabled(), true)
        }
        const picker = await choose(page)
        const target = targets.find((row) => row.id === 'east')
        const revision = target.configRevision + 1
        await page.route(directory, async (route) => {
          // A refresh that already read the old /targets must finish before
          // the queued replacement can run. Hold only the new directory.
          const replacing = await page.evaluate((value) => {
            if (history.state?.codexRcOpenSession?.revision !== value) return false
            window.heldReplacementDirectory = true
            return true
          }, revision)
          if (replacing) await current.promise
          await route.fallback()
        })
        target.configRevision = revision
        versions.west.epoch = 'west-after'
        ctx.publish()
        await page.waitForFunction(
          (value) => history.state?.codexRcOpenSession?.revision === value && window.heldReplacementDirectory,
          target.configRevision,
        )
        assert.equal(await toggle.isDisabled(), true)
        if (waiting) {
          const reply = page.waitForResponse(control)
          old.resolve()
          await (await reply).finished()
        }
        await picker.setFiles(file('old.bin'))
        await page.waitForTimeout(300)
        assert.equal(await toggle.isDisabled(), true)
        assert.deepEqual(uploads, [])
      } finally {
        old.resolve()
        current.resolve()
      }
      await toggle.and(page.locator(':enabled')).waitFor()
      assert.deepEqual([uploads, ctx.commandWrites], [[], []])
    }),
  )

for (const mode of ['draft', 'empty draft', 'empty directory'])
  test('W15-005/101 W16-195 catalog recovery preserves ' + mode, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, versions, sessionRow, controls } = ctx
      page.setDefaultTimeout(8000)
      const editor = await open(ctx)
      const empty = mode === 'empty draft'
      const outage = mode !== 'empty directory'
      const text = empty ? '仍可新建草稿' : '未发送的草稿'
      if (empty) await editor.fill('')
      await controls.waitForLiveSelection('east', 'shared')
      const pending = Promise.withResolvers()
      const uploads = []
      await page.route('**/project-files?*', async (route) => {
        const name = decodeURIComponent(route.request().headers()['x-rc-file-name'])
        uploads.push(name)
        await pending.promise
        return uploadReceipt(route, name)
      })
      const pattern = /\/targets\/east\/(active-threads|threads)(?:\?.*)?$/
      const failed = (route) =>
        outage
          ? route.fulfill({ status: 429, json: { detail: 'busy' } })
          : route.fulfill({
              json: {
                targetId: 'east',
                epoch: versions.east.epoch,
                threads: [],
                loadedIds: [],
                loadedComplete: true,
                nextCursor: null,
              },
            })
      const toggle = page.getByLabel('更多附件选项')
      try {
        if (mode === 'draft') {
          const sent = page.waitForRequest('**/project-files?*')
          await (await choose(page)).setFiles([file('first.bin'), file('second.bin')])
          await sent
        }
        await page.route(pattern, failed)
        versions.west.epoch = 'west-while-unavailable'
        ctx.publish()
        await sessionRow('项目 A').waitFor({ state: 'detached' })
        if (outage) {
          assert.equal(await toggle.isDisabled(), true)
          assert.equal(await page.locator('.attach-button').isDisabled(), true)
          if (empty) await editor.fill(text)
          else {
            await page.getByText(/已取消上传/).waitFor()
            assert.equal(await editor.isDisabled(), true)
          }
        } else assert.equal(await editor.inputValue(), text)
      } finally {
        pending.resolve()
        await page.unroute(pattern, failed)
      }
      versions.west.epoch = 'west-recovered'
      ctx.publish()
      await sessionRow('项目 A').waitFor()
      await toggle.and(page.locator(':enabled')).waitFor()
      await editor.and(page.locator(':enabled')).waitFor()
      assert.equal(await editor.inputValue(), text)
      assert.deepEqual(uploads, mode === 'draft' ? ['first.bin'] : [])
      assert.deepEqual(ctx.commandWrites, [])
    }),
  )

for (const project of [false, true]) {
  test(`W16-007/165: a late ${project ? 'project' : 'attachment'} picker cannot consume the new thread's choice`, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, commandWrites } = ctx
      page.setDefaultTimeout(5000)
      const uploads = []
      await page.route('**/project-files?*', (route) => {
        const name = decodeURIComponent(route.request().headers()['x-rc-file-name'])
        uploads.push(name)
        return uploadReceipt(route, name)
      })
      const pick = async () => {
        if (project) return choose(page)
        const [result] = await Promise.all([
          page.waitForEvent('filechooser'),
          page.getByRole('button', { name: '添加附件', exact: true }).click(),
        ])
        return result
      }
      await open(ctx)
      const old = await pick()
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      const current = await pick()
      const sample = (name) => ({ name, mimeType: 'text/plain', buffer: Buffer.from('doc') })
      // Deliver a delayed change after the second picker opens. Dispatch on
      // the original element even if the new editor has already replaced it.
      await old.element().evaluate((input) => {
        const files = new DataTransfer()
        files.items.add(new File(['old'], 'previous.txt', { type: 'text/plain' }))
        input.files = files.files
        input.dispatchEvent(new Event('change', { bubbles: true }))
      })
      await current.setFiles(sample('current.txt'))
      if (project) await page.getByText('已上传到工程目录 · current.txt', { exact: true }).waitFor()
      else await page.getByRole('button', { name: '移除文件 current.txt', exact: true }).waitFor()
      assert.equal(await page.getByText(/previous\.txt/).count(), 0)
      assert.deepEqual(uploads, project ? ['current.txt'] : [])
      assert.deepEqual(commandWrites, [])
    }))
}
