// FE11 R21. Exercise the interval between a failed retry preflight and the next control response.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
import { onNextMessagePreflight } from '../../frontend/tests/workspace/message-preflight.mjs'

const control = '**/targets/east/threads/shared/control'
const button = (root, name) => root.getByRole('button', { name, exact: true })

async function check(ctx, reason) {
  const { page, sessionRow, controls, commandWrites, a, versions } = ctx
  page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  const history = page.getByText('项目 A 最近消息', { exact: true })
  await history.waitFor()
  const attach = page.locator('.attach-button:enabled')
  await attach.waitFor()
  const input = page.getByLabel('会话消息输入')
  const send = page.locator('button.send')
  const text = '合成的失败消息'
  const draft = '另行编辑的合成草稿'
  const file = 'synthetic-mr06.txt'
  const attached = button(page, '移除文件 ' + file)
  const local = page.locator('.message.user').filter({ hasText: text })
  const failed = button(local, '发送失败')
  const confirm = button(page, '重新发送')
  const posts = []
  page.on('request', (request) => {
    const endpoint = new URL(request.url()).pathname.split('/').at(-1)
    if (request.method() === 'POST' && ['messages', 'project-files'].includes(endpoint)) posts.push(endpoint)
  })
  controls.rejectNext = true
  await input.fill(text)
  // The first failed write also schedules a catalog scan. Let it arrive
  // before the retry so that no earlier refresh can consume the H086 gate.
  const [catalog] = await Promise.all([page.waitForResponse('**/targets/east/threads?*'), send.click()])
  assert.ok(catalog.ok())
  await failed.waitFor()
  await attach.waitFor()
  await input.fill(draft)
  const [picker] = await Promise.all([page.waitForEvent('filechooser'), attach.click()])
  await picker.setFiles({ name: file, mimeType: 'text/plain', buffer: Buffer.from('synthetic') })
  await attached.waitFor()
  await attach.waitFor()
  await failed.click()
  await confirm.waitFor()

  const original = versions.east.epoch
  const stillVerified = reason === 'canSend=false'
  const denied = typeof reason === 'number'
  const warning = denied
    ? '合成控制读取拒绝'
    : reason === 'epoch'
      ? '会话连接已变化。'
      : '会话状态已变化，请刷新后重新操作。'
  const hold = Promise.withResolvers()
  // Only the submitting H086 is altered. No target or WebSocket state changes.
  // Install the gate before replying so that even an immediate recheck must wait.
  let first
  let recheck
  await onNextMessagePreflight(page, async (route) => {
    first = route.request()
    await page.route(control, async (later) => {
      await hold.promise
      await later.fallback()
    })
    recheck = page.waitForRequest(control)
    await route.fulfill(
      denied
        ? { status: reason, json: { detail: warning } }
        : {
            json: {
              targetId: 'east',
              epoch: reason === 'epoch' ? 'replacement' : original,
              thread: { ...a, attached: reason !== 'detached', canSend: !stillVerified },
            },
          },
    )
  })

  let held
  try {
    const [reply] = await Promise.all([
      page.waitForResponse((response) => response.request() === first),
      confirm.click(),
    ])
    assert.equal(reply.status(), denied ? reason : 200)
    const [next] = await Promise.all([recheck, page.getByText(warning, { exact: true }).first().waitFor()])
    assert.notEqual(next, first)
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    held = {
      rows: await local.count(),
      rejected: await failed.isVisible(),
      files: await page.locator('.composer .attached-files').count(),
      fileVisible: await attached.isVisible(),
    }
    assert.equal(await history.isVisible(), true)
    assert.equal(await input.inputValue(), draft)
    assert.equal(await confirm.count(), 0)
    assert.equal(await send.isDisabled(), true)
    assert.equal(await attach.count(), 0)
    assert.equal(await page.locator('.attachment-upload-toggle:enabled').count(), 0)
    assert.deepEqual(posts, ['messages'])
    assert.equal(commandWrites.length, 1)
  } finally {
    hold.resolve()
  }
  const response = await (await recheck).response()
  assert.ok(response, 'the held H086 must finish on the original scope')
  assert.equal(response.status(), 200)
  const current = await response.json()
  assert.deepEqual(
    [current.targetId, current.epoch, current.thread.id, current.thread.attached, current.thread.canSend],
    ['east', original, a.id, true, true],
  )
  await attach.waitFor()
  await attached.waitFor()
  await failed.waitFor()
  assert.equal(await local.count(), 1)
  assert.equal(await input.inputValue(), draft)
  assert.equal(await send.isEnabled(), true)
  assert.equal(await confirm.count(), 0)
  assert.equal(commandWrites.length, 1)
  assert.deepEqual(posts, ['messages'])
  assert.deepEqual(
    held,
    {
      rows: Number(stillVerified),
      rejected: stillVerified,
      files: Number(stillVerified),
      fileVisible: stillVerified,
    },
    'W17-086 hides unverified local content while W17-160 keeps a verified, temporarily unsendable preview',
  )
}

for (const reason of ['epoch', 403, 404, 'detached', 'canSend=false']) {
  for (const width of [375, 1280]) {
    test(`MR06 W17-086/160 · held H086 after ${reason} at ${width} · ${engine}`, { timeout: 30000 }, () =>
      withWorkspaceFixture((ctx) => check(ctx, reason), {
        viewport: { width, height: 800 },
        hasTouch: width === 375,
        holdVersions: () => true,
      }),
    )
  }
}
