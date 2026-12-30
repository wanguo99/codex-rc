import assert from 'node:assert/strict'
import test from 'node:test'
import { fixtureDeployment } from '../fixture-deployment.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const path = '/api/v2/targets/east/threads/shared'
const draft = '保留本次草稿'
const original = '/fixture/project'
const replacement = '/fixture/updated'
const file = { name: 'offer.txt', mimeType: 'text/plain', buffer: Buffer.alloc(9, 97) }
const button = (root, name) => root.getByRole('button', { name, exact: true })
const paint = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

// Delay delivery only. A new catalogue with the same thread and activeTurnId
// can supersede an older control response without changing the connection.
function holdControls(path) {
  const read = window.fetch
  const gate = (window.uploadControls = { seen: [] })
  const older = new Promise((resolve) => {
    gate.releaseOlder = resolve
  })
  const fresh = new Promise((resolve) => {
    gate.releaseFresh = resolve
  })
  window.fetch = async (...args) => {
    const response = await read(...args)
    if (response.url === location.origin + path && args[1]?.method === 'GET' && response.ok) {
      const { targetId, epoch, thread } = await response.clone().json()
      gate.seen.push([targetId, epoch, thread.id, thread.activeTurnId, thread.cwd])
      await (gate.seen.length === 1 ? older : fresh)
    }
    return response
  }
}

async function scenario(ctx, action, changed) {
  const { page, versions, controls, a, publish } = ctx
  page.setDefaultTimeout(8000)
  const posts = []
  await page.route('**/project-files?*', (route) => {
    const req = route.request()
    posts.push([req.method(), new URL(req.url()).pathname, req.headers()['x-rc-file-name']])
    return route.fulfill({ status: 201, json: { name: file.name, size: file.buffer.length } })
  })
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow(a.title).locator('.thread-row').click()
  await controls.waitForLiveSelection('east', 'shared')
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await page.locator('.attachment-upload-toggle:enabled').waitFor()
  const input = page.getByLabel('会话消息输入')
  await input.fill(draft)
  const direct = action === 'picker'
  if (direct) await page.getByLabel('更多附件选项').click()
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    button(page, direct ? '上传到工程目录' : '添加附件').click(),
  ])
  const panel = page.getByRole('dialog', { name: '附件超限' })
  const confirm = button(panel, '上传原文件')
  const cancel = button(panel, '取消')
  const waiting = page.getByText('正在核对工作目录…', { exact: true })
  if (!direct) {
    await picker.setFiles(file)
    await confirm.waitFor()
    assert.ok(await confirm.isEnabled())
    assert.equal(await panel.locator('code').innerText(), original)
  }

  await page.evaluate(holdControls, path + '/control')
  // Updating a peer prompts a fresh read without replacing the selected scope.
  versions.west.epoch = 'first-change'
  publish()
  const scope = ['east', 'east-epoch', 'shared', null]
  const heldOpen = changed && action === 'overflow'
  async function disabledOffer() {
    assert.ok(await panel.isVisible())
    assert.equal(await panel.locator('code').innerText(), original)
    assert.ok((await confirm.isVisible()) && (await confirm.isDisabled()))
    assert.ok((await cancel.isVisible()) && (await cancel.isEnabled()))
  }
  try {
    await page.waitForFunction(() => window.uploadControls.seen.length > 0)
    assert.deepEqual(await page.evaluate(() => window.uploadControls.seen[0]), [...scope, original])
    if (action === 'confirmed') {
      await confirm.click()
      await waiting.waitFor()
      assert.deepEqual(posts, [])
    }
    a.title = '目录更新后仍是同一会话'
    if (changed) a.cwd = replacement
    versions.east.revision++
    versions.west.epoch = 'second-change'
    const catalog = page.waitForResponse(async (r) => {
      if (
        !r.url().startsWith(ctx.origin + '/api/v2/targets/east/threads?') ||
        !r.ok() ||
        r.request().method() !== 'GET'
      )
        return false
      const data = await r.json()
      return (
        data.epoch === versions.east.epoch &&
        data.threads.some(
          (t) => t.id === a.id && t.title === a.title && t.cwd === a.cwd && t.activeTurnId === null,
        )
      )
    })
    publish()
    await catalog
    await page.locator('.chat-heading').getByText(a.title, { exact: true }).waitFor()
    await paint(page)
    if (heldOpen) await disabledOffer()
    else if (action === 'overflow') await confirm.click()
    else if (direct) await picker.setFiles(file)
    await paint(page)
    assert.deepEqual(posts, [])
    await page.evaluate(() => window.uploadControls.releaseOlder())
    if (changed) {
      // An unexpected write must fail immediately, even without a re-read.
      await Promise.race([
        page.waitForFunction(() => window.uploadControls.seen.length > 1),
        page.getByText('已上传到工程目录 · offer.txt', { exact: true }).waitFor(),
      ])
      await paint(page)
      assert.deepEqual(posts, [], 'A stale control must not release a queued upload')
      assert.deepEqual(await page.evaluate(() => window.uploadControls.seen[1]), [...scope, replacement])
      if (heldOpen) await disabledOffer()
      else assert.ok(await waiting.isVisible())
    }
  } finally {
    await page.evaluate(() => {
      window.uploadControls.releaseOlder()
      window.uploadControls.releaseFresh()
    })
  }
  if (heldOpen) {
    await paint(page)
    await disabledOffer()
    await cancel.click()
    await panel.waitFor({ state: 'detached' })
  } else {
    await page.getByText(changed ? /工作目录已变化，请重新选择/ : /已上传到工程目录 · offer.txt/).waitFor()
  }
  assert.equal(await input.inputValue(), draft)
  assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites], [[], [], []])
  assert.deepEqual(posts, changed ? [] : [['POST', path + '/project-files', file.name]])
}

