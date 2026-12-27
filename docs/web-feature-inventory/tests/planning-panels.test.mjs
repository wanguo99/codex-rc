import { assert, test, active, button, component, mount, patch } from './harness.mjs'
import { gone, phone, swipe, tick, workbench } from './workbench.mjs'

const header = (p) => button(p.locator('.chat-header'), '工作计划')
const dialog = (p, name = '工作计划') => p.getByRole('dialog', { name, exact: true })
const openMenu = async (p, name, action = 'click') => {
  await button(p, '当前会话更多操作')[action]()
  await button(dialog(p, '会话管理').locator('.interactions'), name)[action]()
  const panel = dialog(p, name)
  await panel.waitFor()
  return panel
}
const fixture = async (ctx) => {
  const { page, a, versions } = ctx
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  ctx.details = { children: { items: [] }, goal: { goal: null } }
  ctx.sections = []
  ctx.reads = []
  const base = '**/targets/east/threads/shared/'
  await page.route(base + 'details*', (route) => {
    const section = new URL(route.request().url()).searchParams.get('section')
    ctx.sections.push(section)
    return route.fulfill({ json: { ...scope, thread: a, ...ctx.details } })
  })
  await page.route(base + 'children/*/transcript*', (route) => {
    const url = new URL(route.request().url())
    const id = url.pathname.split('/').at(-2)
    const cursor = url.searchParams.get('cursor')
    ctx.reads.push([id, cursor])
    const next = ctx.transcript?.(id, cursor) ?? {}
    return route.fulfill({ json: { ...scope, threadId: id, nextCursor: null, turns: [], ...next } })
  })
}

test('工作计划浮窗仅聚焦自身时响应方向键，拖动不接管按钮或正文', () =>
  workbench(
    async ({ page: p, open }) => {
      await open()
      const plan = dialog(p)
      await header(p).press('Enter')
      await plan.waitFor()
      // CHECK planning-focus
      await active(plan)
      const box = () => plan.boundingBox()
      const original = await box()
      const check = async (x, y) => {
        const pos = await box()
        assert(Math.abs(pos.x - original.x - x) < 2 && Math.abs(pos.y - original.y - y) < 2)
      }
      await p.keyboard.press('ArrowLeft')
      await check(-24, 0)
      await p.keyboard.press('ArrowUp')
      // CHECK planning-up
      await check(-24, -24)
      await p.keyboard.press('ArrowRight')
      // CHECK planning-right
      await check(0, -24)
      await p.keyboard.press('ArrowDown')
      // CHECK planning-down
      await check(0, 0)
      await button(plan, '刷新').press('ArrowLeft')
      // CHECK planning-child-key
      await check(0, 0)
      for (const control of [button(plan, '刷新'), plan.locator('.dialog-body')]) {
        const { x, y } = await control.boundingBox()
        await p.mouse.move(x + 8, y + 8)
        await p.mouse.down()
        await p.mouse.move(x - 130, y + 16, { steps: 4 })
        await p.mouse.up()
        // CHECK planning-no-drag
        await check(0, 0)
      }
      const { x, y } = await plan.locator('.dialog-header').boundingBox()
      await p.mouse.move(x + 8, y + 8)
      await p.mouse.down()
      await p.mouse.move(x - 90, y + 16)
      await p.mouse.up()
      await p.mouse.move(x - 20, y + 30)
      // CHECK planning-release-capture
      assert(await plan.evaluate((el) => el.onpointermove === null && el.onlostpointercapture === null))
      await plan.press('Home')
      await check(0, 0)
    },
    {},
    fixture,
  ))

test('异步载入的工作计划保留输入焦点，浮窗挂起后隐藏，键盘弹出时限制高度', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(() => {
    document.body.classList.add('mobile-layout', 'session-layers')
    const input = document.createElement('textarea')
    document.body.append(input)
    input.focus()
  })
  await mount(p, 'workspace/PlanWindow.vue', { label: '工作计划' })
  // CHECK planning-delayed
  await active(p.locator('textarea'))
  const panel = dialog(p)
  await panel.waitFor()
  const size = await panel.boundingBox()
  await p.evaluate(() => {
    document.documentElement.classList.add('rc-keyboard-open')
    document.documentElement.style.setProperty('--app-height', '430px')
  })
  // CHECK planning-keyboard
  assert((await panel.boundingBox()).height <= 430 - 174 && size.height > 430)
  await p.locator('.session-layers').evaluate((el) => (el.inert = true))
  await gone(panel)
  // CHECK planning-inert
  assert.equal(await p.locator('.plan-window').isVisible(), false)
})

