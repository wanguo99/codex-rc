import { assert, button, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

for (const viewport of [phone.viewport, { width: 720, height: 390 }]) {
  test('mobile send, append and confirmed stop by direct taps ' + viewport.width, () =>
    workbench(
      async ({ page: p, open, input, commandWrites }) => {
        await open()
        const stop = p.locator('.composer-stop:enabled')
        for (const text of ['开始', '补充']) {
          await input.fill(text)
          await Promise.all([
            p.waitForResponse('**/threads/shared/messages'),
            p.locator('button.send:enabled').tap(),
          ])
          await stop.waitFor()
        }
        // CHECK delivery-mobile
        assert.deepEqual(
          commandWrites.map(({ body }) => [body.text, body.expectedTurnId]),
          [
            ['开始', null],
            ['补充', 'fixture-active'],
          ],
        )
        await stop.tap()
        const modal = p.getByRole('dialog', { name: '停止当前任务？' })
        await button(modal, '取消').tap()
        await gone(modal)
        assert.equal(commandWrites.length, 2)
        await stop.tap()
        await button(modal, '确认停止').tap()
        await gone(modal)
        await gone(p.locator('.composer-stop'))
        // CHECK delivery-stop-touch
        assert.equal(commandWrites.length, 3)
        assert.equal(commandWrites.at(-1).action, 'interrupt')
        assert.equal(commandWrites.at(-1).body.expectedTurnId, 'fixture-active')
      },
      { ...phone, viewport },
    ),
  )
}

test('removing the original target during manual retry retires the dialog, draft and actions', () =>
  workbench(async ({ page: p, open, input, controls, commandWrites }) => {
    await open()
    controls.rejectNext = true
    await input.fill('绑定的消息')
    await p.locator('button.send:enabled').click()
    await button(p, '发送失败').click()
    const retry = p.getByRole('dialog', { name: '重新发送消息？' })
    await retry.waitFor()
    controls.setTargetConnection('east', 'offline')
    // CHECK delivery-retry-dismiss
    await gone(retry)
    await gone(button(p, '发送失败'))
    assert.equal(commandWrites.length, 1)
  }))

test('clearing the browser data removes rejected preview and prevents its reuse on reopen', () =>
  workbench(async ({ page: p, open, input, controls, commandWrites }) => {
    await open()
    controls.rejectNext = true
    await input.fill('模拟失败待清除')
    await p.locator('button.send:enabled').click()
    const failed = button(p, '发送失败')
    await failed.waitFor()
    await p.locator('.attach-button:enabled').waitFor()
    await button(p, /用户账户菜单$/).click()
    await p.getByRole('menuitem', { name: '用户资料' }).click()
    const profile = p.getByRole('dialog', { name: '用户资料' })
    p.once('dialog', (d) => d.accept())
    await button(profile, '清除本设备界面数据').click()
    await profile.getByRole('status').waitFor()
    await button(profile, '关闭用户资料').click()
    await open()
    await p.locator('.attach-button:enabled').waitFor()
    // CHECK delivery-clear
    assert.equal(await failed.count(), 0)
    assert.equal(await p.getByText('模拟失败待清除').count(), 0)
    assert.equal(commandWrites.length, 1)
  }))

test('declined and unknown interruption receipts preserve the active native turn with no replay', () =>
  workbench(
    async ({ page: p, input, open, controls, commandWrites }) => {
      await open()
      await p.locator('.composer-stop:enabled').waitFor()
      for (const key of ['rejectNext', 'loseNext']) {
        controls[key] = true
        await input.press('Escape')
        await Promise.all([
          p.waitForResponse('**/targets/east/threads/shared/interrupt'),
          button(p, '确认停止').press('Enter'),
        ])
        if (key === 'rejectNext') {
          // CHECK delivery-stop-rejected
          await p.locator('.composer-stop:enabled').waitFor()
          assert.equal(commandWrites.length, 1)
        } else {
          await button(p, '核对操作').waitFor()
          await input.press('Escape')
          await tick(p)
          // CHECK delivery-stop-unknown
          assert.ok(await p.locator('.composer-stop').isDisabled())
          assert.equal(await button(p, '确认停止').count(), 0)
        }
      }
      assert.deepEqual(
        commandWrites.map(({ body }) => body.expectedTurnId),
        ['task', 'task'],
      )
      assert.notEqual(commandWrites[0].body.operationId, commandWrites[1].body.operationId)
    },
    {},
    ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'task' }),
  ))

test('ordinary serial messages follow same-turn version updates while explicit retries never opt in', () =>
  workbench(
    async ({ page: p, input, open, controls, commandWrites }) => {
      await open()
      const revised = { serialMessages: true, inputVersion: 'b'.repeat(64) }
      await input.fill('同轮次追加')
      await p.locator('button.send:enabled').waitFor()
      await p.route('**/targets/east/threads/shared/control', (route) => {
        controls.controlStatusOverride = revised
        return route.fallback()
      })
      controls.rejectNext = true
      await input.press('Enter')
      await p.locator('.attach-button:enabled').waitFor()
      await button(p, '发送失败').click()
      await button(p, '重新发送').click()
      await p.locator('.message.user[data-message-key]').filter({ hasText: '同轮次追加' }).waitFor()
      // CHECK delivery-same
      assert.deepEqual(
        commandWrites.map(({ body }) => [body.expectedTurnId, body.inputVersion, body.followCurrent]),
        [
          ['task', revised.inputVersion, true],
          ['task', revised.inputVersion, undefined],
        ],
      )
    },
    {},
    ({ a, controls }) => {
      Object.assign(a, { status: 'active', activeTurnId: 'task' })
      controls.controlStatusOverride = { serialMessages: true, inputVersion: 'a'.repeat(64) }
    },
  ))
