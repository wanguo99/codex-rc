import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { presentQuestions } from './question-cards.mjs'

const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const focused = (item) => item.evaluate((el) => el === document.activeElement)

for (const mode of ['click', 'Enter', 'Space', 'touch']) {
  const mobile = mode === 'touch'
  test(
    'W18-561–564 consecutive Escape restores the surviving question then the original composer · ' + mode,
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, sessionRow, windowWrites, interactionWrites, commandWrites } = ctx
          page.setDefaultTimeout(8000)
          ctx.updateAttention(false, undefined, false)
          await loginWorkspace(ctx)
          const chat = sessionRow('项目 A').locator('.thread-row')
          if (mobile) await chat.tap()
          else await chat.click()
          const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
          await composer.fill('保留草稿')
          const questions = ['甲', '乙'].map((id) => ({
            id,
            header: '问题' + id,
            question: '请回答' + id,
            isOther: true,
          }))
          presentQuestions(ctx, questions, false, true)
          const front = page.locator('.interaction-dock')
          const banner = front.locator('.interaction-banner-main')
          const preview = page.locator('.interaction-stack-preview').filter({ hasText: '请回答乙' })
          await preview.waitFor()
          assert.match(await front.innerText(), /请回答甲/)
          await composer.focus()
          await banner.focus()
          assert.ok(await focused(banner))
          if (mode === 'touch') await preview.tap()
          else if (mode === 'click') await preview.click()
          else await preview.press(mode)
          await front.getByText('请回答乙', { exact: true }).waitFor()
          assert.match(await front.innerText(), /请回答乙/)
          assert.equal(await front.evaluate((el) => el.contains(document.activeElement)), true)
          await page.keyboard.press('Escape')
          await tick(page)
          assert.match(await front.innerText(), /请回答甲/)
          assert.equal(await focused(front), true)
          assert.equal(await preview.count(), 0)
          await page.keyboard.press('Escape')
          await tick(page)
          assert.equal(await front.count(), 0)
          assert.equal(await focused(composer), true)
          assert.equal(await composer.inputValue(), '保留草稿')
          assert.equal(ctx.controls.windowFixtures.east.length, 2)
          assert.deepEqual(windowWrites, [])
          assert.deepEqual(interactionWrites, [])
          assert.deepEqual(commandWrites, [])
        },
        mobile ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {},
      ),
  )
}

test('W18-563 focus moved outside while closing a preview is preserved', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, windowWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
    await composer.fill('保留已有内容')
    presentQuestions(
      ctx,
      ['甲', '乙'].map((id) => ({ id, question: '请回答' + id, isOther: true })),
      false,
      true,
    )
    const panel = page.locator('.interaction-dock')
    await page.locator('.interaction-stack-preview').click()
    await panel.getByText('请回答乙', { exact: true }).waitFor()
    assert.equal(await panel.evaluate((el) => el.contains(document.activeElement)), true)
    // Transfer focus in the same event turn, before Vue replaces the active card.
    await composer.evaluate((external) => {
      document.activeElement.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }),
      )
      external.focus()
    })
    await tick(page)
    assert.match(await panel.innerText(), /请回答甲/)
    assert.equal(await focused(composer), true)
    assert.equal(await composer.inputValue(), '保留已有内容')
    assert.deepEqual(windowWrites, [])
  }))

for (const mode of ['click', 'Enter', 'Space', 'touch']) {
  test('W18-558–560/873 a second preview keeps origin through all five local closures · ' + mode, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, windowWrites } = ctx
        page.setDefaultTimeout(8000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const ids = ['甲', '乙', '丙', '丁', '戊']
        const questions = ids.map((id) => ({ id, question: '待确认' + id, header: '合成问题' }))
        presentQuestions(ctx, questions, false, true)
        const front = page.locator('.interaction-dock')
        const next = page.locator('.interaction-stack-preview')
        const origin = page.getByRole('button', { name: '快捷处理 项目 A', exact: true })
        await next.nth(1).waitFor()
        assert.equal(await next.count(), 2)
        assert.match(await next.nth(1).innerText(), /另有 2 项/)
        assert.match(await next.nth(1).innerText(), /待确认丙/)
        await origin.focus()
        await front.locator('.interaction-banner-main').focus()
        if (mode === 'click') await next.nth(1).click()
        else if (mode === 'touch') await next.nth(1).tap()
        else await next.nth(1).press(mode)
        for (const id of ['丙', '甲', '乙', '丁', '戊']) {
          await front.getByText('待确认' + id, { exact: true }).waitFor()
          assert.equal(await front.getByText('待确认' + id, { exact: true }).isVisible(), true)
          assert.equal(await focused(front), true)
          assert.equal(await front.locator('.dialog-header').count(), 0)
          await page.keyboard.press('Escape')
          await tick(page)
        }
        assert.equal(await front.count(), 0)
        assert.equal(await focused(origin), true)
        assert.equal(ctx.controls.windowFixtures.east.length, 5)
        await origin.click()
        await front.getByText('待确认甲', { exact: true }).waitFor()
        assert.equal(await focused(front.locator('.interaction-banner-main')), true)
        assert.deepEqual(windowWrites, [])
      },
      mode === 'touch' ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {},
    ),
  )
}

