import test from 'node:test'
import assert from 'node:assert/strict'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const dialog = (root, name) => root.getByRole('dialog', { name, exact: true })
const editor = (page) => page.getByLabel('会话消息输入', { exact: true })
const gone = (loc) => loc.waitFor({ state: 'detached' })
const east = (ctx) => ctx.targets.find((t) => t.id === 'east')
const path = '**/targets/east/threads/shared'
const sentText = '合成发送失败消息'
const goalText = '只保留在原授权会话的目标'
const originalProposal = '合成的原始方案'
const draft = '合成草稿留在原会话'

async function workspace(run) {
  await withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    page.setDefaultTimeout(5000)
    const errors = []
    const writes = []
    page.on('request', (request) => {
      const url = new URL(request.url())
      if (request.method() !== 'GET' && url.pathname.includes('/threads/'))
        writes.push(request.method() + ' ' + url.pathname)
    })
    page.on('pageerror', (e) => errors.push(e.name))
    ctx.updateAttention(false, undefined, false)
    await run(ctx)
    assert.deepEqual(
      writes,
      ctx.commandWrites.map(() => 'POST /api/v2/targets/east/threads/shared/messages'),
    )
    assert.deepEqual(errors, [])
    assert.deepEqual(ctx.interactionWrites, [])
    assert.deepEqual(ctx.lifecycleWrites, [])
  })
}

async function open(ctx, which = 'A') {
  await ctx
    .sessionRow('项目 ' + which)
    .locator('.thread-row')
    .click()
  await ctx.page.getByText('项目 ' + which + ' 最近消息', { exact: true }).waitFor()
  await ctx.controls.waitForLiveSelection(which === 'A' ? 'east' : 'west', 'shared')
  await ctx.page.locator('.attach-button:enabled').waitFor()
}

async function rejected(ctx) {
  const { page, controls } = ctx
  await loginWorkspace(ctx)
  await open(ctx)
  controls.rejectNext = true
  await editor(page).fill(sentText)
  const failed = page.waitForResponse(path + '/messages')
  await page.locator('button.send:enabled').click()
  assert.equal((await failed).status(), 409)
  await button(page, '发送失败').click()
  const retry = dialog(page, '重新发送消息？')
  await retry.waitFor()
  assert.equal(ctx.commandWrites.length, 1)
  return retry
}

function directory(page, kind) {
  return page.waitForResponse(async (r) => {
    if (new URL(r.url()).pathname !== '/api/v2/targets' || r.request().method() !== 'GET' || !r.ok())
      return false
    const target = (await r.json()).items.find((t) => t.id === 'east')
    return (
      target?.configRevision === 1 &&
      target.manageable === (kind !== 'denied') &&
      target.connectionState === (kind === 'offline' ? 'offline' : 'online')
    )
  })
}
async function update(ctx, kind) {
  const read = directory(ctx.page, kind)
  east(ctx).manageable = kind !== 'denied'
  east(ctx).connectionState = kind === 'offline' ? 'offline' : 'online'
  ctx.versions.east.revision++
  // Trigger a directory read without changing the selected target's epoch.
  ctx.versions.west.epoch += '-next'
  ctx.publish()
  await read
}

async function denyAtConfirmation(ctx, action) {
  const { page } = ctx
  // A background refresh after the rejection can read these same endpoints.
  // Only the explicit click changes what the synthetic directory will return.
  await action.evaluate((el) =>
    el.addEventListener(
      'click',
      () => {
        window.fixtureConfirmed = true
      },
      { capture: true, once: true },
    ),
  )
  const afterClick = () => page.evaluate(() => window.fixtureConfirmed === true)
  const restrict = async (route) => {
    if (await afterClick()) east(ctx).manageable = false
    await route.fallback()
  }
  await page.route('**/api/v2/targets', restrict)
  const [control] = await Promise.all([
    page.waitForResponse(
      async (r) =>
        new URL(r.url()).pathname === '/api/v2/targets/east/threads/shared/control' &&
        r.ok() &&
        (await afterClick()),
    ),
    directory(page, 'denied'),
    action.click(),
  ])
  await page.unroute('**/api/v2/targets', restrict)
  const { targetId, epoch, thread } = await control.json()
  assert.deepEqual([targetId, epoch, thread.id, thread.attached], ['east', 'east-epoch', 'shared', true])
}

