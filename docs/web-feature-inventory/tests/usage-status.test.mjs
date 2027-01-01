import { assert, test, button, mount, component, patch, active } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const when = 2_000_000_000
const limits = {
  available: true,
  updatedAt: when - 300,
  items: [
    {
      id: 'main',
      label: '主组',
      windows: [
        { kind: 'primary', durationMinutes: 300, resetsAt: when, usedPercent: 20 },
        { kind: 'secondary', durationMinutes: 10080, resetsAt: when + 86400, usedPercent: 60 },
      ],
    },
  ],
}
const fields = [
  'model',
  'effort',
  'context',
  'quota',
  'permission',
  'git',
  'connection',
  'resetTime',
  'resetCountdown',
]
const thread = {
  id: 'shared',
  model: 'model-a',
  reasoningEffort: 'high',
  permissionProfile: 'workspace',
  gitBranch: 'demo',
  contextRemainingPercent: 64,
}
const setup = async (p, props = {}) =>
  mount(
    p,
    'SessionStatusBar.vue',
    {
      fields,
      thread,
      limits,
      quotaStale: false,
      connected: true,
      canOpenSettings: true,
      ...props,
    },
    ['open'],
  )

test('状态栏把可配置字段按主次分组，分别维持组内顺序，空字段隐藏整个状态栏', async (t) => {
  const p = await component(t, { viewport: { width: 1800, height: 800 } })
  await setup(p, { fields: ['context', 'quota', 'git', 'effort', 'permission', 'model', 'connection'] })
  const group = p.getByRole('group', { name: '会话状态栏' })
  const first = group.locator('.status-row-primary button')
  const next = group.locator('.status-row-secondary .status-control')
  // CHECK usage-order
  assert.deepEqual(
    (await first.allTextContents()).map((s) => s.trim()),
    ['额度 80% · 40% ▾', 'high ▾', 'model-a ▾'],
  )
  // CHECK usage-secondary
  assert.deepEqual(
    (await next.allTextContents()).map((s) => s.trim()),
    ['上下文 64%', 'Git demo', '权限 workspace ▾', '已连接'],
  )
  await group.getByText('Git demo').hover()
  // CHECK usage-git
  assert.equal(await group.getByText('Git demo').getAttribute('title'), 'demo')
  assert.match(await button(group, /权限 workspace/).getAttribute('title'), /权限 workspace/)
  await patch(p, {
    thread: { id: 'other', model: ' ', reasoningEffort: ' ' },
    connected: false,
    limits: null,
    canOpenSettings: false,
  })
  // CHECK usage-readonly
  assert(await button(group, '模型与权限：模型未知').isDisabled())
  assert(await button(group, '推理强度：默认').isDisabled())
  assert(await button(group, /权限 未知/).isDisabled())
  await group.getByText('上下文 —').waitFor()
  await group.getByText('连接不可用').waitFor()
  assert.equal(await group.getByText(/Git|额度/).count(), 0)
  await patch(p, { connected: undefined })
  // CHECK usage-empty-connection
  assert.equal(await group.getByText(/连接/).count(), 0)
  await patch(p, { fields: [] })
  // CHECK usage-empty-fields
  assert.equal(await group.count(), 0)
})

test('窄屏开合、旋转尺寸、内容与字体变化触发布局测量，只有一组时省略折叠按钮', async (t) => {
  const p = await component(t, phone)
  await setup(p)
  const show = button(p, '展开会话状态')
  const hide = button(p, '收起会话状态')
  const secondary = p.locator('.status-row-secondary')
  await show.waitFor()
  assert.equal(await show.getAttribute('aria-controls'), await secondary.getAttribute('id'))
  for (const key of ['click', 'tap', 'Space', 'Enter']) {
    const press = (b) => (['tap', 'click'].includes(key) ? b[key]() : b.press(key))
    await press(show)
    // CHECK usage-strip-expand
    assert.equal(await hide.getAttribute('aria-expanded'), 'true')
    assert(await secondary.isVisible())
    await press(hide)
    // CHECK usage-strip-collapse
    assert.equal(await show.getAttribute('aria-expanded'), 'false')
    assert(await secondary.isHidden())
  }
  await show.tap()
  await p.setViewportSize({ width: 1500, height: 650 })
  await gone(hide)
  await p.setViewportSize({ width: 320, height: 568 })
  // CHECK usage-rotate
  await show.waitFor()
  await patch(p, { fields: ['model'] })
  // CHECK usage-no-secondary
  await gone(show)
  await patch(p, { fields: ['context'] })
  await p.getByText('上下文 64%').waitFor()
  assert(await show.isHidden())
  await patch(p, { fields: ['model', 'git'] })
  await tick(p)
  assert(await show.isHidden())
  await patch(p, { thread: { ...thread, gitBranch: 'long-segment'.repeat(30) } })
  // CHECK usage-dom-measure
  await show.waitFor()
  await p.evaluate(() => {
    document.querySelector('.status-row-secondary .status-control').style.fontSize = '0px'
    document.fonts.dispatchEvent(new Event('loadingdone'))
  })
  // CHECK usage-font-measure
  await gone(show)
  await p.evaluate(() => window.mountedApp.unmount())
  assert.equal(await p.locator('[data-measuring]').count(), 0)
})

