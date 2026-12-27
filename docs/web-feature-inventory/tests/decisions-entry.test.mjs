import { active, assert, button, component, emitted, fromProject, mount, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const invoke = (locator, how) => (how === 'click' ? locator.click() : locator.press(how))
const field = (page) => page.getByPlaceholder('输入其他操作或答案')
const header = (page) => button(page, '查看待处理交互')
const quick = (page) => button(page, '快捷处理 项目 A')
const stack = (page) => page.locator('.interaction-window-stack')
const inline = (page) => page.locator('.reader-inline-interaction')
const close = (page) => button(page, '收起异步提问')
const other = (page) =>
  page.getByRole('region', { name: '待处理交互列表' }).getByRole('button', { name: /项目 A.*1 条待处理/ })
const issue = async (ctx) => {
  const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
  presentQuestions(
    ctx,
    [{ id: 'async', header: '确认', question: '示例问题', isOther: true, options: [] }],
    false,
    true,
  )
}
async function filter(page) {
  const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
  const loaded = ['east', 'west'].flatMap((target) =>
    ['项目', ''].map((term) =>
      page.waitForResponse(
        (response) => {
          const url = new URL(response.url())
          return (
            url.pathname.endsWith('/targets/' + target + '/threads') &&
            url.searchParams.get('search') === term
          )
        },
        { timeout: 12000 },
      ),
    ),
  )
  await search.fill('项目 B')
  await search.press('Enter')
  await Promise.all(loaded)
  await other(page).waitFor()
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).first().waitFor()
  await tick(page)
  return search
}
const embedded = async ({ page }) =>
  page.addInitScript(() =>
    localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
  )

for (const auto of [true, false]) {
  test(
    'keyboard and pointer in row, header and filtered-away request list, ' +
      (auto ? 'automatic' : 'embedded'),
    () =>
      workbench(
        async (ctx) => {
          const { page: p, open, windowWrites, sessionRow } = ctx
          await issue(ctx)
          await quick(p).waitFor()
          if (auto) await close(p).click()
          for (const how of ['click', 'Enter', 'Space']) {
            await invoke(quick(p), how)
            const target = auto ? stack(p) : inline(p)
            await target.getByText('示例问题', { exact: true }).first().waitFor()
            // CHECK decisions-quick-row
            assert.match(await target.innerText(), /示例问题/)
            if (auto) {
              await active(button(target, '输入'))
              assert.equal(await inline(p).count(), 0)
            } else {
              await p.locator('.chat-heading').getByText('项目 A').waitFor()
              // CHECK decisions-inline-opens
              assert.equal(await header(p).count(), 0)
              assert.equal(await stack(p).count(), 0)
            }
            await close(p).click()
            await gone(target)
          }
          await open()
          if (auto) {
            for (const how of ['click', 'Enter', 'Space']) {
              await invoke(header(p), how)
              await stack(p).waitFor()
              // CHECK decisions-quick-header
              await active(button(stack(p), '输入'))
              await close(p).click()
              await gone(stack(p))
            }
          }
          await open('项目 B')
          await button(p, '搜索会话').click()
          const search = await filter(p)
          await other(p).waitFor()
          for (const how of ['click', 'Enter', 'Space']) {
            if (!(await other(p).isVisible())) {
              if (!(await search.isVisible())) await button(p, '搜索会话').click()
              await search.fill('项目 B')
              await search.press('Enter')
              await other(p).waitFor()
            }
            assert.equal(await sessionRow('项目 A').count(), 0)
            if (!auto) await open('项目 B')
            await invoke(other(p), how)
            const target = auto ? stack(p) : inline(p)
            await target.getByText('示例问题', { exact: true }).first().waitFor()
            // CHECK decisions-quick-outside
            assert.match(await target.innerText(), /示例问题/)
            if (auto) assert.notEqual((await p.locator('.chat-heading h2').innerText()).trim(), '项目 A')
            else assert.match(await target.innerText(), /项目 A/)
            await close(p).click()
            await gone(target)
          }
          assert.deepEqual(windowWrites, [])
        },
        {},
        auto ? undefined : embedded,
      ),
  )

  test('mobile touch origins and status display, ' + (auto ? 'automatic' : 'embedded'), () =>
    workbench(
      async (ctx) => {
        const { page: p, windowWrites, sessionRow } = ctx
        await issue(ctx)
        await quick(p).waitFor()
        if (auto) await close(p).tap()
        await quick(p).tap()
        const target = auto ? stack(p) : inline(p)
        await target.getByText('示例问题', { exact: true }).first().waitFor()
        // CHECK decisions-phone-row
        assert.match(await target.innerText(), /示例问题/)
        if (auto) {
          await close(p).tap()
          await sessionRow('项目 A').locator('.thread-row').tap()
          await header(p).tap()
          await stack(p).waitFor()
          // CHECK decisions-phone-header
          assert.match(await target.innerText(), /示例问题/)
          await button(target, '输入').tap()
        }
        const input = field(target)
        await input.fill('已输入')
        await close(p).tap()
        await gone(target)
        await button(p, '返回会话列表').tap()
        await filter(p)
        await other(p).tap()
        if (auto) await button(target, '输入').tap()
        // CHECK decisions-phone-outside
        assert.equal(await field(target).inputValue(), '已输入')
        assert.deepEqual(windowWrites, [])
      },
      phone,
      auto ? undefined : embedded,
    ),
  )
}

