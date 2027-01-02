import { active, assert, button, component, field, test } from './harness.mjs'
import { gone, phone, swipe, tick, workbench } from './workbench.mjs'
import { progress, sample } from './refresh-plan-progress.mjs'

const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const back = (p) => swipe(p.locator('.progress-body'), 64, 168)
const fixture = async (ctx) => {
  const { page, a, versions } = ctx
  a.proposalRevision = 'b'.repeat(64)
  ctx.requests = []
  await page.route('**/threads/shared/details?*', (r) => {
    ctx.requests.push(new URL(r.request().url()).searchParams.get('section'))
    return r.fulfill({
      json: {
        targetId: 'east',
        threadId: a.id,
        epoch: versions.east.epoch,
        thread: a,
        children: { items: [] },
        goal: { goal: null },
        proposal: { text: '演示方案', revision: a.proposalRevision, truncated: false },
      },
    })
  })
}

for (const mobile of [false, true]) {
  test((mobile ? '手机网格' : '桌面展开全部操作') + '和常用操作分别读取三个分区，关闭按钮均直接退出', () =>
    workbench(
      async ({ page: p, open, requests, commandWrites }) => {
        await open()
        const click = (target) => (mobile ? target.tap() : target.click())
        const trigger = button(p, '当前会话更多操作')
        const menu = dialog(p, '会话管理')
        for (const group of ['全部操作', '常用操作']) {
          for (const [name, section, text] of [
            ['工作计划', 'plan', '设置任务目标'],
            ['任务目标', 'goal', '创建目标'],
            ['子智能体', 'children', /暂无子智能体/],
          ]) {
            await click(trigger)
            const region = menu.getByRole('region', { name: group })
            if (!mobile && group === '全部操作') await button(region, '展开全部操作').click()
            await click(button(region, name))
            const panel = dialog(p, name)
            await panel.getByText(text).waitFor()
            // CHECK fresh-menu-task
            assert.deepEqual(requests.splice(0), [section])
            assert.equal(await menu.count(), 0)
            // CHECK fresh-menu-backdrop
            assert.equal(
              await p.locator('.session-menu-scrim[inert]').count(),
              section === 'children' ? 0 : 1,
            )
            await click(button(panel, '关闭' + name))
            await gone(panel)
            // CHECK fresh-menu-explicit-close
            assert.equal(await p.locator('.session-menu-scrim').count(), 0)
            await active(trigger)
          }
        }
        assert.deepEqual(commandWrites, [])
      },
      mobile ? phone : {},
      fixture,
    ),
  )
}

test('手机从输入区打开计划时向右退回聊天，从全部操作进入目标时返回原菜单按钮', () =>
  workbench(
    async ({ page: p, open, input, requests }) => {
      await open()
      const plan = dialog(p, '工作计划')
      const menu = dialog(p, '会话管理')
      const goal = dialog(p, '任务目标')
      await input.fill('保留输入内容')
      await button(p, '查看计划').tap()
      await button(plan, '设置任务目标').waitFor()
      await back(p)
      await gone(plan)
      // CHECK fresh-swipe-composer
      assert.equal(await p.locator('.session-menu-scrim').count(), 0)
      assert.equal(await input.inputValue(), '保留输入内容')
      await button(p, '当前会话更多操作').tap()
      const trigger = button(menu.locator('.all-actions'), '任务目标')
      await trigger.tap()
      await button(goal, '创建目标').waitFor()
      await back(p)
      await menu.waitFor()
      // CHECK fresh-swipe-goal-menu
      assert.ok(await trigger.evaluate((el) => document.activeElement === el))
      assert.deepEqual(requests, ['plan', 'goal'])
    },
    phone,
    fixture,
  ))

test('来源按钮在覆盖期间消失或被禁用时返回会话管理的关闭按钮', async (t) => {
  const p = await component(t, phone)
  for (const detached of [false, true]) {
    await p.evaluate(async () => {
      await window.mount('workspace/SessionMenuFrame.vue', { title: '演示', environment: '设备' })
      const button = document.createElement('button')
      button.textContent = '工作计划'
      document.querySelector('.session-menu-body').append(button)
      window.props.coveredBy = button
    })
    await p.locator('.session-menu-scrim[inert]').waitFor({ state: 'attached' })
    await p.evaluate((detached) => {
      const origin = window.props.coveredBy
      if (detached) origin.remove()
      else origin.disabled = true
      window.props.coveredBy = undefined
    }, detached)
    // CHECK fresh-menu-focus-fallback
    assert.ok(await button(p, '关闭会话管理').evaluate((el) => document.activeElement === el))
  }
})