test('窄屏整理中可直接进入计划，缩放、重复点按与标题工具切换保持只读', () =>
  workbench(
    async ({ page: p, open, sections }) => {
      await open()
      const panel = dialog(p)
      const pending = button(p, '方案整理中')
      await pending.tap()
      // CHECK planning-pending
      await panel.waitFor()
      await button(panel, '缩小工作计划').tap()
      const small = await panel.boundingBox()
      await pending.evaluate((el) => el.click())
      // CHECK planning-reopen
      assert.deepEqual(sections, ['plan'])
      await button(panel, '放大工作计划').tap()
      // CHECK planning-enlarge
      assert((await panel.boundingBox()).height > small.height)
      await button(panel, '缩小工作计划').tap()
      await header(p).tap()
      // CHECK planning-toggle-tap
      await gone(panel)
    },
    phone,
    async (ctx) => {
      ctx.a.proposalPending = true
      await fixture(ctx)
    },
  ))

for (const name of ['任务目标', '子智能体']) {
  test(name + '使用独立对话框，焦点循环、Esc 和遮罩退出时恢复焦点', () =>
    workbench(
      async ({ page: p, open, sections }) => {
        await open()
        const panel = await openMenu(p, name)
        await panel
          .getByText(name === '任务目标' ? /暂无|还没有|尚未|创建目标/ : /暂无子智能体/)
          .first()
          .waitFor()
        // CHECK planning-menu
        assert.equal(await panel.getAttribute('aria-modal'), 'true')
        const controls = panel.locator(
          'button:enabled:visible,[tabindex="0"]:visible,input:enabled:visible,textarea:enabled:visible,a[href]:visible',
        )
        await controls.first().focus()
        await p.keyboard.press('Shift+Tab')
        // CHECK planning-backtab
        await active(controls.last())
        await p.keyboard.press('Tab')
        // CHECK planning-tab
        await active(controls.first())
        await p.keyboard.press('Escape')
        // CHECK planning-modal-esc
        await gone(panel)
        await active(button(p, '当前会话更多操作'))
        await openMenu(p, name)
        await p.mouse.click(3, 3)
        // CHECK planning-overlay
        await gone(panel)
        assert(sections.length >= 1)
      },
      {},
      fixture,
    ),
  )

  test(name + '手机右扫关闭，反向和被取消的轻扫不提交', () =>
    workbench(
      async ({ page: p, open }) => {
        await open()
        const panel = await openMenu(p, name, 'tap')
        if (name === '子智能体') {
          const summary = panel.locator('summary')
          await summary.tap()
          await button(panel, /触屏历史/).waitFor()
          await summary.tap()
          // CHECK planning-children-collapse-touch
          await gone(button(panel, /触屏历史/))
        }
        await swipe(panel, 240, -160)
        await tick(p)
        assert(await panel.isVisible())
        await swipe(panel, 70, 130, 0, 'touchcancel')
        await p.waitForTimeout(220)
        // CHECK planning-swipe-abort
        assert(await panel.isVisible())
        await swipe(panel, 70, 160)
        // CHECK planning-swipe
        await gone(panel)
      },
      phone,
      async (ctx) => {
        await fixture(ctx)
        ctx.details.children.items.push({ id: 'historical', title: '触屏历史', status: 'notLoaded' })
      },
    ),
  )
}

test('子智能体区分后台缺失、空列表和限制首批记录，历史项支持键盘开合', () =>
  workbench(
    async ({ page: p, open, details }) => {
      await open()
      details.children = undefined
      const panel = await openMenu(p, '子智能体')
      // CHECK planning-children-missing
      await panel.getByText(/当前后台无法提供子智能体/).waitFor()
      details.children = { items: [] }
      await button(panel, '刷新').click()
      // CHECK planning-children-empty
      await panel.getByText(/暂无子智能体/).waitFor()
      details.children = {
        items: [
          { id: 'a', title: '历史条目', status: 'notLoaded' },
          { id: 'b', title: '协作条目', status: 'pending-v2', role: 'reviewer' },
          { id: 'c', title: '其他条目', status: null },
          { id: 'd', title: '异常条目', status: 'systemError' },
        ],
        more: true,
      }
      await button(panel, '刷新').click()
      // CHECK planning-children-first
      await panel.getByText(/仅显示首批/).waitFor()
      const row = button(panel, /协作条目/)
      // CHECK planning-children-status
      assert.match(await row.innerText(), /reviewer.*pending-v2/s)
      assert.match(await button(panel, /其他条目/).innerText(), /未知/)
      assert.match(await button(panel, /异常条目/).innerText(), /异常/)
      await row.hover()
      // CHECK planning-children-title
      assert.equal(await row.locator('[title]').getAttribute('title'), '协作条目')
      for (const key of ['Enter', 'Space', 'click']) {
        const flip = () =>
          key === 'click' ? panel.locator('summary').click() : panel.locator('summary').press(key)
        await flip()
        // CHECK planning-children-expand
        await button(panel, /历史条目/).waitFor()
        await flip()
        // CHECK planning-children-collapse
        await gone(button(panel, /历史条目/))
      }
    },
    {},
    fixture,
  ))