test('expanded banner, detail and collapsed cards also support Space and Enter', async (t) => {
  const p = await component(t)
  const approval = {
    key: 'unit',
    title: '待审批',
    method: 'item/commandExecution/requestApproval',
    contextVersion: 'a'.repeat(64),
    options: ['accept', 'decline'],
  }
  const question = {
    ...approval,
    method: 'item/tool/requestUserInput',
    options: [],
    questions: [{ id: 'q', question: '问题', isOther: true }],
  }
  const fixed = {
    ...question,
    questions: [{ id: 'q', question: '只能一选', isOther: false, options: [{ label: '候选' }] }],
  }
  for (const how of ['Enter', 'Space']) {
    for (const quickRequest of [approval, question, fixed]) {
      await mount(p, 'InteractionPanel.vue', { dock: true, title: '面板', quickRequest }, [
        'quickAnswer',
        'close',
      ])
      await p.locator('.interaction-banner-main').press(how)
      const collapse = button(p, '收起交互面板')
      // CHECK decisions-expand-keys
      assert.equal(await collapse.getAttribute('aria-expanded'), 'true')
      await collapse.press(how)
      await active(p.locator('.interaction-banner-main'))
      if (quickRequest === approval) {
        await button(p, '查看详情').press(how)
        // CHECK decisions-open-details-keys
        assert.equal(await collapse.getAttribute('aria-expanded'), 'true')
      }
      assert.deepEqual(await emitted(p), [])
    }
    await mount(p, 'PendingCard.vue', { request: approval, total: 2, disabled: false }, ['answer'])
    await button(p, '折叠请求').press(how)
    // CHECK decisions-collapse-keys
    assert.equal(await p.locator('.request-content').isVisible(), false)
    await button(p, '展开请求').press(how)
    await tick(p)
    assert.ok(await p.locator('.request-content').isVisible())
    assert.deepEqual(await emitted(p), [])
  }
})

test('on mobile the first transcript tap closes the front notification before toggling fullscreen', () =>
  workbench(async (ctx) => {
    const { page: p, open, chat, windowWrites } = ctx
    await open()
    const message = chat.getByText('项目 A 最近消息', { exact: true })
    await message.waitFor()
    await issue(ctx)
    await button(stack(p), '输入').waitFor()
    const before = await p.locator('.workspace').getAttribute('class')
    await message.tap()
    await gone(stack(p))
    // CHECK decisions-phone-tap-text
    assert.equal(await p.locator('.workspace').getAttribute('class'), before)
    assert.deepEqual(windowWrites, [])
  }, phone))