test('任务侧滑只在可接受的目标和方向起步，快速、常规与取消分别按距离处理', async (t) => {
  const p = await component(t, { ...phone, reducedMotion: 'reduce' })
  await progress(p, { section: 'plan' })
  const panel = dialog(p, '工作计划')
  const body = panel.locator('.dialog-body')
  const state = () => p.locator('[data-swipe=task]').count()
  const count = async () => (await sample(p)).backs
  await button(panel, '设置任务目标').waitFor()
  for (const selector of ['.dialog-header', 'input', 'label', 'summary', 'button']) {
    await swipe(panel.locator(selector).first(), 68, 190, 0, 'hold')
    // CHECK fresh-swipe-protected
    assert.equal(await state(), 0)
  }
  await body.evaluate((el) => {
    const probe = document.createElement('div')
    probe.innerHTML =
      '<select></select><textarea></textarea><a href="#"></a><i contenteditable></i><i role="slider"></i><div style="width:20px;overflow-x:auto"><div style="width:90px;min-width:90px">横向</div></div>'
    probe.id = 'test-controls'
    el.append(probe)
  })
  for (const el of await p.locator('#test-controls > *').all()) {
    await swipe(el, 68, 190, 0, 'hold')
    // CHECK fresh-swipe-controls
    assert.equal(await state(), 0, await el.evaluate((e) => e.outerHTML))
  }
  await p.locator('.task-title').evaluate((el) => {
    const range = document.createRange()
    range.selectNodeContents(el)
    const selection = window.getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
  })
  await swipe(body, 68, 190, 0, 'hold')
  // CHECK fresh-swipe-selection
  assert.equal(await state(), 0)
  await p.evaluate(() => getSelection().removeAllRanges())
  for (const [x, dx, dy] of [
    [12, 150, 0],
    [372, 170, 0],
    [64, -184, 0],
    [64, 16, 0],
    [64, 120, 98],
  ]) {
    await swipe(body, x, dx, dy, 'hold')
    // CHECK fresh-swipe-margins
    assert.equal(await state(), 0)
  }
  await swipe(body, 68, 47)
  await tick(p)
  await swipe(body, 68, 100, 0, 'touchend', 500)
  await tick(p)
  // CHECK fresh-swipe-short
  assert.equal(await count(), 0)
  await swipe(body, 68, 48, 0, 'touchend', 70)
  await tick(p)
  // CHECK fresh-swipe-fast
  assert.equal(await count(), 1)
  await swipe(body, 68, 102, 0, 'touchend', 500)
  await tick(p)
  // CHECK fresh-swipe-slow
  assert.equal(await count(), 2)
  await swipe(body, 68, 160)
  await tick(p)
  // CHECK fresh-swipe-reduced
  assert.equal(await count(), 3)
})

test('浮窗滑动按可见边界计算进度，临时锁定中止进行中的手势，取消清理样式', async (t) => {
  const p = await component(t, phone)
  await progress(p, { section: 'plan' })
  const panel = dialog(p, '工作计划')
  const body = panel.locator('.dialog-body')
  const frame = p.locator('#app')
  const distance = await panel.evaluate((el) => innerWidth - el.getBoundingClientRect().left)
  await swipe(body, 60, 164, 0, 'hold')
  const values = () =>
    frame.evaluate((el) =>
      ['--task-width', '--swipe', '--slide-time'].map((key) => el.style.getPropertyValue(key)),
    )
  const [width, travel] = await values()
  // CHECK fresh-swipe-progress
  assert.equal(width, distance + 'px')
  assert.ok(Math.abs(Number(travel) - (1 - 82 / distance)) < 0.0001)
  await p.evaluate(() => (window.props.mode.changing = true))
  // CHECK fresh-swipe-invalidate
  assert.deepEqual(await values(), ['', '', ''])
  await p.evaluate(() => (window.props.mode.changing = false))
  await swipe(body, 60, 164, 0, 'hold')
  await body.dispatchEvent('touchcancel')
  // CHECK fresh-swipe-cancel
  assert.deepEqual((await values()).slice(1), ['1', '160ms'])
  await p.waitForFunction(() => !document.getElementById('app').dataset.swipe)
  assert.deepEqual(await values(), ['', '', ''])
  await swipe(body, 60, 164)
  // CHECK fresh-swipe-finish
  assert.equal((await values())[2], Math.round(210 * (1 - 82 / distance)) + 'ms')
  await swipe(body, 60, 174)
  await p.waitForFunction(() => sample.backs === 1)
  assert.equal((await sample(p)).backs, 1)
})

