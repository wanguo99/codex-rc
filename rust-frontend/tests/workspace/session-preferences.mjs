import assert from 'node:assert/strict'
import { openSessionMenu, sessionActionList } from '../session-inspection.mjs'
import test from 'node:test'
import { sendLiveFrame } from '../live-transcript.mjs'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

for (const automatic of [true, false])
  test('appearance: session mute, default=' + automatic, async () => {
    const personal = {
      revision: 1,
      settings: { autoInteractionPopup: automatic, popupExceptions: [], mutedSessions: [] },
    }
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, updateAttention, interactionWrites } = ctx
        updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const menu = page.getByRole('dialog', { name: '会话管理' })
        const toggle = sessionActionList(menu).getByRole('button', { name: '会话勿扰', exact: true })
        const open = async () => {
          await openSessionMenu(page)
          await toggle.waitFor()
        }
        const close = () => menu.getByRole('button', { name: '关闭会话管理' }).click()
        const entry = sessionRow('项目 B')
        const west = [{ target: 'west', threadId: 'shared' }]
        for (const muted of [false, true]) {
          await entry.locator('.row-more').click()
          const panel = entry.locator('.row-quick-actions')
          await panel.getByRole('button', { name: muted ? '取消勿扰' : '勿扰', exact: true }).click()
          await entry.getByLabel('已勿扰').waitFor({ state: muted ? 'detached' : 'visible', timeout: 3000 })
          assert.equal(await panel.count(), 0)
          assert.deepEqual(personal.settings.mutedSessions, muted ? [] : west)
        }
        await sessionRow('项目 B').locator('.thread-row').click()
        await open()
        assert.equal(await menu.getByText(/此会话弹窗/).count(), 0)
        await close()
        assert.deepEqual(personal.settings.mutedSessions, [])
        await sessionRow('项目 A').locator('.thread-row').click()
        await open()
        assert.equal(await toggle.getAttribute('aria-pressed'), 'false')
        await close()
        updateAttention(true)
        const stack = page.locator('.interaction-window-stack')
        const approve = stack.getByRole('button', { name: '同意本次', exact: true })
        if (!automatic) {
          await sessionRow('项目 B').locator('.thread-row').click()
          await page
            .getByRole('group', { name: '待处理交互', exact: true })
            .getByText('合成审批', { exact: true })
            .waitFor({ timeout: 5000 })
          assert.equal(await approve.count(), 0)
        } else await approve.waitFor({ timeout: 5000 })
        await entry.locator('.row-more').click()
        await entry.getByRole('button', { name: '勿扰', exact: true }).click()
        await entry.getByLabel('已勿扰').waitFor()
        await page.locator('.reader-inline-interaction, .interaction-window-stack').waitFor({
          state: 'detached',
        })
        await entry.locator('.row-more').click()
        await entry.getByRole('button', { name: '取消勿扰', exact: true }).click()
        if (!automatic)
          await page.locator('.reader-inline-interaction').getByText('合成审批', { exact: true }).waitFor()
        else await approve.waitFor({ timeout: 5000 })
        updateAttention(false)
        await approve.waitFor({ state: 'detached' })
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '系统设置' })
        await dialog.getByRole('tab', { name: '交互', exact: true }).click()
        assert.equal(await dialog.getByText(/管理例外会话/).count(), 0)
        await dialog.getByRole('tab', { name: '通知', exact: true }).click()
        await dialog.getByRole('switch', { name: '系统推送跟随交互弹窗范围' }).check()
        await dialog.getByRole('button', { name: '保存设置' }).click()
        await dialog.getByText('已保存', { exact: true }).waitFor()
        assert.equal(personal.settings.pushFollowsPopup, true)
        assert.equal(interactionWrites.length, 0)
      },
      { personal },
    )
  })

test('appearance: remote mute changes close popups and survive an old settings dialog', async () => {
  const personal = { revision: 1, settings: { mutedSessions: [] } }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, sessionRow, interactionWrites } = ctx
      await loginWorkspace(ctx)
      const entry = sessionRow('项目 B')
      const popup = page.locator('.interaction-window-stack')
      await popup.getByRole('button', { name: '同意本次', exact: true }).waitFor()
      const change = (mutedSessions) => {
        personal.settings.mutedSessions = mutedSessions
        controls.eventSocket.send(
          JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision: ++personal.revision }),
        )
      }
      const west = [{ target: 'west', threadId: 'shared' }]
      change(west)
      await entry.getByLabel('已勿扰').waitFor()
      await popup.waitFor({ state: 'detached' })
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      const save = dialog.getByRole('button', { name: '保存设置' })
      await save.waitFor()
      change([])
      await entry.locator('.bell').waitFor({ state: 'detached' })
      await save.click()
      await dialog.getByText(/其他设备已修改设置/).waitFor()
      assert.deepEqual(personal.settings.mutedSessions, [])
      assert.equal(personal.revision, 3)
      assert.equal(interactionWrites.length, 0)
      await dialog.getByRole('button', { name: '关闭设置' }).click()
      await popup.getByRole('button', { name: '同意本次', exact: true }).waitFor()
    },
    { personal },
  )
})

