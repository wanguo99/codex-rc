import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

for (const width of [375, 1280])
  test('DA01 cancelled enrollment cannot overwrite a new device or its retry ' + width, () =>
    loggedIn(async ({ page, showSessionList, commandWrites, lifecycleWrites }) => {
      page.setDefaultTimeout(7000)
      await page.setViewportSize({ width, height: 800 })
      await page.route('**/api/v2/enrollment-policy', (r) =>
        r.fulfill({ json: { selfService: true, directOnly: true } }),
      )
      const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
      const enrollment = page.getByRole('dialog', { name: '新增 SSH 连接', exact: true })
      const address = enrollment.getByLabel('主机 IP')
      const user = enrollment.getByLabel('SSH 用户名')
      const password = enrollment.getByLabel('SSH 密码', { exact: true })
      const submit = enrollment.getByRole('button', { name: '验证并连接' })
      async function openForm(ip) {
        await showSessionList()
        if (width <= 760) await page.getByRole('button', { name: '展开导航侧栏' }).click()
        await page.getByRole('button', { name: '连接管理', exact: true }).click()
        await panel.getByRole('button', { name: '添加 Codex 设备', exact: true }).click()
        assert.equal(await password.inputValue(), '')
        await address.fill(ip)
        await user.fill('fixture-user')
        await password.fill('synthetic-ssh')
      }
      await openForm('192.0.2.31')
      await page.evaluate(() => {
        const original = window.fetch.bind(window)
        window.fetch = (path, init) => {
          if (!String(path).endsWith('/enroll-ssh')) return original(path, init)
          window.fetch = original
          return new Promise((resolve) => {
            window.enrollGate = {
              signal: init.signal,
              release: () =>
                resolve(
                  Response.json({ state: 'online', targetId: 'west', catalogEmpty: false }, { status: 201 }),
                ),
            }
          })
        }
      })
      await submit.click()
      await page.waitForFunction(() => !!window.enrollGate)
      await enrollment.getByText('正在连接设备…', { exact: true }).waitFor()
      await enrollment.getByRole('button', { name: '关闭新增连接' }).click()
      await enrollment.waitFor({ state: 'detached' })
      await panel.getByRole('button', { name: '关闭管理面板' }).click()
      await panel.waitFor({ state: 'detached' })
      assert.equal(await page.evaluate(() => window.enrollGate.signal.aborted), true)
      await openForm('192.0.2.32')
      await page.evaluate(async () => {
        window.enrollGate.release()
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      assert.equal(await address.inputValue(), '192.0.2.32')
      assert.equal(await password.inputValue(), 'synthetic-ssh')
      assert.equal(await panel.getByText('设备已就绪。').count(), 0)
      const ids = []
      await page.route('**/api/v2/enroll-ssh', (r) => {
        const body = r.request().postDataJSON()
        assert.equal(body.address, '192.0.2.32')
        ids.push(body.credential.operationId)
        return ids.length === 1
          ? r.fulfill({ status: 409, json: { detail: '合成认证拒绝' } })
          : r.fulfill({ status: 201, json: { state: 'online', targetId: 'east', catalogEmpty: true } })
      })
      await submit.click()
      await enrollment.getByRole('alert').waitFor()
      assert.equal(await address.inputValue(), '192.0.2.32')
      assert.equal(await user.inputValue(), 'fixture-user')
      assert.equal(await password.inputValue(), '')
      await password.fill('synthetic-retry')
      await submit.click()
      await panel.getByText('设备已就绪。', { exact: true }).waitFor()
      assert.equal(ids.length, 2)
      assert.notEqual(ids[0], ids[1])
      assert.equal(commandWrites.length + lifecycleWrites.length, 0)
    }),
  )

for (const width of [375, 1280])
  test('service update cancels old transcript reads until replacement target versions ' + width, async () => {
    let held = false
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, controls, publish } = ctx
        page.setDefaultTimeout(9000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await sessionRow('项目 A').click()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        const editor = page.getByLabel('会话消息输入')
        await editor.fill('升级时的未发送草稿')
        const old = controls.eventSocket
        await page.evaluate(() => {
          const original = window.fetch.bind(window)
          window.historyProbe = { reads: 0 }
          window.fetch = (path, init) => {
            if (!String(path).includes('/threads/shared/transcript?')) return original(path, init)
            const probe = window.historyProbe
            probe.reads++
            if (probe.reads > 1) return original(path, init)
            probe.signal = init.signal
            return new Promise((resolve) => {
              probe.release = () =>
                resolve(
                  Response.json({
                    targetId: 'east',
                    threadId: 'shared',
                    epoch: 'east-epoch',
                    turns: [
                      {
                        id: 'obsolete',
                        status: 'completed',
                        items: [{ id: 'obsolete', type: 'agentMessage', text: '过期的更新前正文' }],
                      },
                    ],
                  }),
                )
            })
          }
        })
        // Start an actual history read. A directory update does not reload chat.
        await page.getByRole('button', { name: '加载更早消息', exact: true }).click()
        await page.waitForFunction(() => !!window.historyProbe.signal)
        held = true
        const targetsRead = page.waitForResponse('**/targets')
        old.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
        await page.getByText('服务更新中，正在自动重连…', { exact: true }).waitFor()
        await targetsRead
        assert.equal(await page.evaluate(() => window.historyProbe.signal.aborted), true)
        await page.evaluate(() => window.historyProbe.release())
        const deadline = Date.now() + 7000
        while (controls.eventSocket === old && Date.now() < deadline) await page.waitForTimeout(50)
        assert.notEqual(controls.eventSocket, old)
        assert.equal(await page.evaluate(() => window.historyProbe.reads), 1)
        assert.equal(await page.getByText('过期的更新前正文').count(), 0)
        const resumed = page.waitForResponse('**/threads/shared/transcript*')
        held = false
        publish()
        await resumed
        assert.equal(await editor.inputValue(), '升级时的未发送草稿')
        assert.equal(ctx.commandWrites.length + ctx.lifecycleWrites.length, 0)
      },
      { holdVersions: () => held, viewport: { width, height: 800 } },
    )
  })