test('目标进入计划，再从方案预览退回原目标时逐层重读，不以旧草稿取代最新数据', async (t) => {
  const p = await component(t, { ...phone, reducedMotion: 'reduce' })
  await progress(p, { empty: true })
  await button(p, '查看工作计划').click()
  await button(p, '设置任务目标').click()
  const text = field(p, '目标内容')
  await text.waitFor()
  assert.equal(await text.inputValue(), '方案草稿')
  await back(p)
  await button(p, '设置任务目标').waitFor()
  // CHECK fresh-trail-first
  assert.deepEqual((await sample(p)).reads, ['goal', 'plan', 'goal', 'plan'])
  await p.evaluate(() => (sample.info.goal = { objective: '已更新的目标', status: 'paused', updatedAt: 45 }))
  await back(p)
  await p.getByText('已更新的目标').waitFor()
  // CHECK fresh-trail-second
  assert.deepEqual((await sample(p)).reads, ['goal', 'plan', 'goal', 'plan', 'goal'])
  assert.equal(await text.count(), 0)
  await back(p)
  await tick(p)
  // CHECK fresh-trail-root
  assert.equal((await sample(p)).backs, 1)
})

test('明确切回上一分区会弹出栈顶，编辑或确认中的目标不接受滑动，取消后可回到来源', async (t) => {
  const p = await component(t, { ...phone, reducedMotion: 'reduce' })
  await progress(p, { data: { proposal: null } })
  await button(p, '查看工作计划').click()
  await button(p, '查看任务目标').click()
  for (const name of ['暂停目标', '清除目标', '重新制定目标']) {
    await button(p, name).click()
    await back(p)
    await tick(p)
    // CHECK fresh-trail-edit
    assert.equal((await sample(p)).backs, 0)
    assert.ok(await button(p, '取消').isVisible())
    await button(p, '取消').click()
  }
  await back(p)
  await tick(p)
  const state = await sample(p)
  // CHECK fresh-trail-pop
  assert.deepEqual([state.backs, state.reads], [1, ['goal', 'plan', 'goal']])
})

test('未标识版本的折叠项不继承手动状态，退出并重开计划也不保留浮窗坐标或开合记录', async (t) => {
  const p = await component(t)
  const options = {
    section: 'plan',
    data: {
      proposal: { text: '无修订的方案', truncated: false },
      plan: { turnId: 't', steps: [{ step: '一步', status: 'completed' }] },
    },
  }
  const open = () =>
    p
      .locator('details')
      .filter({ hasText: '最新方案' })
      .evaluate((el) => el.open)
  await progress(p, options)
  const plan = dialog(p, '工作计划')
  await plan.press('ArrowLeft')
  await p.getByText('最新方案', { exact: true }).click()
  assert.equal(await open(), true)
  await button(p, '查看任务目标').click()
  await button(p, '查看工作计划').click()
  // CHECK fresh-trail-no-id
  assert.equal(await open(), false)
  assert.equal(
    await p.locator('.plan-layer').evaluate((el) => el.style.getPropertyValue('--plan-x') !== ''),
    true,
  )
  await p.getByText('全部阶段', { exact: true }).click()
  await tick(p)
  await progress(p, options)
  // CHECK fresh-trail-reset
  assert.equal(await p.locator('.plan-layer').evaluate((el) => el.style.getPropertyValue('--plan-x')), '')
  assert.ok(await p.getByText('一步', { exact: true }).isVisible())
})

test('没有手机聊天返回入口时不可侧滑，子智能体不使用计划目标的内部返回栈', async (t) => {
  const p = await component(t, phone)
  for (const section of ['goal', 'plan', 'children']) {
    await progress(p, { section, data: { hasChildren: true, children: [] } })
    if (section !== 'children') await p.evaluate(() => (window.props.back = undefined))
    await swipe(p.locator('.progress-body'), 60, 180, 0, 'hold')
    // CHECK fresh-swipe-context
    assert.equal(await p.locator('[data-swipe=task]').count(), 0)
  }
})