test('appearance: mute closes manual alerts and keeps live text and native requests available', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, sessionRow, a, b, menu, interactionWrites, commandWrites } = ctx
      a.lastAgentVersion = b.lastAgentVersion = 'a'.repeat(24)
      b.lastMessage = { role: 'agent', preview: '合成列表预览' }
      await loginWorkspace(ctx)
      const entry = sessionRow('项目 B')
      const stack = page.locator('.interaction-window-stack')
      const approve = stack.getByRole('button', { name: '同意本次', exact: true })
      await approve.waitFor()
      const badge = page.locator('.rail-badge')
      await badge.waitFor()
      await entry.getByLabel('未读消息').waitFor()
      await entry.getByText('合成列表预览').waitFor()
      await entry.getByRole('button', { name: '快捷处理 项目 B' }).click()
      await entry.locator('.row-more').click()
      await entry.getByRole('button', { name: '勿扰', exact: true }).click()
      await entry.getByLabel('已勿扰').waitFor()
      await stack.waitFor({ state: 'detached' })
      const hints = entry.locator('.red-dot, .unread-dot, .quick-key, .waiting, .thread-preview')
      assert.equal(await hints.count(), 0)
      assert.equal(await badge.count(), 0)
      await sessionRow('项目 A').getByLabel('未读消息').waitFor()
      assert.equal(await sessionRow('项目 A').getByLabel('已勿扰').count(), 0)
      assert.deepEqual(personal.settings.mutedSessions, [{ target: 'west', threadId: 'shared' }])
      await entry.locator('.thread-row').click()
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await controls.waitForLiveSelection('west', b.id)
      // The west history already finalized 'turn'. A new reply must use a fresh turn.
      sendLiveFrame(controls, true, [
        {
          id: 'new-while-muted',
          status: 'inProgress',
          items: [{ id: 'reply-while-muted', type: 'agentMessage', text: '勿扰期间的实时正文' }],
        },
      ])
      await page.locator('.transcript').getByText('勿扰期间的实时正文').waitFor()
      assert.equal(await page.locator('.reader-inline-interaction, .header-interaction-link').count(), 0)
      assert.equal(await page.locator('.chat-header .waiting, .interaction-window-stack').count(), 0)
      const actions = sessionActionList(await openSessionMenu(page))
      const mute = actions.getByRole('button', { name: '会话勿扰', exact: true })
      assert.equal(await mute.getAttribute('aria-pressed'), 'true')
      await mute.click()
      await entry.getByLabel('已勿扰').waitFor({ state: 'detached' })
      await menu.getByRole('button', { name: '关闭会话管理' }).click()
      await entry.getByLabel('等待交互').waitFor()
      await approve.waitFor({ timeout: 5000 })
      assert.deepEqual(personal.settings.mutedSessions, [])
      assert.equal(interactionWrites.length, 0)
      assert.equal(commandWrites.length, 0)
    },
    { personal },
  )
})

test('appearance: independent status fields persist without model or quota', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByRole('tab', { name: '状态', exact: true }).click()
      for (const name of ['模型', '权限', '重置时间', '账户额度', '上下文', 'Git 分支', '连接状态']) {
        await dialog.getByRole('checkbox', { name, exact: true }).uncheck()
      }
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      assert.equal(await dialog.getByRole('tab', { name: '状态' }).getAttribute('aria-selected'), 'true')
      const permission = dialog.getByRole('checkbox', { name: '权限', exact: true })
      await permission.check()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      assert.ok(await dialog.getByRole('button', { name: '保存设置', exact: true }).isEnabled())
      await dialog.getByText('已保存', { exact: true }).waitFor({ state: 'detached', timeout: 4000 })
      assert.equal(personal.revision, 2)
      assert.ok(personal.settings.statusFields.includes('permission'))
      await permission.uncheck()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
      await dialog.waitFor({ state: 'detached' })
      assert.deepEqual(personal.settings.statusFields, ['effort', 'resetCountdown'])
      await sessionRow('项目 A').click()
      const strip = page.locator('.session-status-bar')
      await strip.locator('.quota-reset-control').filter({ hasText: '剩余' }).waitFor()
      assert.doesNotMatch(await strip.innerText(), /权限|额度|\d+:\d+/)
      assert.equal(await strip.getByRole('button', { name: /推理强度/ }).count(), 1)
    },
    { personal },
  )
})

