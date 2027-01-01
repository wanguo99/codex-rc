import { assert, button, fromProject, test } from '../harness.mjs'
import { gone, phone, tick, workbench } from '../workbench.mjs'

const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
const q = (id) => ({ id, header: '问题', question: '确认' + id, isOther: true, options: [{ label: '默认' }] })
const full = (p) => p.locator('.workspace.chat-fullscreen')
const banner = (p) => p.locator('.interaction-window-stack')
const front = (p) => banner(p).locator('.interaction-dock')
const previews = (p) => banner(p).locator('.interaction-stack-preview')
const reply = (ctx) => ctx.chat.getByText('项目 A 最近消息', { exact: true })
const plan = (p) => button(p.locator('.chat-header'), '工作计划')
const untouched = (ctx) =>
  assert.deepEqual(
    [ctx.interactionWrites, ctx.windowWrites, ctx.commandWrites, ctx.lifecycleWrites],
    [[], [], [], []],
  )
const tapBlank = (chat) => chat.tap({ position: { x: 3, y: 20 } })

test('手机未打开工作计划时，正文事件必须冒泡到工作台并且未被中途取消', () =>
  workbench(async (ctx) => {
    const { page: p, open, input, chat } = ctx
    await open()
    const text = reply(ctx)
    await text.waitFor()
    await input.fill('切换前的草稿')
    await input.blur()
    assert.equal(await plan(p).getAttribute('aria-expanded'), 'false')
    await p.locator('.chat-heading h2').tap()
    await tick(p)
    // CHECK worktap-heading
    assert.deepEqual([await full(p).count(), await input.inputValue()], [0, '切换前的草稿'])
    for (const mode of ['不冒泡', '阻止传播', '取消默认', '非元素', '已移出消息区']) {
      const result = await chat.evaluate((box, mode) => {
        const wrap = box.closest('.transcript-wrap')
        const root = box.closest('.workspace')
        let target = box
        if (mode === '非元素') target = box.appendChild(document.createTextNode('x'))
        if (mode === '已移出消息区') target = box.appendChild(document.createElement('span'))
        const event = new MouseEvent('click', { bubbles: mode !== '不冒泡', cancelable: true })
        const path = []
        const controller = new AbortController()
        const record = (el, tag) =>
          el.addEventListener(
            'click',
            (e) => {
              if (e !== event) return
              path.push(tag)
              if (el === wrap && mode === '阻止传播') e.stopPropagation()
              if (el === wrap && mode === '取消默认') e.preventDefault()
              if (el === wrap && mode === '已移出消息区') target.remove()
            },
            { signal: controller.signal },
          )
        record(box, '消息')
        record(wrap, '外层')
        record(root, '工作台')
        try {
          target.dispatchEvent(event)
          return [path, event.defaultPrevented, box.contains(target)]
        } finally {
          controller.abort()
          if (target !== box) target.remove()
        }
      }, mode)
      await tick(p)
      const route =
        mode === '不冒泡' ? ['消息'] : mode === '阻止传播' ? ['消息', '外层'] : ['消息', '外层', '工作台']
      // CHECK worktap-bubbling
      assert.deepEqual(result, [route, mode === '取消默认', mode !== '已移出消息区'], mode)
      assert.deepEqual([await full(p).count(), await input.isVisible()], [0, true], mode)
    }
    await text.tap()
    await full(p).waitFor()
    // CHECK worktap-reading
    assert.deepEqual([await input.isVisible(), await p.locator('.chat-header').isVisible()], [false, false])
    await tapBlank(chat)
    await gone(full(p))
    // CHECK worktap-exit
    assert.deepEqual([await input.isVisible(), await input.inputValue()], [true, '切换前的草稿'])
    untouched(ctx)
  }, phone))

test('工作台只处理当前消息区，桌面标题、列表与工具栏不会收起眼前交互', () =>
  workbench(async (ctx) => {
    const { page: p, open, chat, input } = ctx
    await open()
    const text = reply(ctx)
    await text.waitFor()
    presentQuestions(ctx, [q('一步')], false, true)
    await button(banner(p), '输入').waitFor()
    for (const selector of ['.chat-heading h2', '.sessions', '.tool-rail .brandmark', '.transcript-wrap']) {
      const target = p.locator('.workspace ' + selector)
      if (selector.endsWith('h2') || selector.endsWith('.brandmark')) await target.click()
      else await target.evaluate((el) => el.click())
      await tick(p)
      // CHECK worktap-outside
      assert.deepEqual([await banner(p).isVisible(), await full(p).count()], [true, 0], selector)
    }
    await text.click()
    await gone(banner(p))
    // CHECK worktap-desktop-dismiss
    assert.deepEqual([await full(p).count(), await input.isVisible()], [0, true])
    await chat.click({ position: { x: 23, y: 20 } })
    assert.equal(await full(p).count(), 0)
    await button(p, '窗口内全屏').click()
    await full(p).waitFor()
    await text.click()
    await tick(p)
    // CHECK worktap-desktop-retain
    assert.deepEqual([await full(p).isVisible(), await input.isVisible()], [true, true])
    untouched(ctx)
  }))

