// W17-122/125. Respond to the two independent retry reads in both orders.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const control = '**/targets/east/threads/shared/control'
const button = (root, name) => root.getByRole('button', { name, exact: true })

async function check(ctx, removed, first) {
  const { page, sessionRow, controls, commandWrites, a, versions, targets } = ctx
  page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await page.clock.install()
  await loginWorkspace(ctx)
  await ctx.showSessionList()
  await sessionRow('项目 A').locator('.thread-row').click()
  const history = page.getByText('项目 A 最近消息', { exact: true })
  await history.waitFor()
  const attach = page.locator('.attach-button:enabled')
  await attach.waitFor()
  const input = page.getByLabel('会话消息输入')
  const send = page.locator('button.send')
  const text = '合成的失败消息'
  const draft = '另行编辑的合成草稿'
  const file = 'synthetic-retry.txt'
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

  // Freeze subsequent scheduled directory scans. Hold any further refresh
  // until the screen has actually removed private content.
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
  const directory = '**/api/v2/targets'
  const later = Promise.withResolvers()
  const gates = { directory: Promise.withResolvers(), control: Promise.withResolvers() }
  const requests = {}
  let reads = 0
  const reply = (key) => page.waitForResponse((response) => response.request() === requests[key])
  await page.route(directory, async (route) => {
    if (++reads > 1) {
      await later.promise
      return route.fallback()
    }
    requests.directory = route.request()
    await gates.directory.promise
    const items = targets.flatMap((t) =>
      t.id !== 'east' ? [t] : removed ? [] : [{ ...t, manageable: false }],
    )
    return route.fulfill({ json: { items } })
  })
  await page.route(control, async (route) => {
    if (!requests.control) {
      requests.control = route.request()
      await gates.control.promise
    } else await later.promise
    return route.fallback()
  })
  try {
    const [d, c] = await Promise.all([
      page.waitForRequest(directory),
      page.waitForRequest(control),
      confirm.click(),
    ])
    assert.equal(d.method(), 'GET')
    assert.equal(c.method(), 'GET')
    assert.equal(new URL(c.url()).pathname, '/api/v2/targets/east/threads/shared/control')
    assert.deepEqual(posts, ['messages'])
    const results = {}
    for (const key of [first, first === 'control' ? 'directory' : 'control']) {
      const response = reply(key)
      gates[key].resolve()
      const current = await response
      assert.equal(current.status(), 200)
      results[key] = await current.json()
      assert.equal(commandWrites.length, 1)
      assert.deepEqual(posts, ['messages'])
    }
    assert.ok(requests.directory === d && requests.control === c)
    assert.deepEqual(
      [
        results.control.targetId,
        results.control.epoch,
        results.control.thread.id,
        results.control.thread.attached,
      ],
      ['east', versions.east.epoch, a.id, true],
    )
    assert.equal(
      results.directory.items.find((t) => t.id === 'east')?.manageable,
      removed ? undefined : false,
    )
    await sessionRow('项目 A').waitFor({ state: 'detached' })
    for (const node of [history, local, confirm, attached, page.locator('button.send:enabled')])
      assert.equal(await node.count(), 0)
    assert.equal(commandWrites.length, 1)
  } finally {
    gates.control.resolve()
    gates.directory.resolve()
    later.resolve()
  }
  await page.clock.runFor(500)
  await ctx.showSessionList()
  await sessionRow('项目 A').locator('.thread-row').click()
  await attach.waitFor()
  await history.waitFor()
  assert.ok(reads >= 2)
  assert.equal(await input.inputValue(), '')
  for (const node of [local, failed, confirm, attached, button(page, '恢复上次草稿')])
    assert.equal(await node.count(), 0)
  assert.equal(commandWrites.length, 1)
  assert.deepEqual(posts, ['messages'])
}

for (const removed of [false, true]) {
  for (const first of ['directory', 'control']) {
    test(`W17-122/125 · ${first} first · removed=${removed} · ${engine}`, { timeout: 30000 }, () =>
      withWorkspaceFixture((ctx) => check(ctx, removed, first), { holdVersions: () => true }),
    )
  }
}