test('chat: model defaults stay visible without sending implicit effort or clearing the tier', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, settingsWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    await page.getByRole('button', { name: '推理强度：默认' }).click()
    const dialog = page.getByRole('dialog', { name: '模型与权限设置' })
    const effort = dialog.getByRole('combobox', { name: '推理强度' })
    await effort.locator('option[value="medium"]').waitFor({ state: 'attached' })
    assert.equal(await effort.evaluate((el) => el.selectedOptions[0]?.text), '默认')
    assert.equal(await effort.inputValue(), '')
    assert.equal(settingsWrites.length, 0)
    await dialog.getByRole('button', { name: '应用模型' }).click()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(settingsWrites.length, 1)
    assert.equal(settingsWrites[0].model, 'fixture-model')
    assert.ok(!('effort' in settingsWrites[0]))
    assert.ok(!('serviceTier' in settingsWrites[0]))
  })
})

test('chat: missing model choices keep current values readable without inventing settings', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, a, settingsWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    a.model = 'retired-model'
    a.reasoningEffort = 'low'
    await page.route('**/threads/shared/models*', (route) =>
      route.fulfill({
        json: {
          available: true,
          provider: 'fixture',
          items: [{ model: 'fixture-model', supportedReasoningEfforts: null, serviceTiers: null }],
        },
      }),
    )
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    await page.getByRole('button', { name: '模型与权限：retired-model' }).click()
    const dialog = page.getByRole('dialog', { name: '模型与权限设置' })
    const apply = dialog.getByRole('button', { name: '应用模型' })
    const model = dialog.getByRole('combobox', { name: '模型', exact: true })
    const effort = dialog.getByRole('combobox', { name: '推理强度' })
    await model.locator('option[value="fixture-model"]').waitFor({ state: 'attached' })
    assert.ok(await apply.isDisabled())
    assert.match(await model.evaluate((el) => el.selectedOptions[0]?.text), /retired-model/)
    assert.match(await effort.evaluate((el) => el.selectedOptions[0]?.text), /low/)
    await model.selectOption('fixture-model')
    assert.ok(await effort.isDisabled())
    assert.equal(await effort.evaluate((el) => el.selectedOptions[0]?.text), '默认')
    assert.equal(settingsWrites.length, 0)
    await apply.click()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(settingsWrites.length, 1)
    assert.equal(settingsWrites[0].model, 'fixture-model')
    assert.ok(!('effort' in settingsWrites[0]))
    assert.ok(!('serviceTier' in settingsWrites[0]))
  })
})

test('chat: explicitly turning off Fast still clears an active tier', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, a, settingsWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    a.model = 'fixture-next'
    a.serviceTier = 'fast'
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    await page.getByRole('button', { name: '模型与权限：fixture-next' }).click()
    const dialog = page.getByRole('dialog', { name: '模型与权限设置' })
    await dialog.getByRole('switch', { name: 'Fast', checked: true }).click()
    assert.equal(settingsWrites.length, 0)
    await dialog.getByRole('button', { name: '应用模型' }).click()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(settingsWrites.length, 1)
    assert.equal(settingsWrites[0].serviceTier, null)
    assert.ok(!('effort' in settingsWrites[0]))
  })
})

test('chat: quota countdown fits a phone and recalculates on foreground', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, updateAttention } = ctx
    updateAttention(false, undefined, false)
    await page.setViewportSize({ width: 375, height: 750 })
    await loginWorkspace(ctx)
    const deadline = 2000000000 * 1000
    await page.clock.setFixedTime(new Date(deadline - 4800000))
    await sessionRow('项目 A').click()
    await page.locator('.status-fold').click()
    const reset = page.locator('.quota-reset-control')
    await reset.filter({ hasText: '（剩余1h 20m）' }).waitFor()
    assert.match(await reset.innerText(), /7d .* \(周[日一二三四五六]\) \d{2}:\d{2}（剩余7d 00h）/)
    assert.ok(
      await reset.evaluate(
        (el) => el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth,
      ),
    )
    await page.clock.setFixedTime(new Date(deadline))
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await reset.filter({ hasText: '（待更新）' }).waitFor()
    assert.match(await reset.innerText(), /7d .*（剩余6d 22h）/)
    await page.getByRole('button', { name: /额度 75% · 60%/ }).click()
    const details = page.getByRole('dialog', { name: '账户额度', exact: true })
    await details.getByText('合成额度').waitFor()
    assert.match(await details.innerText(), /重置时间：\d{4}\/\d\d\/\d\d [0-2]\d:\d\d:\d\d/)
    assert.match(await details.innerText(), /更新于 [0-2]\d:\d\d:\d\d · 每 30 秒刷新/)
  })
})