test('有选区、拿不到选区或交互祖先命中时，手机正文不会派发阅读或收起前置卡', () =>
  workbench(async (ctx) => {
    const { page: p, open, chat } = ctx
    await open()
    const text = reply(ctx)
    await text.waitFor()
    presentQuestions(ctx, [q('一项')], false, true)
    await button(banner(p), '输入').waitFor()
    for (const where of ['正文', '标题', '无法读取']) {
      const before = await text.evaluate((el, where) => {
        const original = window.getSelection
        const selection = original.call(window)
        selection.removeAllRanges()
        try {
          if (where === '无法读取') window.getSelection = () => null
          else {
            const range = document.createRange()
            range.selectNodeContents(where === '正文' ? el : document.querySelector('.chat-heading h2'))
            selection.addRange(range)
          }
          el.click()
          return window.getSelection()?.toString() ?? null
        } finally {
          window.getSelection = original
          selection.removeAllRanges()
        }
      }, where)
      await tick(p)
      // CHECK worktap-selection
      assert.deepEqual(
        [before, await banner(p).isVisible(), await full(p).count()],
        [where === '正文' ? '项目 A 最近消息' : where === '标题' ? '项目 A' : null, true, 0],
        where,
      )
    }
    // Temporary nodes exercise the filter, including targets not produced by every message renderer.
    for (const sample of [
      'button',
      'a',
      'input',
      'textarea',
      'select',
      'label',
      'summary',
      'contenteditable',
      'role=button',
      'role=switch',
      'role=link',
      'tabindex=0',
      'tabindex=-1',
    ]) {
      const reached = await chat.evaluate((box, sample) => {
        const [name, value] = sample.split('=')
        const host = document.createElement(value || name === 'contenteditable' ? 'div' : name)
        if (value) host.setAttribute(name, value)
        if (name === 'contenteditable') host.setAttribute('contenteditable', 'false')
        if (name === 'button') host.type = 'button'
        const target = ['input', 'textarea', 'select'].includes(name)
          ? host
          : host.appendChild(document.createElement('span'))
        box.appendChild(host)
        const event = new MouseEvent('click', { bubbles: true, cancelable: true })
        const root = box.closest('.workspace')
        let seen = false
        const listener = (e) => {
          if (e === event) seen = true
        }
        root.addEventListener('click', listener)
        try {
          target.dispatchEvent(event)
          return [seen, event.defaultPrevented]
        } finally {
          root.removeEventListener('click', listener)
          host.remove()
        }
      }, sample)
      await tick(p)
      // CHECK worktap-controls
      assert.deepEqual(
        [reached, await banner(p).isVisible(), await full(p).count()],
        [[true, false], true, 0],
        sample,
      )
    }
    const control = chat.getByRole('switch', { name: '实时执行记录' })
    assert.equal(await control.getAttribute('aria-checked'), 'false')
    for (const checked of ['true', 'false']) {
      await control.tap()
      await tick(p)
      // CHECK worktap-switch
      assert.deepEqual(
        [await control.getAttribute('aria-checked'), await banner(p).isVisible(), await full(p).count()],
        [checked, true, 0],
      )
    }
    await text.tap()
    await gone(banner(p))
    assert.equal(await full(p).count(), 0)
    await tapBlank(chat)
    await full(p).waitFor()
    assert.equal(await full(p).count(), 1)
    untouched(ctx)
  }, phone))