for (const mode of ['stay', 'move', 'hide']) {
  test('W18-565–569 manual open while the request is still loading · ' + mode, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, windowWrites, controls, versions } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
      await composer.fill('保留草稿')
      const origin = page.getByRole('button', { name: '快捷处理 项目 A', exact: true })
      const panel = page.locator('.interaction-dock')
      const banner = panel.locator('.interaction-banner-main')
      const path = '**/targets/east/threads/shared/interactions'
      const loading = page.waitForRequest(path)
      const release = Promise.withResolvers()
      await page.route(
        path,
        async (route) => {
          await release.promise
          await route.fallback()
        },
        { times: 1 },
      )
      const questions = ['甲', '乙'].map((id) => ({ id, question: '待核对' + id, header: '测试问题' }))
      const requests = presentQuestions(ctx, questions, false, true)
      let finished
      try {
        await loading
        await origin.click()
        await panel.waitFor()
        await tick(page)
        assert.equal(await focused(banner), true)
        assert.match(await panel.innerText(), /正在核对请求/)
        if (mode === 'move') await composer.focus()
        if (mode === 'hide') {
          await panel.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
          await panel.waitFor({ state: 'detached' })
          assert.equal(await focused(origin), true)
        }
        finished = page.waitForResponse(path)
      } finally {
        release.resolve()
      }
      await finished
      await tick(page)
      if (mode === 'hide') {
        versions.east.revision++
        const refreshed = page.waitForResponse(
          async (response) =>
            response.url().endsWith('/targets/east/pending') &&
            response.ok() &&
            (await response.json()).revision === versions.east.revision,
        )
        ctx.publish()
        await refreshed
        await origin.waitFor()
        await tick(page)
        assert.equal(await panel.count(), 0)
        assert.equal(await origin.isVisible(), true)
        await Promise.all([page.waitForResponse(path), origin.click()])
      }
      await panel.getByText('待核对甲', { exact: true }).waitFor()
      await tick(page)
      assert.match(await panel.innerText(), /待核对甲/)
      assert.equal(await focused(mode === 'move' ? composer : banner), true)
      assert.equal(await composer.inputValue(), '保留草稿')
      assert.match(await page.locator('.interaction-stack-preview').innerText(), /待核对乙/)
      assert.deepEqual(
        controls.windowFixtures.east.map((r) => r.key),
        requests.map((r) => r.key),
      )
      assert.deepEqual(windowWrites, [])
    }),
  )
}

const phone = { hasTouch: true, viewport: { width: 390, height: 820 } }
const fullPage = (page) => page.locator('.workspace.chat-fullscreen')
const tapBlank = (page) => page.locator('.chat .transcript').tap({ position: { x: 3, y: 20 } })
const question = (id) => ({ id, question: '待确认' + id, header: '合成题', isOther: true })
const untouched = (ctx) =>
  assert.deepEqual(
    [ctx.windowWrites, ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites],
    [[], [], [], []],
  )
async function openProject(ctx) {
  ctx.page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  const text = ctx.page.locator('.chat .transcript').getByText('项目 A 最近消息', { exact: true })
  await text.waitFor()
  return text
}
test('W18-950/951 reading mode preserves the inline answer and the message draft', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      await openProject(ctx)
      const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
      await composer.fill('消息草稿')
      await composer.blur()
      presentQuestions(ctx, [question('甲')], false, true)
      const answer = page.locator('.reader-inline-interaction').getByPlaceholder('输入其他操作或答案')
      await answer.fill('保留这份回答')
      await answer.blur()
      for (const reading of [true, false]) {
        await tapBlank(page)
        await fullPage(page).waitFor({ state: reading ? 'visible' : 'hidden' })
        assert.equal(await fullPage(page).count(), reading ? 1 : 0)
        assert.equal(await page.locator('.chat-header').isVisible(), !reading)
        assert.equal(await composer.isVisible(), !reading)
        assert.equal(await answer.isVisible(), true)
        assert.equal(await answer.inputValue(), '保留这份回答')
        assert.equal(await page.locator('.interaction-window-stack').count(), 0)
        untouched(ctx)
      }
      assert.equal(await composer.inputValue(), '消息草稿')
    },
    { ...phone, personal: { revision: 1, settings: { autoInteractionPopup: false } } },
  ))