test('hidden prompt retention bound drops oldest local entries while a read is pending', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    const keys = Array.from({ length: 8193 }, (_, i) => 'r' + i)
    const source = {
      scope: { target: 'east', epoch: 'e', threadId: 't' },
      title: '合成',
      environment: '环境',
      keys,
      revision: 1,
    }
    const item = (key) => ({
      key,
      method: 'agentMessage/asyncQuestion',
      title: key,
      options: [],
      blocking: false,
      contextVersion: 'a'.repeat(64),
      questions: [{ id: key, question: '题目' + key }],
    })
    const pending = [item(keys[0]), item(keys.at(-1))]
    const gate = new Promise((resolve) => (window.resume = resolve))
    await window.mount('InteractionDock.vue', {
      sources: [source],
      status: () => 'ready',
      automatic: () => true,
      canNotify: () => true,
      busy: false,
      ref: (el) => (window.host = el),
      read: async () => {
        await gate
        return {
          pending,
          needsAttention: true,
          permitted: true,
          messagePermitted: true,
          complete: true,
          blocked: false,
        }
      },
      responseState: () => undefined,
      respond: async () => {
        throw Error('只读测试')
      },
    })
    window.host.open(source)
  })
  await button(p, '关闭待处理交互').click()
  // The placeholder is the oldest key in the local set and is evicted, too.
  assert.ok(await stack(p).isVisible())
  await p.evaluate(() => window.resume())
  await stack(p).getByText('题目r0', { exact: true }).waitFor()
  // CHECK decisions-hidden-limit
  assert.equal(await stack(p).getByText('题目r8192', { exact: true }).count(), 0)
  assert.equal(await p.locator('.interaction-stack-preview').count(), 0)
})

test('inline approval source visibility, portrait and landscape heading compression and single-tab fallback', async (t) => {
  const p = await component(t, { viewport: { width: 320, height: 740 } })
  await p.evaluate(async () => {
    const req = (key, submitted = false) => ({
      key,
      title: '审批' + key,
      submitted,
      method: 'item/commandExecution/requestApproval',
      command: '示例',
      options: ['accept', 'decline'],
      contextVersion: 'a'.repeat(64),
    })
    const pending = [
      req('A'),
      req('B', true),
      {
        ...req('C'),
        method: 'item/tool/requestUserInput',
        options: [],
        questions: [{ id: 'q', question: '问题' }],
      },
    ]
    await window.mount('workspace/InteractionCenter.vue', {
      scope: { target: 'east', epoch: 'e', threadId: 't' },
      title: '会话',
      environment: '环境',
      revision: 1,
      pendingKeys: pending.map((item) => item.key),
      hiddenKeys: [],
      complete: true,
      connected: true,
      busy: false,
      read: async () => ({
        pending,
        needsAttention: true,
        permitted: true,
        messagePermitted: true,
        complete: true,
        blocked: false,
      }),
      responseState: () => undefined,
      respond: async () => {
        throw Error('只读测试')
      },
    })
  })
  const cards = p.locator('.request-card')
  const first = cards.nth(0)
  await first.waitFor()
  // CHECK decisions-inline-css
  assert.equal(await first.locator('.request-caption').isVisible(), false)
  assert.ok(await cards.nth(1).locator('.request-caption').isVisible())
  assert.equal(await first.locator('.request-origin').isVisible(), false)
  assert.ok(await cards.nth(2).locator('.request-origin').isVisible())
  await first.locator('summary').click()
  await p.setViewportSize({ width: 810, height: 380 })
  await tick(p)
  // CHECK decisions-inline-heading
  assert.equal(await first.locator('.request-heading').isVisible(), false)
  assert.match(
    await first.locator('summary').evaluate((el) => getComputedStyle(el, '::before').content),
    /审批A/,
  )
  await first.locator('summary').click()
  assert.ok(await first.locator('.request-heading').isVisible())
  const focus = await p.evaluate(async () => {
    const { focusPendingAction } = await import('/src/interactionFocus.ts')
    const root = document.createElement('section')
    root.innerHTML = '<button class="interaction-close">关闭</button>'
    document.body.appendChild(root)
    focusPendingAction(root, false)
    const main = root.contains(document.activeElement)
    focusPendingAction(root)
    return [main, root.contains(document.activeElement)]
  })
  // CHECK decisions-fallback-only
  assert.deepEqual(focus, [false, true])
})