for (const mobile of [false, true])
  test((mobile ? '手机轻点' : '桌面点击') + '会话正文仅收起眼前的一题，最后一题后保留待办', () =>
    workbench(
      async (ctx) => {
        const { page: p, open, chat } = ctx
        await open()
        const text = reply(ctx)
        await text.waitFor()
        presentQuestions(ctx, [q('第一项'), q('第二项')], true)
        await previews(p).first().waitFor()
        await front(p).filter({ hasText: '确认第一项' }).waitFor()
        const before = await plan(p).getAttribute('aria-expanded')
        assert.equal(before, 'false')
        const action = () => (mobile ? text.tap() : text.click())
        await action()
        await front(p).filter({ hasText: '确认第二项' }).waitFor()
        // CHECK worktap-batch-first
        assert.deepEqual(
          [await previews(p).count(), await full(p).count(), await front(p).isVisible()],
          [0, 0, true],
        )
        await action()
        await gone(banner(p))
        // CHECK worktap-batch-last
        assert.deepEqual([await full(p).count(), await button(p, '查看待处理交互').isVisible()], [0, true])
        await action()
        await tick(p)
        // CHECK worktap-batch-fallback
        assert.equal(await full(p).count(), mobile ? 1 : 0)
        if (mobile) await tapBlank(chat)
        await button(p, '查看待处理交互').click()
        await previews(p).first().waitFor()
        // CHECK worktap-batch-reopen
        assert.deepEqual(
          [await front(p).isVisible(), await previews(p).count(), await full(p).count()],
          [true, 1, 0],
        )
        untouched(ctx)
      },
      mobile ? phone : {},
    ),
  )

test('手机仅有内嵌交互时，正文轻点仍切换阅读并保留未填完的答案', () =>
  workbench(
    async (ctx) => {
      const { page: p, open, chat } = ctx
      await open()
      const text = reply(ctx)
      await text.waitFor()
      presentQuestions(ctx, [q('内嵌')], false, true)
      const inline = p.locator('.reader-inline-interaction')
      const field = inline.getByPlaceholder('输入其他操作或答案')
      await field.fill('待核对的回答')
      await field.blur()
      assert.equal(await banner(p).count(), 0)
      await tapBlank(chat)
      await full(p).waitFor()
      // CHECK worktap-inline-enter
      assert.deepEqual(
        [await field.isVisible(), await field.inputValue(), await banner(p).count()],
        [true, '待核对的回答', 0],
      )
      await tapBlank(chat)
      await gone(full(p))
      // CHECK worktap-inline-exit
      assert.deepEqual(
        [await field.isVisible(), await field.inputValue(), await banner(p).count()],
        [true, '待核对的回答', 0],
      )
      untouched(ctx)
    },
    phone,
    async ({ page }) =>
      page.addInitScript(() =>
        localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
      ),
  ))

for (const mobile of [false, true])
  test((mobile ? '手机轻点' : '桌面点击') + '另一个目标的当前正文可收起全局最前卡，不跨会话提交', () =>
    workbench(
      async (ctx) => {
        const { page: p, open, chat } = ctx
        await open('项目 B')
        const text = chat.getByText('项目 B 最近消息', { exact: true })
        await text.waitFor()
        presentQuestions(ctx, [q('另一目标')], false, true)
        const current = front(p)
        await current.filter({ hasText: '确认另一目标' }).waitFor()
        assert.match(await current.innerText(), /项目 A/)
        const picked = () => p.locator('.chat-heading h2').innerText()
        assert.equal(await picked(), '项目 B')
        if (mobile) await text.tap()
        else await text.click()
        await gone(banner(p))
        // CHECK worktap-other-scope
        assert.deepEqual([await picked(), await text.isVisible(), await full(p).count()], ['项目 B', true, 0])
        if (mobile) await button(p, '返回会话列表').tap()
        const attention = button(p, '快捷处理 项目 A')
        await attention.waitFor()
        // CHECK worktap-other-pending
        assert.ok(await attention.isEnabled())
        untouched(ctx)
      },
      mobile ? phone : {},
    ),
  )

test('手机已经全屏阅读时收到待办，先收起前卡，下一次轻点才恢复编辑', () =>
  workbench(async (ctx) => {
    const { page: p, open, chat, input } = ctx
    await open()
    const text = reply(ctx)
    await text.waitFor()
    await input.fill('全屏前草稿')
    await input.blur()
    await tapBlank(chat)
    await full(p).waitFor()
    presentQuestions(ctx, [q('阅读时到达')], false, true)
    await front(p).filter({ hasText: '确认阅读时到达' }).waitFor()
    await text.tap()
    await gone(banner(p))
    // CHECK worktap-read-dismiss
    assert.deepEqual(
      [await full(p).count(), await input.isVisible(), await p.locator('.chat-header').isVisible()],
      [1, false, false],
    )
    await text.tap()
    await gone(full(p))
    // CHECK worktap-read-restore
    assert.deepEqual(
      [await input.inputValue(), await input.isVisible(), await button(p, '查看待处理交互').isVisible()],
      ['全屏前草稿', true, true],
    )
    untouched(ctx)
  }, phone))