for (const mobile of [false, true]) {
  test(
    'W18-946–949 tap the transcript to hide one card, then the batch · ' + (mobile ? 'phone' : 'desktop'),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page } = ctx
          const text = await openProject(ctx)
          presentQuestions(ctx, [question('甲'), question('乙')], true)
          const panel = page.locator('.interaction-dock')
          const preview = page.locator('.interaction-stack-preview')
          const tap = () => (mobile ? text.tap() : text.click())
          await preview.waitFor()
          assert.match(await panel.innerText(), /待确认甲/)
          await tap()
          await panel.getByText('待确认乙', { exact: true }).waitFor()
          assert.match(await panel.innerText(), /待确认乙/)
          assert.equal(await preview.count(), 0)
          assert.equal(await fullPage(page).count(), 0)
          await tap()
          await panel.waitFor({ state: 'detached' })
          assert.equal(await panel.count(), 0)
          assert.equal(await fullPage(page).count(), 0)
          await page.getByRole('button', { name: '查看待处理交互', exact: true }).click()
          await preview.waitFor()
          assert.match(await panel.innerText(), /待确认甲/)
          assert.match(await preview.innerText(), /待确认乙/)
          untouched(ctx)
        },
        mobile ? phone : {},
      ),
  )
}

test('W18-954 a new card takes the first tap during reading without losing the message draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const text = await openProject(ctx)
    const composer = page.getByRole('textbox', { name: '会话消息输入', exact: true })
    await composer.fill('阅读前草稿')
    await composer.blur()
    await tapBlank(page)
    await fullPage(page).waitFor()
    presentQuestions(ctx, [question('阅读时到达')], false, true)
    const panel = page.locator('.interaction-dock')
    await panel.getByText('待确认阅读时到达', { exact: true }).waitFor()
    await text.tap()
    await panel.waitFor({ state: 'detached' })
    assert.equal(await panel.count(), 0)
    assert.equal(await fullPage(page).count(), 1)
    assert.equal(await page.locator('.chat-header').isVisible(), false)
    assert.equal(await composer.isVisible(), false)
    await text.tap()
    await fullPage(page).waitFor({ state: 'hidden' })
    assert.equal(await composer.inputValue(), '阅读前草稿')
    assert.equal(await page.getByRole('button', { name: '查看待处理交互', exact: true }).isVisible(), true)
    untouched(ctx)
  }, phone))

// A pending index can arrive before its directory page. Vue moves the existing
// row when that page promotes it to the pending tier, which can blur a button.
for (const moveAway of [false, true]) {
  test('W18-561/563/565/567 late promotion preserves the current focus after Escape · ' + moveAway, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, updateAttention, interactionWrites, commandWrites } = ctx
      page.setDefaultTimeout(7000)
      updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const row = sessionRow('项目 A').locator('.thread-row')
      const quick = sessionRow('项目 B').locator('.quick-key')
      const accept = page.getByRole('button', { name: '同意本次', exact: true })
      const search = page.getByLabel('搜索会话', { exact: true })
      await sessionRow('项目 B').waitFor()
      const gate = Promise.withResolvers()
      const hold = async (route) => {
        await gate.promise
        await route.fallback()
      }
      await page.route('**/targets/west/active-threads', hold)
      await page.route('**/targets/west/threads?*', hold)
      try {
        await row.focus()
        updateAttention(true)
        await accept.waitFor()
        assert.ok(await focused(accept))
        await page.keyboard.press('Escape')
        await accept.waitFor({ state: 'detached' })
        assert.ok(await focused(row))
        await quick.press('Enter')
        await accept.waitFor()
        assert.ok(await focused(accept))
        await page.keyboard.press('Escape')
        await accept.waitFor({ state: 'detached' })
        assert.ok(await focused(quick))
        if (moveAway) await search.focus()
        const first = page.locator('.thread-entry').first()
        assert.match(await first.innerText(), /项目 A/)
        const incoming = page.waitForResponse('**/targets/west/threads?*')
        gate.resolve()
        assert.ok((await incoming).ok())
        await first.filter({ hasText: '项目 B' }).waitFor()
        await tick(page)
        assert.ok(await focused(moveAway ? search : quick))
        assert.deepEqual([interactionWrites, commandWrites], [[], []])
      } finally {
        gate.resolve()
      }
    }),
  )
}