for (const mobile of [false, true]) {
  test((mobile ? '手机' : '桌面') + '逐入口打开模型、推理、权限和额度，关闭时回到触发按钮', () =>
    workbench(
      async ({ page: p, open, settingsWrites }) => {
        await open()
        const group = p.getByRole('group', { name: '会话状态栏' })
        const model = button(group, '模型与权限：fixture-model')
        const effort = button(group, '推理强度：默认')
        const quota = button(group, /额度 75%/)
        const permission = button(group, /权限 fixture-profile/)
        await quota.waitFor()
        for (const [trigger, kind, close] of [
          [model, '模型', '关闭模型与权限设置'],
          [effort, '推理', '关闭'],
          [permission, '权限', 'Esc'],
          [quota, '额度', '关闭额度详情'],
        ]) {
          if (kind === '权限' && (await trigger.isHidden())) await button(group, '展开会话状态').click()
          const dialog = p.getByRole('dialog', {
            name: kind === '额度' ? '账户额度' : '模型与权限设置',
            exact: true,
          })
          for (const key of mobile ? ['tap'] : ['click', 'Enter', 'Space']) {
            if (key === 'tap' || key === 'click') await trigger[key]()
            else await trigger.press(key)
            // CHECK usage-open-direct
            await dialog.waitFor()
            if (kind === '额度') {
              const only = button(dialog, '关闭额度详情')
              await only.press('Shift+Tab')
              // CHECK usage-quota-tab
              await active(only)
            } else {
              await dialog.locator('select option[value="fixture-next"]').waitFor({ state: 'attached' })
            }
            if (close === 'Esc') await p.keyboard.press('Escape')
            else if (key === 'click' || key === 'tap') await button(dialog, close)[key]()
            else await button(dialog, close).press(key)
            // CHECK usage-close-direct
            await gone(dialog)
            await active(trigger)
          }
        }
        assert.deepEqual(settingsWrites, [])
      },
      mobile ? phone : {},
    ),
  )
}

test('额度和设置遮罩仅在按下与放开都位于遮罩时关闭，框内按下拖到框外不关闭', () =>
  workbench(async ({ page: p, open }) => {
    await open()
    for (const [name, title] of [
      [/模型与权限：/, '模型与权限设置'],
      [/额度 75%/, '账户额度'],
    ]) {
      const origin = button(p.locator('.session-status-bar'), name)
      await origin.click()
      const panel = p.getByRole('dialog', { name: title })
      const { x, y } = await panel.getByRole('heading').boundingBox()
      await p.mouse.move(x + 5, y + 5)
      await p.mouse.down()
      await p.mouse.move(4, 4, { steps: 4 })
      await p.mouse.up()
      assert(await panel.isVisible())
      await p.mouse.click(5, 5)
      // CHECK usage-backdrop
      await gone(panel)
      await active(origin)
    }
  }))

test('额度模块迟到时不得覆盖已经转移的焦点', () =>
  workbench(async ({ page: p, open, input }) => {
    await open()
    const gate = Promise.withResolvers()
    const match = '**/assets/QuotaDetailsDialog-*.js'
    await p.route(match, async (route) => {
      await gate.promise
      await route.continue()
    })
    const requested = p.waitForRequest(match)
    await button(p, /额度 75%/).press('Enter')
    const request = await requested
    await input.focus()
    gate.resolve()
    await p.evaluate((url) => import(url).then(() => null), request.url())
    await tick(p)
    // CHECK usage-late-quota
    assert.equal(await p.getByRole('dialog', { name: '账户额度' }).count(), 0)
    await active(input)
  }))

test('切换选择、归档或移除触发器使懒加载请求失效，已打开的会话窗口也会关闭', async (t) => {
  const p = await component(t)
  const states = await p.evaluate(async () => {
    const { useSessionDialogs } = await import('/src/workspace/sessionDialogs.ts')
    const { ref, nextTick } = window.Vue
    const selected = ref({ target: 'demo', threadId: 'one', epoch: 'e' })
    const archived = ref(false)
    const states = []
    const panels = useSessionDialogs(selected, archived, () => states.push('error'))
    for (const kind of ['settings', 'quota']) {
      const button = document.createElement('button')
      document.body.append(button)
      button.focus()
      const view = kind === 'quota' ? panels.quotaRef : panels.settingsRef
      const opening = panels.openSessionDialog(kind, button)
      button.remove()
      await opening
      states.push(view.value === null)
      document.body.append(button)
      button.focus()
      await panels.openSessionDialog(kind, button)
      states.push(!!view.value)
      archived.value = true
      await nextTick()
      states.push(view.value === null)
      archived.value = false
      await nextTick()
      await panels.openSessionDialog(kind, button)
      selected.value = { ...selected.value, threadId: 'other' }
      await nextTick()
      states.push(view.value === null)
      button.remove()
    }
    return states
  })
  // CHECK usage-scope-change
  assert.deepEqual(states, Array(8).fill(true))
})