async function regrant(ctx) {
  const { page } = ctx
  east(ctx).manageable = true
  east(ctx).connectionState = 'online'
  const live = page.waitForResponse(
    (r) => new URL(r.url()).pathname.endsWith('/targets/east/threads') && r.ok(),
  )
  await button(page, '扫描会话').click()
  await live
  await open(ctx)
  assert.equal(await editor(page).inputValue(), '')
  assert.equal(await dialog(page, '任务目标').count(), 0)
  assert.equal(await dialog(page, '重新发送消息？').count(), 0)
  assert.equal(await button(page, '发送失败').count(), 0)
  assert.equal(await page.getByText(sentText, { exact: true }).count(), 0)
}

async function removed(ctx) {
  const { page } = ctx
  await gone(ctx.sessionRow('项目 A'))
  await gone(page.getByText('项目 A 最近消息', { exact: true }))
  await gone(editor(page))
  await gone(button(page, '发送失败'))
  await gone(dialog(page, '重新发送消息？'))
  await gone(dialog(page, '任务目标'))
  const rendered = await page.evaluate(
    () =>
      document.body.textContent +
      [...document.querySelectorAll('input,textarea')].map((el) => el.value).join(' '),
  )
  for (const text of [sentText, goalText, draft, originalProposal]) assert.ok(!rendered.includes(text))
}

for (const kind of ['offline', 'denied']) {
  test('W17-122/156 rejected preview and open confirmation retire on ' + kind, () =>
    workspace(async (ctx) => {
      const { page } = ctx
      await rejected(ctx)
      await update(ctx, kind)
      await removed(ctx)
      if (kind === 'denied')
        assert.equal(await page.evaluate(() => history.state?.codexRcOpenSession ?? null), null)
      await open(ctx, 'B')
      assert.equal(await editor(page).inputValue(), '')
      await gone(dialog(page, '重新发送消息？'))
      await gone(button(page, '发送失败'))
      if (kind === 'denied') await regrant(ctx)
      assert.equal(ctx.commandWrites.length, 1)
    }),
  )
}

test('W17-122/156 revocation seen by the resend preflight forbids a second POST', () =>
  workspace(async (ctx) => {
    const retry = await rejected(ctx)
    await denyAtConfirmation(ctx, button(retry, '重新发送'))
    await removed(ctx)
    await regrant(ctx)
    assert.equal(ctx.commandWrites.length, 1)
  }))

async function preview(ctx) {
  const { page, a } = ctx
  const scope = { targetId: 'east', epoch: ctx.versions.east.epoch, threadId: a.id }
  const proposal = {
    text: originalProposal,
    turnId: 'turn',
    itemId: 'item',
    revision: 'a'.repeat(64),
    truncated: false,
  }
  Object.assign(a, {
    collaborationMode: 'default',
    modeRevision: '1'.repeat(32),
    proposalRevision: proposal.revision,
    proposalPending: false,
  })
  await page.route(path + '/details?*', (route) => {
    const section = new URL(route.request().url()).searchParams.get('section')
    return route.fulfill({
      json: {
        ...scope,
        thread: a,
        ...(section === 'plan' ? { proposal } : { goal: { goal: null, creationModes: true } }),
      },
    })
  })
  const writes = []
  for (const action of ['goal', 'settings'])
    await page.route(path + '/' + action, (route) => {
      writes.push(action)
      return route.fulfill({ status: 403, json: { detail: 'Synthetic denial' } })
    })
  await loginWorkspace(ctx)
  await open(ctx)
  await editor(page).fill(draft)
  await button(page.locator('.chat-header'), '工作计划').click()
  await button(dialog(page, '工作计划'), '创建目标').click()
  const goal = dialog(page, '任务目标')
  const input = goal.getByLabel('目标内容', { exact: true })
  await input.fill(goalText)
  const launch = button(goal, '创建并开始')
  const create = button(goal, '仅创建目标')
  await launch.and(goal.locator(':enabled')).waitFor()
  assert.ok(await create.isEnabled())
  return { goal, input, launch, create, writes }
}