function assertNoReplies(ctx) {
  assert.deepEqual([ctx.windowWrites, ctx.interactionWrites, ctx.commandWrites], [[], [], []])
}

test('W18-276/278 an unrelated search field keeps both focus and selection when approval arrives', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, updateAttention } = ctx
    page.setDefaultTimeout(6000)
    updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    const search = page.getByRole('textbox', { name: '搜索会话', exact: true })
    const accept = page.getByRole('button', { name: '同意本次', exact: true })
    for (const text of ['', '项目']) {
      await search.fill(text)
      await search.selectText()
      updateAttention(true, text ? 'filled' : 'empty')
      await accept.waitFor()
      await tick(page)
      assert.ok(await accept.isEnabled())
      assert.ok(await focused(search))
      assert.equal(await search.inputValue(), text)
      assert.deepEqual(await search.evaluate((el) => [el.selectionStart, el.selectionEnd]), [0, text.length])
      updateAttention(false)
      await accept.waitFor({ state: 'detached' })
      assertNoReplies(ctx)
    }
  }))

for (const key of ['click', 'Enter', 'Space']) {
  test('W18-555/556/557 approval preview focuses its own accept without submitting · ' + key, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, b } = ctx
      page.setDefaultTimeout(6000)
      const requests = ['first', 'second'].map((id) => ({
        key: id,
        title: id,
        method: 'item/commandExecution/requestApproval',
        command: 'echo ' + id,
        cwd: '/fixture/project',
        reason: '',
        submitted: false,
        options: ['accept', 'decline'],
        contextIncomplete: false,
      }))
      controls.windowFixtures = { east: [], west: requests }
      b.pendingKeys = requests.map((item) => item.key)
      b.pendingCount = requests.length
      await loginWorkspace(ctx)
      const preview = page.locator('.interaction-stack-preview')
      const context = page.locator('.interaction-banner-context')
      const accept = page.getByRole('button', { name: '同意本次', exact: true })
      await context.filter({ hasText: 'echo first' }).waitFor()
      assert.ok(await focused(accept))
      if (key === 'click') await preview.click()
      else await preview.press(key)
      await context.filter({ hasText: 'echo second' }).waitFor()
      await tick(page)
      assert.ok(await accept.isEnabled())
      assert.ok(await focused(accept))
      assert.equal(await page.locator('.interaction-expanded').count(), 0)
      assertNoReplies(ctx)
      await page.keyboard.press('Escape')
      await context.filter({ hasText: 'echo first' }).waitFor()
      await tick(page)
      assert.ok(await focused(accept))
      assertNoReplies(ctx)
    }),
  )
}

for (const move of [false, true]) {
  test('W18-565/566/567 an approval replacing a loading card respects the new focus · ' + move, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, updateAttention } = ctx
      page.setDefaultTimeout(7000)
      updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const opener = page.getByRole('button', { name: '快捷处理 项目 B', exact: true })
      const other = page.getByRole('button', { name: '搜索会话', exact: true })
      const path = '**/targets/west/threads/shared/interactions'
      const gate = Promise.withResolvers()
      await page.route(path, async (route) => {
        await gate.promise
        await route.fallback()
      })
      const loading = page.waitForRequest(path)
      try {
        updateAttention(true, 'later')
        await loading
        await opener.focus()
        assert.ok(await focused(opener))
        await opener.click()
        const banner = page.locator('.interaction-banner-main')
        await banner.waitFor()
        await tick(page)
        assert.match(await page.locator('.interaction-dock').innerText(), /正在核对请求/)
        assert.ok(await focused(banner))
        if (move) {
          await other.focus()
          assert.ok(await focused(other))
        }
        await page.evaluate(() => {
          window.acceptFocused = false
          document.addEventListener('focusin', (event) => {
            if (event.target.matches('.interaction-banner-buttons .primary')) window.acceptFocused = true
          })
        })
      } finally {
        gate.resolve()
      }
      const accept = page.getByRole('button', { name: '同意本次', exact: true })
      await accept.waitFor()
      await tick(page)
      assert.ok(await accept.isEnabled())
      assert.equal(await page.evaluate(() => window.acceptFocused), !move)
      assert.ok(await focused(move ? other : accept))
      assertNoReplies(ctx)
    }),
  )
}