for (const action of ['overflow', 'confirmed', 'picker']) {
  for (const changed of [true, false]) {
    test(
      'W16-162/179 ' + action + ' · older control after ' + (changed ? 'changed' : 'stable') + ' directory',
      () =>
        withWorkspaceFixture((ctx) => scenario(ctx, action, changed), {
          deployment: () => fixtureDeployment({ messageLimits: { textFileBytes: 5, projectFileBytes: 24 } }),
        }),
    )
  }
}

for (const event of ['before', 'between', 'other thread', 'cancel']) {
  test('W16-162/179/186/191 verify each destination without a catalog event · ' + event, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls } = ctx
      page.setDefaultTimeout(7000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      await controls.waitForLiveSelection('east', 'shared')
      const input = page.getByLabel('会话消息输入')
      await input.fill(draft)
      await page.getByLabel('更多附件选项').click()
      const [picker] = await Promise.all([
        page.waitForEvent('filechooser'),
        button(page, '上传到工程目录').click(),
      ])
      const sequence = []
      const started = (req) => {
        const url = new URL(req.url())
        if (url.pathname === path + '/control') sequence.push(req.method())
        if (url.pathname.endsWith('/project-files'))
          sequence.push(req.method() + ' ' + req.headers()['x-rc-file-name'])
      }
      page.on('request', started)
      await page.route('**/project-files?*', (route) => {
        controls.controlStatusOverride = { cwd: replacement }
        return route.fulfill({ status: 201, json: { name: file.name, size: file.buffer.length } })
      })
      // Change the actual control response without sending a WSS notification.
      if (event === 'before') controls.controlStatusOverride = { cwd: replacement }
      if (event === 'other thread') controls.controlStatusOverride = { id: 'elsewhere' }
      if (event === 'cancel') await page.evaluate(holdControls, path + '/control')
      const batch = event === 'between'
      try {
        await picker.setFiles(batch ? [file, { ...file, name: 'second.txt' }] : file)
        if (event === 'cancel') {
          await page.waitForFunction(() => window.uploadControls.seen.length === 1)
          await button(page.locator('.project-upload-progress'), '取消').click()
          await page.evaluate(() => window.uploadControls.releaseOlder())
          await page.getByText(/已完成 0\/1.*已取消上传/).waitFor()
        } else if (event === 'other thread') {
          await page.getByText(/已完成 0\/1.*会话连接已变化/).waitFor()
        } else {
          await page
            .getByText(batch ? /已完成 1\/2.*second.txt.*工作目录已变化/ : /已完成 0\/1.*工作目录已变化/)
            .waitFor()
        }
        await paint(page)
        assert.deepEqual(sequence, batch ? ['GET', 'POST offer.txt', 'GET'] : ['GET'])
        assert.equal(await input.inputValue(), draft)
        assert.deepEqual(ctx.commandWrites, [])
      } finally {
        page.off('request', started)
        if (event === 'cancel')
          await page.evaluate(() => {
            window.uploadControls.releaseOlder()
            window.uploadControls.releaseFresh()
          })
      }
    }),
  )
}