for (const kind of ['denied', 'offline']) {
  test('W19-022/274 target ' + kind + ' retires an open goal editor without disclosing its draft', () =>
    workspace(async (ctx) => {
      const { writes } = await preview(ctx)
      await update(ctx, kind)
      await removed(ctx)
      await open(ctx, 'B')
      assert.equal(await editor(ctx.page).inputValue(), '')
      if (kind === 'denied') await regrant(ctx)
      assert.deepEqual(writes, [])
      assert.deepEqual(ctx.commandWrites, [])
    }),
  )
}

test('W19-022/274 a revoked goal preflight retires the private editor before starting', () =>
  workspace(async (ctx) => {
    const { launch, writes } = await preview(ctx)
    await denyAtConfirmation(ctx, launch)
    await removed(ctx)
    await regrant(ctx)
    assert.deepEqual(writes, [])
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('W19-274 loss of start eligibility alone keeps the draft but blocks both writes', () =>
  workspace(async (ctx) => {
    const { goal, input, launch, create, writes } = await preview(ctx)
    ctx.a.modeRevision = null
    await update(ctx, 'online')
    await goal.getByText('暂时无法开始，请核对会话状态和操作权限。', { exact: true }).waitFor()
    assert.equal(await input.inputValue(), goalText)
    assert.ok(await input.isEditable())
    const revised = goalText + '（资格待核对时修改）'
    await input.fill(revised)
    for (const action of [launch, create]) {
      assert.ok(await action.isDisabled())
      await action.evaluate((el) => el.click())
    }
    await goal.locator('form').evaluate((form) => form.requestSubmit())
    ctx.a.modeRevision = '2'.repeat(32)
    await update(ctx, 'online')
    await launch.and(goal.locator(':enabled')).waitFor()
    assert.ok(await create.isEnabled())
    assert.equal(await input.inputValue(), revised)
    assert.deepEqual(writes, [])
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('W19-022/274 close discards an edited preview and reopen reads the current proposal', () =>
  workspace(async (ctx) => {
    const { page, a } = ctx
    const { goal, input, launch, create, writes } = await preview(ctx)
    await button(goal, '关闭任务目标').click()
    await gone(goal)
    const proposal = {
      text: '关闭后其他设备更新的方案',
      revision: 'b'.repeat(64),
      turnId: 'next',
      itemId: 'new',
      truncated: false,
    }
    a.proposalRevision = proposal.revision
    await update(ctx, 'online')
    const sections = []
    await page.route(path + '/details?*', (route) => {
      const section = new URL(route.request().url()).searchParams.get('section')
      sections.push(section)
      if (section !== 'plan') return route.fallback()
      return route.fulfill({
        json: { targetId: 'east', epoch: ctx.versions.east.epoch, threadId: a.id, thread: a, proposal },
      })
    })
    await button(page.locator('.chat-header'), '工作计划').click()
    await button(dialog(page, '工作计划'), '创建目标').click()
    await launch.and(goal.locator(':enabled')).waitFor()
    assert.ok(await create.isEnabled())
    assert.equal(await input.inputValue(), proposal.text)
    assert.equal(await goal.getByText('之前编辑的目标草稿', { exact: true }).count(), 0)
    assert.equal(await editor(page).inputValue(), draft)
    assert.deepEqual(sections, ['plan', 'goal'])
    assert.deepEqual(writes, [])
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('W19-022 session expiry while editing removes the preview before a second account signs in', () =>
  workspace(async (ctx) => {
    const { page, controls, api, reads } = ctx
    const { writes } = await preview(ctx)
    controls.expireOnRead = api + '/targets'
    const expired = page.waitForResponse(
      (r) => new URL(r.url()).pathname === api + '/targets' && r.status() === 401,
    )
    ctx.versions.west.epoch += '-next'
    ctx.publish()
    await expired
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    await removed(ctx)
    const offset = reads.length
    controls.secondAccount = true
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await button(page, '登录').click()
    await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
    await removed(ctx)
    assert.ok(!reads.slice(offset).some((p) => /\/targets\/(east|west)\//.test(p)))
    assert.deepEqual(writes, [])
    assert.deepEqual(ctx.commandWrites, [])
  }))
