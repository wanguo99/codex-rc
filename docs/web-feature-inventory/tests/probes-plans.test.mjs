import { active, assert, button, test } from './harness.mjs'
import { gone, phone, swipe, tick, workbench } from './workbench.mjs'

const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })

const details = async ({ page, a, versions }) => {
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  await page.route('**/targets/east/threads/shared/details*', (route) =>
    route.fulfill({
      json: { ...scope, thread: a, children: { items: [] }, goal: { goal: null } },
    }),
  )
}

test('手机任务目标与子智能体独立遮罩退出，焦点回到更多操作，不提交变更', () =>
  workbench(
    async ({ page: p, open, commandWrites, lifecycleWrites }) => {
      await open()
      const trigger = button(p, '当前会话更多操作')
      for (const name of ['任务目标', '子智能体']) {
        await trigger.tap()
        await button(dialog(p, '会话管理').locator('.interactions'), name).tap()
        const panel = dialog(p, name)
        await panel
          .getByText(name === '任务目标' ? /暂无|还没有|尚未|创建目标/ : /暂无子智能体/)
          .first()
          .waitFor()
        if (name === '任务目标') {
          await button(panel, '创建目标').tap()
          await panel.getByLabel('目标内容').fill('临时示例，不提交')
        }
        await p
          .locator('.modal-scrim')
          .filter({ has: panel })
          .tap({ position: { x: 3, y: 3 } })
        // CHECK probe-tasks-touch-dismiss
        await gone(panel)
        await active(trigger)
        assert.equal(await dialog(p, '会话管理').count(), 0)
        assert.deepEqual([commandWrites, lifecycleWrites], [[], []])
      }
    },
    phone,
    details,
  ))

test('手机工作计划打开时不生成会话菜单预览，左扫完成或点更多操作才替换计划浮层', () =>
  workbench(
    async ({ page: p, open, commandWrites, input }) => {
      await open()
      const plan = dialog(p, '工作计划')
      const title = p.locator('.chat-heading')
      const toggle = button(p.locator('.chat-header'), '工作计划')
      const menu = dialog(p, '会话管理')
      await input.fill('计划外的草稿')
      await toggle.tap()
      await button(plan, '缩小工作计划').tap()
      assert.equal(await button(p, '展开导航侧栏').count(), 0)
      const origin = await title.evaluate((el) => {
        const rect = el.getBoundingClientRect()
        const x = rect.left + rect.width * 0.75
        const y = rect.top + Math.min(10, rect.height / 2)
        return el.contains(document.elementFromPoint(x, y)) ? x : null
      })
      assert.ok(origin > 100)
      await swipe(title, origin, -92, 0, 'hold')
      await tick(p)
      // CHECK probe-plan-swipe-preview
      assert.equal(await p.locator('.workspace').getAttribute('data-swipe'), 'menu')
      assert.equal(await p.locator('[aria-label="会话管理"]').count(), 0)
      assert.ok(await plan.isVisible())
      await title.dispatchEvent('touchcancel')
      await p.waitForFunction(() => !document.querySelector('.workspace').hasAttribute('data-swipe'))
      assert.ok(await plan.isVisible())
      await swipe(title, origin, -92)
      // CHECK probe-plan-swipe-menu
      await menu.waitFor()
      await gone(plan)
      assert.equal(await p.locator('.plan-layer').count(), 0)
      await p.keyboard.press('Escape')
      await gone(menu)
      assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
      await toggle.tap()
      await button(plan, '缩小工作计划').tap()
      await button(p, '当前会话更多操作').tap()
      // CHECK probe-plan-tap-menu
      await menu.waitFor()
      assert.equal(await p.locator('.plan-layer').count(), 0)
      await p.keyboard.press('Escape')
      await gone(menu)
      assert.equal(await input.inputValue(), '计划外的草稿')
      assert.deepEqual(commandWrites, [])
    },
    phone,
    details,
  ))