test('正在右滑时多指、触点变化或取消默认处理均回退，不改变目标和菜单层级', async (t) => {
  const p = await component(t, { ...phone, reducedMotion: 'reduce' })
  await progress(p)
  const body = p.locator('.progress-body')
  for (const kind of ['second', 'moved', 'changed', 'prevented', 'missing']) {
    await swipe(body, 60, 180, 0, 'hold')
    const frame = p.locator('[data-swipe=task]')
    assert.equal(await frame.count(), 1)
    await body.evaluate((el, kind) => {
      const moving = kind === 'second' || kind === 'moved'
      const event = new Event(moving ? 'touchmove' : 'touchend', { bubbles: true, cancelable: true })
      const point = { identifier: 42, clientX: 240, clientY: 180 }
      Object.defineProperties(event, {
        touches: { value: kind === 'second' ? [point, point] : moving ? [point] : [] },
        changedTouches: {
          value: kind === 'missing' ? [] : [{ ...point, identifier: kind === 'changed' ? 42 : 8 }],
        },
      })
      if (kind === 'prevented') event.preventDefault()
      el.dispatchEvent(event)
    }, kind)
    await tick(p)
    // CHECK fresh-swipe-fingers
    assert.equal(await frame.count(), 0)
    assert.equal((await sample(p)).backs, 0)
  }
})

test('按分区恢复目标的滚动位置，更新同一修订的方案标题时保留手动开合选择', async (t) => {
  const p = await component(t, { viewport: { width: 320, height: 320 } })
  await progress(p, { data: { proposalPending: true } })
  const body = p.locator('.progress-body')
  const initial = await body.evaluate((el) => {
    el.scrollTop = el.scrollHeight
    return el.scrollTop
  })
  assert.ok(initial > 0)
  await button(p, '查看工作计划').evaluate((el) => el.click())
  const detail = p.locator('details').filter({ hasText: '方案草稿' })
  await detail.locator('summary').click()
  await tick(p)
  assert.equal(await detail.evaluate((el) => el.open), false)
  await p.evaluate(() => (sample.info.proposalPending = false))
  await button(p, '刷新').click()
  await p.getByText('最新方案', { exact: true }).waitFor()
  // CHECK fresh-trail-pending
  assert.equal(await detail.evaluate((el) => el.open), false)
  await p.evaluate(() => (sample.info.proposalPending = true))
  await button(p, '刷新').click()
  await button(p, '查看任务目标').click()
  await button(p, '查看工作计划').waitFor()
  // CHECK fresh-trail-goal-top
  assert.equal(await body.evaluate((el) => el.scrollTop), initial)
  assert.deepEqual((await sample(p)).reads, ['goal', 'plan', 'plan', 'plan', 'goal'])
})

test('从计划进入普通目标时允许右扫读回计划，退出重开清除上级，复核中暂不返回', async (t) => {
  const p = await component(t, { ...phone, reducedMotion: 'reduce' })
  await progress(p, { section: 'plan', data: { proposal: null } })
  await button(p, '查看任务目标').tap()
  await button(p, '查看工作计划').waitFor()
  await p.evaluate(() => {
    sample.delay = true
    sample.info.plan = { turnId: 'next', steps: [{ step: '返回时取到的新进度', status: 'completed' }] }
  })
  await back(p)
  await p.waitForFunction(() => !!window.finishRead)
  await swipe(p.locator('.progress-body'), 64, 150, 0, 'hold')
  // CHECK fresh-trail-loading
  assert.equal(await p.locator('[data-swipe=task]').count(), 0)
  await p.evaluate(() => window.finishRead())
  await p.getByText('返回时取到的新进度', { exact: true }).waitFor()
  // CHECK fresh-trail-plain-goal
  assert.deepEqual((await sample(p)).reads, ['plan', 'goal', 'plan'])
  await button(p, '查看任务目标').click()
  await progress(p)
  await back(p)
  await tick(p)
  // CHECK fresh-trail-reopened
  assert.equal((await sample(p)).backs, 1)
})

test('多层导航只恢复有标识的开合状态，移动计划与 Home 后分别保留或清空上一次坐标', async (t) => {
  const p = await component(t)
  await progress(p, { section: 'plan', data: { proposal: null } })
  const pos = () => p.locator('.plan-layer').evaluate((el) => el.style.getPropertyValue('--plan-x'))
  const switchTwice = async () => {
    await button(p, '查看任务目标').click()
    await button(p, '查看工作计划').click()
    await button(p, '查看任务目标').waitFor()
  }
  await dialog(p, '工作计划').press('ArrowLeft')
  const x = await pos()
  assert.notEqual(x, '')
  await switchTwice()
  // CHECK fresh-trail-position
  assert.equal(await pos(), x)
  await dialog(p, '工作计划').press('Home')
  await switchTwice()
  // CHECK fresh-trail-home
  assert.equal(await pos(), '')
})