test('子智能体只读消息按轮展示用户、截断和失败，刷新不复用游标，并拒绝失效的下一页', () =>
  workbench(
    async ({ page: p, open, details, reads }) => {
      await open()
      details.children = {
        items: [
          { id: 'child', title: '协作者', status: 'idle' },
          { id: 'unknown', title: '未知者', status: null },
          { id: 'error', title: '异常者', status: 'systemError' },
          { id: 'latest', title: '未来者', status: 'future' },
        ],
      }
      const panel = await openMenu(p, '子智能体')
      await button(panel, /协作者/).click()
      // CHECK planning-child-empty
      await panel.getByText(/暂无可显示的消息/).waitFor()
      await button(panel, '刷新').click()
      const text = panel.getByText('整理样本', { exact: true })
      await text.waitFor()
      // CHECK planning-child-roles
      assert.deepEqual(await panel.locator('article strong').allTextContents(), ['用户', '协作者'])
      await panel.getByText('内容已截断').waitFor()
      // CHECK planning-child-error
      await panel.getByText('合成轮次失败').waitFor()
      const older = button(panel, '加载更早消息')
      await older.click()
      // CHECK planning-child-repeated
      await panel.getByText(/历史分页未推进/).waitFor()
      assert(await text.isHidden())
      await button(panel, '刷新').click()
      await text.waitFor()
      // CHECK planning-child-refresh
      assert.deepEqual(reads, [
        ['child', null],
        ['child', null],
        ['child', 'recent'],
        ['child', null],
      ])
      await button(panel, '返回子智能体').click()
      for (const name of ['未知者', '异常者', '未来者']) {
        await button(panel, new RegExp(name)).click()
        if (name === '未知者') {
          // CHECK planning-child-mismatch
          await panel.getByRole('alert').waitFor()
          assert(await text.isHidden())
        } else {
          // CHECK planning-child-nonstandard
          await panel.getByText(/暂无可显示的消息/).waitFor()
        }
        await button(panel, '返回子智能体').click()
      }
    },
    {},
    async (ctx) => {
      await fixture(ctx)
      ctx.transcript = (id) => {
        if (id === 'unknown') return { threadId: 'other' }
        if (id !== 'child' || ctx.reads.length === 1) return {}
        return {
          nextCursor: 'recent',
          turns: [
            {
              id: 'turn',
              status: 'failed',
              failureMessage: '合成轮次失败',
              items: [
                { id: 'u', type: 'userMessage', text: '整理样本' },
                { id: 'a', type: 'agentMessage', text: '答复', truncatedText: true },
              ],
            },
          ],
        }
      }
    },
  ))

test('子智能体读取中返回及时终止旧请求，作用域解除后清空详情，重新接入才重读', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    window.reads = []
    await window.mount('workspace/TaskProgress.vue', {
      thread: { title: '测试', attached: true },
      scope: { target: 'demo', epoch: 'e', threadId: 'shared' },
      section: 'children',
      current: () => true,
      writable: () => false,
      adapter: {
        readSessionDetails: async () => {
          window.reads.push('list')
          return { hasChildren: true, children: [{ id: 'abc', title: '临时协作' }] }
        },
        readChildTranscript: async (s, c, n, signal) =>
          new Promise((resolve) => {
            window.reads.push('pending')
            signal.addEventListener('abort', () => {
              window.reads.push('aborted')
              resolve({ turns: [{ id: 'old', items: [{ id: '1', text: '迟到答复' }] }] })
            })
          }),
      },
    })
  })
  const row = button(p, /临时协作/)
  await row.click()
  // CHECK planning-busy
  assert(await button(p, '刷新').isDisabled())
  await button(p, '返回子智能体').click()
  await row.waitFor()
  await row.click()
  await patch(p, { thread: { attached: false } })
  // CHECK planning-detach
  await p.getByText('请先接入会话。').waitFor()
  assert(await p.getByText('迟到答复').isHidden())
  assert(await button(p, '刷新').isHidden())
  await patch(p, { thread: { attached: true } })
  await row.waitFor()
  // CHECK planning-reattach planning-abort
  assert.deepEqual(await p.evaluate(() => window.reads), [
    'list',
    'pending',
    'aborted',
    'pending',
    'aborted',
    'list',
  ])
  await row.click()
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK planning-unmount
  assert.equal(await p.evaluate(() => window.reads.at(-1)), 'aborted')
})