for (const width of [375, 1280])
  test('service update suspends message clocks until replacement target versions ' + width, async () => {
    let held = false
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, publish, a2, sessionRow } = ctx
        page.setDefaultTimeout(9000)
        Object.assign(a2, { status: 'notLoaded', attached: false, lastInputAt: null })
        ctx.updateAttention(false, undefined, false)
        await page.addInitScript(() => {
          const original = window.fetch.bind(window)
          window.clockProbe = { reads: 0 }
          window.fetch = (path, init) => {
            if (!String(path).includes('/auxiliary-id/message-time')) return original(path, init)
            const probe = window.clockProbe
            if (++probe.reads > 1) return original(path, init)
            probe.signal = init.signal
            return new Promise((resolve) => {
              probe.release = () =>
                resolve(
                  Response.json({
                    targetId: 'east',
                    threadId: 'auxiliary-id',
                    epoch: 'east-epoch',
                    lastMessageAt: 123,
                  }),
                )
            })
          }
        })
        await loginWorkspace(ctx)
        await page.getByLabel('会话排序', { exact: true }).selectOption('message-recent')
        await page.waitForFunction(() => !!window.clockProbe.signal)
        const old = controls.eventSocket
        held = true
        old.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
        await page.getByText('服务更新中，正在自动重连…', { exact: true }).waitFor()
        assert.equal(await page.evaluate(() => window.clockProbe.signal.aborted), true)
        await page.evaluate(() => window.clockProbe.release())
        const deadline = Date.now() + 7000
        while (controls.eventSocket === old && Date.now() < deadline) await page.waitForTimeout(50)
        assert.notEqual(controls.eventSocket, old)
        assert.equal(await page.evaluate(() => window.clockProbe.reads), 1)
        held = false
        publish()
        const clock = sessionRow('辅助项目').locator('.time time')
        await clock.waitFor()
        assert.equal(await clock.getAttribute('datetime'), new Date(1700000000 * 1000).toISOString())
        assert.equal(await page.evaluate(() => window.clockProbe.reads), 2)
        assert.equal(ctx.commandWrites.length + ctx.lifecycleWrites.length, 0)
      },
      { holdVersions: () => held, viewport: { width, height: 800 } },
    )
  })

test('NS14 creation loads models on open and discards stale choices on target change', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await loginWorkspace(ctx)
    await ctx.sessionRow('项目 A').locator('.thread-row').click()
    await page.getByRole('heading', { name: '项目 A', exact: true }).waitFor()
    const requests = []
    let unavailable = true
    await page.route('**/targets/*/models?*', async (route) => {
      const url = new URL(route.request().url())
      requests.push(url.searchParams.get('epoch'))
      if (unavailable) return route.fulfill({ status: 503, json: { detail: 'fixture' } })
      return route.fallback()
    })
    await page.getByRole('button', { name: '新建会话', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: '新建会话' })
    const retry = dialog.getByRole('button', { name: '重试' })
    await retry.waitFor()
    assert.ok(requests.length && requests.every((epoch) => epoch === 'east-epoch'))
    unavailable = false
    requests.length = 0
    await retry.click()
    const model = dialog.getByLabel('初始模型')
    await model.selectOption('fixture-next')
    await dialog.getByLabel('推理强度').selectOption('high')
    await dialog.getByLabel('新建会话连接').selectOption('west')
    await model.waitFor()
    assert.deepEqual(requests, ['east-epoch', 'west-epoch'])
    assert.equal(await model.inputValue(), '')
    assert.ok(await dialog.getByLabel('推理强度').isDisabled())
    assert.equal(ctx.lifecycleWrites.length, 0)
    assert.equal(ctx.settingsWrites.length, 0)
  })
})

test('delivery: a live failure remains a single plain-text bubble after the next turn', () =>
  withWorkspaceFixture(async (ctx) => {
    const { controls, page, sessionRow, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.transcript .message').first().waitFor()
    const failure = {
      id: 'turn',
      status: 'failed',
      failureMessage:
        'upstream failed <b>fixture</b>\n' + '说明'.repeat(170) + ' https://openai.com/example. Continue.',
      items: [],
    }
    sendLiveFrame(controls, true, [failure])
    const bubble = page.locator('.turn-failure')
    await bubble.waitFor()
    assert.equal(await bubble.innerText(), failure.failureMessage)
    assert.equal(await bubble.locator('b').count(), 0)
    sendLiveFrame(controls, false, [
      failure,
      {
        id: 'next',
        status: 'completed',
        items: [{ id: 'answer', type: 'agentMessage', text: '下一轮已完成' }],
      },
    ])
    await page.getByText('下一轮已完成', { exact: true }).waitFor()
    assert.equal(await bubble.count(), 1)
    assert.equal(commandWrites.length, 0)
  }))