test('preferences: a response beyond five seconds still applies without blocking the list', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, preferenceWrites, preferences, a, sessionRow } = ctx
    preferences.east.data.pins = [a.id]
    let reads = 0
    await page.route('**/targets/east/preferences', async (route) => {
      reads++
      await new Promise((resolve) => setTimeout(resolve, 5500))
      await route.fallback()
    })
    await loginWorkspace(ctx)
    const pinned = sessionRow('项目 A').getByTitle('已置顶')
    assert.equal(await pinned.count(), 0)
    await pinned.waitFor({ timeout: 8500 })
    assert.equal(await page.getByText(/会话偏好读取超时/).count(), 0)
    assert.equal(reads, 1)
    assert.equal(preferenceWrites.length, 0)
  }))

test('preferences: transient read contention recovers without repeating a mutation', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, preferenceWrites } = ctx
    let reads = 0
    await page.route('**/targets/east/preferences', (route) => {
      if (route.request().method() !== 'GET' || ++reads > 1) return route.fallback()
      return route.fulfill({
        status: 429,
        headers: { 'Retry-After': '1' },
        json: { detail: '偏好同步请求过多。' },
      })
    })
    const recovered = page.waitForResponse(
      (response) => response.url().endsWith('/targets/east/preferences') && response.status() === 200,
      { timeout: 8000 },
    )
    await loginWorkspace(ctx)
    await recovered
    assert.equal(reads, 2)
    assert.equal(await page.getByText(/偏好同步请求过多/).count(), 0)
    assert.equal(preferenceWrites.length, 0)
  }))

test('preferences: an early GET can recover after restart without replaying writes', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, preferenceWrites } = ctx
    let reads = 0
    await page.route('**/targets/east/preferences', (route) => {
      if (route.request().method() !== 'GET' || ++reads > 1) return route.fallback()
      return route.fulfill({
        status: 409,
        json: { detail: '请先连接此运行环境。', requestId: '11111111-2222-4333-8444-555555555555' },
      })
    })
    const ready = page.waitForResponse(
      (r) => r.url().endsWith('/targets/east/preferences') && r.status() === 200,
      { timeout: 8000 },
    )
    await loginWorkspace(ctx)
    await ready
    assert.equal(reads, 2)
    assert.equal(preferenceWrites.length, 0)
  }))

test('status: a secondary-only mobile selection wraps without losing permission or reset text', async () => {
  const statusFields = ['context', 'connection', 'permission', 'resetTime', 'resetCountdown']
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await page.setViewportSize({ width: 320, height: 680 })
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      const strip = page.locator('.session-status-bar')
      await strip.locator('.quota-reset-control').filter({ hasText: '剩余' }).waitFor()
      const permission = strip.getByRole('button', { name: /选择权限模式/ })
      for (const [width, height] of [
        [320, 680],
        [680, 320],
        [320, 680],
      ]) {
        await page.setViewportSize({ width, height })
        const boxes = await strip.evaluate(async (el) => {
          await document.fonts.ready
          await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
          return [...el.querySelectorAll('.status-control')].map((control) => {
            const { left, right, top, bottom } = control.getBoundingClientRect()
            return {
              top,
              bottom,
              fits: left >= 0 && right <= innerWidth && control.scrollWidth <= control.clientWidth + 1,
            }
          })
        })
        assert.equal(await strip.locator('.status-fold').count(), 0)
        assert.equal(boxes.length, 4)
        assert.ok(boxes.every((box) => box.fits && box.bottom > box.top))
        if (width === 320) assert.ok(boxes[3].top >= boxes[2].bottom)
        await permission.click({ trial: true })
      }
      assert.deepEqual(ctx.settingsWrites, [])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { personal: { revision: 1, settings: { statusFields } } },
  )
})
