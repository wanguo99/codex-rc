import { assert, button, fromProject, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

async function holdProject(p) {
  const gate = Promise.withResolvers()
  const outgoing = []
  const file = { name: 'demo.bin', mimeType: 'application/octet-stream', buffer: Buffer.from('demo') }
  await p.route('**/project-files?*', async (route) => {
    const req = route.request()
    outgoing.push([req.method(), new URL(req.url()).pathname, req.headers()['x-rc-file-name']])
    await gate.promise
    await route.fulfill({ status: 201, json: { name: file.name, size: file.buffer.length } })
  })
  await p.locator('.attachment-upload-toggle:enabled').waitFor()
  await button(p, '更多附件选项').click()
  const [pick] = await Promise.all([p.waitForEvent('filechooser'), button(p, '上传到工程目录').click()])
  await Promise.all([p.waitForRequest('**/project-files?*'), pick.setFiles(file)])
  const progress = p.locator('.project-upload-progress')
  await progress.waitFor()
  return {
    progress,
    outgoing,
    resolve: gate.resolve,
    done: p.getByText('已上传到工程目录 · demo.bin', { exact: true }),
  }
}

const aborted = (p) => p.getByText(/已完成 0\/1，已停止 · demo.bin · 已取消上传，如有需要请核对目标目录/)
const oneFile = [['POST', '/api/v2/targets/east/threads/shared/project-files', 'demo.bin']]

for (const method of ['desktop', 'keyboard', 'phone']) {
  test(`normal message by ${method} while project receipt is outstanding`, () =>
    workbench(
      async ({ page: p, input, open, commandWrites }) => {
        await open()
        await input.fill('单独传输')
        const upload = await holdProject(p)
        const post = Promise.withResolvers()
        const path = '**/targets/east/threads/shared/messages'
        await p.route(path, async (route) => {
          await post.promise
          await route.fallback()
        })
        try {
          const send = button(p, '发送')
          assert.ok(await send.isEnabled())
          assert.ok(await button(p, '添加附件').isDisabled())
          assert.ok(await button(p, '更多附件选项').isDisabled())
          await Promise.all([
            p.waitForRequest(path),
            method === 'keyboard' ? input.press('Enter') : method === 'phone' ? send.tap() : send.click(),
          ])
          // CHECK probes-mid-send-pending-upload
          assert.ok(await upload.progress.isVisible())
          assert.equal(await p.locator('button.send').getAttribute('aria-busy'), 'true')
          post.resolve()
          await p.locator('.composer-stop:enabled').waitFor()
          await aborted(p).waitFor()
          // CHECK probes-mid-send-retires-upload
          assert.equal(commandWrites.length, 1)
          assert.equal(commandWrites[0].body.text, '单独传输')
          assert.equal(commandWrites[0].body.files, undefined)
          assert.equal(commandWrites[0].body.images, undefined)
          assert.equal(await upload.progress.count(), 0)
          assert.equal(await input.inputValue(), '')
        } finally {
          post.resolve()
          upload.resolve()
        }
        await tick(p)
        assert.equal(await upload.done.count(), 0)
        assert.deepEqual(upload.outgoing, oneFile)
        assert.equal(commandWrites.length, 1)
      },
      method === 'phone' ? phone : {},
    ))
}

for (const resolveHidden of [true, false]) {
  test(`mobile list keeps the original project transfer across split layout, hidden receipt ${resolveHidden}`, () =>
    workbench(async ({ page: p, open, input, commandWrites }) => {
      await open()
      await input.fill('临时文稿')
      const upload = await holdProject(p)
      try {
        await button(p, '返回会话列表').tap()
        await gone(upload.progress)
        // CHECK probes-mid-hidden-upload
        assert.equal(await upload.progress.count(), 1)
        assert.deepEqual(upload.outgoing, oneFile)
        if (resolveHidden) {
          upload.resolve()
          await upload.done.waitFor({ state: 'attached' })
          assert.equal(await upload.done.isVisible(), false)
        }
        await p.setViewportSize({ width: 1220, height: 800 })
        await p.locator('.workspace:not(.mobile-layout)').waitFor()
        await tick(p)
        // CHECK probes-mid-widen-upload
        assert.equal(await upload.progress.isVisible(), !resolveHidden)
        assert.equal(await upload.done.isVisible(), resolveHidden)
        assert.equal(await input.inputValue(), '临时文稿')
      } finally {
        upload.resolve()
      }
      await upload.done.waitFor()
      assert.deepEqual(upload.outgoing, oneFile)
      assert.equal(commandWrites.length, 0)
    }, phone))
}

test('a refused message preflight still invalidates the pending project transfer', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    const { onNextMessagePreflight } = await fromProject('tests/workspace/message-preflight.mjs')
    await open()
    await input.fill('发送前重新核对')
    const upload = await holdProject(p)
    let calls = 0
    await onNextMessagePreflight(p, async (route) => {
      calls++
      await route.fulfill({ status: 400, json: { detail: 'fixture stopped before submission' } })
    })
    try {
      await button(p, '发送').click()
      await aborted(p).waitFor()
      // CHECK probes-mid-preflight-retires-upload
      assert.equal(await upload.progress.count(), 0)
      assert.deepEqual(upload.outgoing, oneFile)
      assert.equal(calls, 1)
      assert.equal(commandWrites.length, 0)
    } finally {
      upload.resolve()
    }
    await tick(p)
    assert.equal(await upload.done.count(), 0)
  }))

test('interrupt cancel leaves the transfer intact, confirming interrupt invalidates it', () =>
  workbench(
    async ({ page: p, open, commandWrites }) => {
      await open()
      const upload = await holdProject(p)
      try {
        const stop = p.locator('.composer-stop')
        const dialog = p.getByRole('dialog', { name: '停止当前任务？' })
        await stop.click()
        await button(dialog, '取消').click()
        await gone(dialog)
        // CHECK probes-mid-stop-keeps-upload
        assert.ok(await upload.progress.isVisible())
        assert.equal(commandWrites.length, 0)
        await stop.click()
        await button(dialog, '确认停止').click()
        await aborted(p).waitFor()
        // CHECK probes-mid-stop-retires-upload
        assert.equal(await upload.progress.count(), 0)
        assert.deepEqual(upload.outgoing, oneFile)
        assert.deepEqual(
          commandWrites.map(({ action }) => action),
          ['interrupt'],
        )
      } finally {
        upload.resolve()
      }
    },
    {},
    ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'held' }),
  ))
