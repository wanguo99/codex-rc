// Independent synthetic API regressions for FE11. Keep the original history
// runner, deadlines and evidence separate. No user, SSH or backend is involved.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const rejected = '原发送预览'
const draft = '原未发草稿'
const button = (page, name) => page.getByRole('button', { name, exact: true })
const gone = (locator) => locator.waitFor({ state: 'hidden' })

async function eastCatalog(page) {
  const response = await page.waitForResponse(
    (res) => res.url().endsWith('/targets') && res.request().method() === 'GET',
  )
  assert.equal(response.status(), 200)
  return (await response.json()).items.filter((item) => item.id === 'east')
}

async function rejectedInput(ctx) {
  const { page, controls, preferences, targets, versions, sessionRow, commandWrites } = ctx
  page.setDefaultTimeout(5000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const east = targets.find((target) => target.id === 'east')
  const row = () => sessionRow(ctx.a.title)
  const input = page.getByLabel('会话消息输入', { exact: true })
  const marker = button(page, '发送失败')
  const retry = page.getByRole('dialog', { name: '重新发送消息？' })
  const bound = () =>
    page.waitForFunction(
      ({ account, revision, epoch }) => {
        const view = history.state?.codexRcOpenSession
        return (
          view?.target === 'east' &&
          view.account === account &&
          view.revision === revision &&
          view.epoch === epoch
        )
      },
      { account: preferences.east.scope, revision: east.configRevision, epoch: versions.east.epoch },
    )
  const open = async () => {
    await row().locator('.thread-row').click()
    await bound()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
  }
  const once = () =>
    assert.deepEqual(
      commandWrites.map(({ action, body }) => [action, body.text]),
      [['message', rejected]],
    )
  await open()
  controls.rejectNext = true
  await input.fill(rejected)
  await page.locator('button.send:enabled').click()
  await marker.waitFor()
  await input.fill(draft)
  await marker.click()
  await retry.waitFor()
  assert.equal(await input.inputValue(), draft)
  once()
  return { east, row, input, marker, retry, open, once, bound }
}

async function cleanReopen(page, ctx) {
  await page.evaluate((text) => {
    window.staleRejected = false
    new MutationObserver(() => {
      const transcript = document.querySelector('.transcript')
      if (transcript?.textContent.includes(text) || transcript?.querySelector('[aria-label="发送失败"]'))
        window.staleRejected = true
    }).observe(document.body, { subtree: true, childList: true, characterData: true })
  }, rejected)
  await ctx.open()
  assert.equal(await page.evaluate(() => window.staleRejected), false)
  assert.equal(await ctx.marker.count(), 0)
  assert.equal(await ctx.retry.count(), 0)
  assert.equal(await ctx.input.inputValue(), '')
  assert.equal(await button(page, '恢复上次草稿').count(), 0)
  ctx.once()
}

for (const [name, mode] of [
  ['W17-120 native account changes on the same connection', 'account'],
  ['W17-121 target configuration changes on the same connection', 'config'],
  ['Control: unchanged target keeps its retry and draft on unrelated reconnect', 'control'],
]) {
  test(name, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, preferences, versions, publish, sessionRow } = ctx
      const scope = await rejectedInput(ctx)
      // A reconnect on *west* refreshes the catalog. East keeps its epoch in all
      // three cases. Observe invalidation after synthetic H045 and H073 reads.
      const changed = Promise.all([
        eastCatalog(page),
        page.waitForResponse(
          (res) => res.url().endsWith('/targets/east/preferences') && res.request().method() === 'GET',
        ),
      ])
      if (mode === 'account') preferences.east.scope = 'd'.repeat(64)
      if (mode === 'config') scope.east.configRevision++
      versions.east.preferencesRevision = 1
      versions.west.epoch = 'west-reconnected'
      publish()
      const [catalog, response] = await changed
      assert.deepEqual(
        catalog.map((item) => item.configRevision),
        [scope.east.configRevision],
      )
      assert.equal(response.status(), 200)
      assert.equal((await response.json()).scope, preferences.east.scope)
      await scope.bound()
      if (mode === 'control') {
        assert.equal(await scope.retry.isVisible(), true)
        await button(scope.retry, '取消').click()
        assert.equal(await scope.marker.count(), 1)
        assert.equal(await scope.input.inputValue(), draft)
        scope.once()
        return
      }
      await gone(scope.retry)
      await gone(scope.marker)
      assert.equal(await scope.input.inputValue(), '')
      await sessionRow('项目 B').locator('.thread-row').click()
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await cleanReopen(page, scope)
    }),
  )
}

for (const revoked of [true, false]) {
  test(
    revoked
      ? 'W17-122 revoke and restore the same membership'
      : 'W17-156 offline target retires manual retry',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, targets, controls, versions, publish } = ctx
        const scope = await rejectedInput(ctx)
        const catalog = eastCatalog(page)
        if (revoked) targets.splice(targets.indexOf(scope.east), 1)
        else scope.east.connectionState = 'offline'
        // Only online targets are present in the server's workbench event.
        controls.eventSocket.send(
          JSON.stringify({ type: 'targets.changed', targets: { west: versions.west } }),
        )
        const east = await catalog
        assert.deepEqual(
          east.map((item) => item.connectionState),
          revoked ? [] : ['offline'],
        )
        await gone(scope.retry)
        await gone(scope.marker)
        await gone(scope.row())
        scope.once()
        if (!revoked) return
        await page.waitForFunction(() => history.state?.codexRcOpenSession?.target !== 'east')
        const restored = eastCatalog(page)
        targets.push(scope.east)
        publish()
        assert.deepEqual(
          (await restored).map((item) => item.connectionState),
          ['online'],
        )
        await cleanReopen(page, scope)
      }),
  )
}

test('W17-126 clear the browser view with both rejected and unsent input', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const scope = await rejectedInput(ctx)
    await button(scope.retry, '取消').click()
    await page.getByRole('button', { name: /用户账户菜单$/ }).click()
    await page.getByRole('menuitem', { name: '用户资料' }).click()
    const profile = page.getByRole('dialog', { name: '用户资料' })
    page.once('dialog', (dialog) => dialog.accept())
    await button(profile, '清除本设备界面数据').click()
    await profile.getByRole('status').waitFor()
    await button(profile, '关闭用户资料').click()
    await cleanReopen(page, scope)
  }))
