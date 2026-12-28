import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { presentQuestions } from './question-cards.mjs'
import { loggedIn } from './logged-in.mjs'
import { assertDirectoryCreation } from './directory-browser.mjs'

test('lifecycle: browsing Linux directories clears stale choices across targets and epochs', () =>
  assertDirectoryCreation({ windows: false }))

test('lifecycle: mobile creation in a new Windows directory without any recent directories', () =>
  assertDirectoryCreation({ windows: true }))

test('lifecycle: renaming keeps the draft through pointer interactions outside the dialog', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites, created, row, versions, publish }) => {
    const title = '重命名测试会话'
    created.push({ target: 'west', thread: row('created-1', title) })
    versions.west.revision++
    publish()
    const entry = sessionRow(title)
    const rename = page.getByRole('dialog', { name: '重命名会话', exact: true })
    const name = rename.getByLabel('新名称')
    async function openRename() {
      await entry.locator('.row-more').click()
      await entry.locator('.row-quick-actions').getByRole('button', { name: '重命名', exact: true }).click()
      await rename.waitFor()
    }

    for (const width of [1280, 390]) {
      await page.setViewportSize({ width, height: 800 })
      await openRename()
      assert.equal(await name.inputValue(), title)
      const draft = '拖选时保留这段尚未保存的新名称'
      await name.fill(draft)
      const input = await name.boundingBox()
      assert.ok(input)
      const y = input.y + input.height / 2
      await page.mouse.move(input.x + Math.min(input.width / 2, 180), y)
      await page.mouse.down()
      await page.mouse.move(5, y, { steps: 8 })
      await page.mouse.up()
      assert.ok(await rename.isVisible(), 'Releasing a text selection over the backdrop must keep the dialog')
      await page.mouse.click(5, 5)
      assert.ok(await rename.isVisible(), 'Clicking the backdrop must keep the dialog')
      assert.equal(await name.inputValue(), draft)
      assert.equal(lifecycleWrites.length, 0)

      if (width === 1280) await rename.getByTitle('关闭', { exact: true }).click()
      else await name.press('Escape')
      await rename.waitFor({ state: 'detached' })
    }

    await openRename()
    assert.equal(await name.inputValue(), title)
    await name.fill('保存的新名称')
    await rename.getByRole('button', { name: '重命名会话', exact: true }).click()
    await rename.waitFor({ state: 'detached' })
    await sessionRow('保存的新名称').waitFor()
    assert.deepEqual(
      lifecycleWrites.map(({ action, body }) => [action, body.name]),
      [['rename', '保存的新名称']],
    )
  })
})

test('lifecycle: historical preview never resumes until an explicit click', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites }) => {
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    await sessionRow('历史项目').locator('.thread-row').click()
    await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
    const resume = page.getByRole('button', { name: '恢复会话', exact: true })
    await resume.waitFor()
    const centered = () =>
      resume.evaluate((button) => {
        const box = button.getBoundingClientRect()
        const chat = button.closest('.chat').getBoundingClientRect()
        return Math.abs(box.x + box.width / 2 - chat.x - chat.width / 2) < 1
      })
    assert.ok(await centered())
    await page.setViewportSize({ width: 390, height: 844 })
    assert.ok(await centered())
    assert.equal(lifecycleWrites.length, 0)
    await resume.click()
    await resume.waitFor({ state: 'detached' })
    assert.equal(lifecycleWrites.length, 1)
    assert.ok(lifecycleWrites[0].path.endsWith('/targets/west/threads/older-id/resume'))
  })
})

test('interactions: approval takes focus from a row, can be reopened and does not trap Tab', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, updateAttention, sessionRow, interactionWrites } = ctx
    page.setDefaultTimeout(6000)
    updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const row = sessionRow('项目 A').locator('.thread-row')
    const quick = sessionRow('项目 B').locator('.quick-key')
    const accept = page.getByRole('button', { name: '同意本次', exact: true })
    const focused = (item) => item.evaluate((el) => document.activeElement === el)
    await row.focus()
    updateAttention(true)
    await accept.waitFor()
    assert.ok(await focused(accept))
    assert.notEqual(await accept.evaluate((el) => getComputedStyle(el).outlineStyle), 'none')
    await page.keyboard.press('Shift+Tab')
    const reject = page.getByRole('button', { name: '拒绝', exact: true })
    assert.ok(await focused(reject))
    await page.keyboard.press('Escape')
    await accept.waitFor({ state: 'detached' })
    assert.ok(await focused(row))
    await quick.press('Enter')
    await accept.waitFor()
    assert.ok(await focused(accept))
    await page.keyboard.press('Escape')
    await accept.waitFor({ state: 'detached' })
    assert.ok(await focused(quick))
    assert.deepEqual(interactionWrites, [])
  })
})

test('interactions: approval waits for the workspace to be available and respects composition', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, updateAttention, sessionRow, interactionWrites } = ctx
    page.setDefaultTimeout(6000)
    updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const editor = page.getByLabel('会话消息输入', { exact: true })
    const accept = page.locator('.interaction-banner-buttons .primary')
    await editor.focus()
    await editor.dispatchEvent('compositionstart')
    updateAttention(true, 'ime')
    await accept.waitFor()
    assert.ok(await editor.evaluate((node) => node === document.activeElement))
    await editor.dispatchEvent('compositionend')
    updateAttention(false)
    await accept.waitFor({ state: 'detached' })
    const workspace = page.locator('.workspace')
    await workspace.evaluate((el) => (el.inert = true))
    updateAttention(true, 'blocked')
    await accept.waitFor()
    assert.ok(await accept.evaluate((node) => node !== document.activeElement))
    await workspace.evaluate((el) => (el.inert = false))
    await page.locator('.interaction-banner-buttons .primary:focus').waitFor()
    assert.deepEqual(interactionWrites, [])
  })
})

test('interactions: next approval gets focus only after the first receipt and ignores held Enter', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, controls, b, windowWrites } = ctx
    page.setDefaultTimeout(7000)
    const pending = ['first', 'second'].map((key) => ({
      key,
      title: key,
      method: 'item/commandExecution/requestApproval',
      command: 'echo ' + key,
      cwd: '/fixture/project',
      reason: '',
      submitted: false,
      options: ['accept', 'decline'],
      contextIncomplete: false,
    }))
    controls.windowFixtures = { east: [], west: pending }
    b.pendingKeys = pending.map((item) => item.key)
    b.pendingCount = pending.length
    await loginWorkspace(ctx)
    const release = Promise.withResolvers()
    await page.route('**/interactions/first/responses', async (route) => {
      await release.promise
      await route.fallback()
    })
    const allow = page.locator('.interaction-banner-buttons .primary')
    await page.locator('.interaction-banner-context').filter({ hasText: 'echo first' }).waitFor()
    assert.ok(await allow.evaluate((node) => node === document.activeElement))
    try {
      await page.keyboard.down('Enter')
      await page.locator('.interaction-banner-context').filter({ hasText: 'echo second' }).waitFor()
      assert.ok(await allow.isDisabled())
    } finally {
      release.resolve()
    }
    await page.locator('.interaction-banner-buttons .primary:enabled:focus').waitFor()
    await page.keyboard.down('Enter')
    await page.keyboard.up('Enter')
    assert.ok(await allow.isVisible())
    assert.deepEqual(
      windowWrites.map((item) => item.key),
      ['first'],
    )
  })
})

test('interactions: Escape on a promoted question restores the next card without answering', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, updateAttention, windowWrites } = ctx
    page.setDefaultTimeout(6000)
    updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    presentQuestions(
      ctx,
      ['第一题', '第二题'].map((question, i) => ({ id: 'q' + i, header: '说明', question, isOther: true })),
      false,
    )
    await page.locator('.interaction-stack-preview').filter({ hasText: '第二题' }).press('Enter')
    const panel = page.locator('.interaction-dock')
    await panel.filter({ hasText: '第二题' }).waitFor()
    await page.keyboard.press('Escape')
    await panel.filter({ hasText: '第一题' }).waitFor()
    assert.ok(await panel.evaluate((el) => el === document.activeElement))
    await page.keyboard.press('Escape')
    await panel.waitFor({ state: 'detached' })
    assert.deepEqual(windowWrites, [])
  })
})

for (const typing of [true, false])
  test('interactions: approval focus and steering while typing=' + typing, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, a, controls, versions, publish, commandWrites, windowWrites } = ctx
      ctx.updateAttention(false, undefined, false)
      // This case steers a turn the user can already see. Only the approval
      // arrives while typing. A new turn during preflight must stop the send.
      Object.assign(a, { status: 'active', activeTurnId: 'fixture-active' })
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').click()
      page.setDefaultTimeout(6000)
      await page.locator('.composer-stop:enabled').waitFor()
      const input = page.getByLabel('会话消息输入')
      await input.fill(typing ? '继续补充' : '')
      await input.focus()
      const approval = {
        key: 'steer-approval',
        title: '审批测试',
        method: 'item/commandExecution/requestApproval',
        command: 'echo fixture',
        cwd: '/fixture/project',
        reason: '',
        submitted: false,
        options: ['accept', 'decline'],
        contextIncomplete: false,
      }
      controls.windowFixtures = { east: [approval], west: [] }
      Object.assign(a, {
        flags: ['waitingOnApproval'],
        needsAttention: true,
        blockingAttention: true,
        pendingKeys: [approval.key],
        pendingCount: 1,
      })
      versions.east.revision++
      publish()
      const allow = page.getByRole('button', { name: '同意本次', exact: true })
      await allow.waitFor()
      assert.ok(await (typing ? input : allow).evaluate((el) => el === document.activeElement))
      if (typing) {
        await Promise.all([
          page.waitForResponse('**/targets/east/threads/shared/messages'),
          page.locator('button.send:enabled').click(),
        ])
        assert.equal(commandWrites.length, 1)
        assert.equal(commandWrites[0].body.expectedTurnId, 'fixture-active')
        assert.equal(commandWrites[0].body.text, '继续补充')
      }
      assert.equal(windowWrites.length, 0)
    })
  })

test('interactions: mobile transcript tap dismisses approval before fullscreen', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, interactionWrites } = ctx
      page.setDefaultTimeout(5000)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      const stack = page.locator('.interaction-window-stack')
      await stack.getByRole('button', { name: '查看详情', exact: true }).click()
      const choices = stack.locator('.request-approval button.option')
      await choices.first().waitFor()
      assert.match(await choices.first().innerText(), /拒绝/)
      assert.match(await choices.last().innerText(), /允许/)
      await stack.getByRole('button', { name: '收起交互面板' }).click()
      const chat = page.locator('.transcript')
      const tap = () => chat.tap({ position: { x: 3, y: 10 } })
      await tap()
      await stack.getByRole('button', { name: '同意本次' }).waitFor({ state: 'hidden' })
      assert.equal(await page.locator('.workspace.chat-fullscreen').count(), 0)
      await tap()
      await page.locator('.workspace.chat-fullscreen').waitFor()
      assert.equal(interactionWrites.length, 0)
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  )
})

test('interactions: dismissing a banner is not approval or resolution', async () => {
  await loggedIn(async ({ page, sessionRow, interactionWrites, updateAttention }) => {
    const banner = page.getByRole('region', { name: '待处理交互', exact: true })
    await banner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
    await banner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await banner.waitFor({ state: 'detached' })
    await sessionRow('项目 B').locator('.red-dot').waitFor()
    assert.equal(interactionWrites.length, 0)
    updateAttention(false)
    await sessionRow('项目 B').locator('.red-dot').waitFor({ state: 'detached' })
    assert.equal(interactionWrites.length, 0)
  })
})

test('lifecycle: delete diagnostics only include verified unloaded side chats after explicit review', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites, created, row, versions, publish }) => {
    const title = '占用诊断测试'
    const threadId = 'delete-blocked'
    const { epoch } = versions.west
    created.push({ target: 'west', thread: row(threadId, title) })
    versions.west.revision++
    publish()
    const side = {
      threadId: 'side-1',
      title: '合成侧聊',
      relation: 'attached',
      status: 'notLoaded',
      persistent: true,
      canInclude: true,
    }
    const saved = [side, { ...side, threadId: 'side-2', title: null }]
    let checks = 0
    let response = {
      targetId: 'west',
      epoch,
      threadId,
      reason: 'active_references',
      activeReferenceCount: 2,
      truncated: false,
      items: [
        { ...side, status: 'idle', canInclude: false },
        { ...side, threadId: 'fork-1', relation: 'fork', status: 'active', canInclude: false, title: null },
      ],
    }
    await page.route('**/targets/west/threads/delete-blocked/delete-diagnostics?*', (route) => {
      const query = new URL(route.request().url()).searchParams
      assert.equal(route.request().method(), 'GET')
      assert.equal(query.get('epoch'), epoch)
      assert.equal(query.get('archived'), 'false')
      checks++
      return route.fulfill({ json: response })
    })
    await page.setViewportSize({ width: 360, height: 720 })
    const entry = sessionRow(title)
    await entry.locator('.row-more').click()
    await entry.locator('.quick-delete').click()
    const dialog = page.getByRole('dialog', { name: '永久删除会话' })
    const button = (name) => dialog.getByRole('button', { name, exact: true })
    const boxes = dialog.getByRole('checkbox')
    await button('确认删除').waitFor()
    assert.equal(checks, 0)
    await button('检查占用').click()
    await dialog.getByText(/已核验活跃引用：2/).waitFor()
    await dialog.getByText('合成侧聊', { exact: true }).waitFor()
    await dialog.getByText('side-1', { exact: true }).waitFor()
    await dialog.getByText('附属会话 · 已加载 · 空闲', { exact: true }).waitFor()
    await dialog.getByText('分支会话 · 运行中', { exact: true }).waitFor()
    await dialog.getByText(/在原终端退出/).waitFor()
    assert.equal(await boxes.count(), 0)
    assert.equal(await button('确认删除').count(), 0)
    response = {
      ...response,
      epoch: 'stale',
      items: saved,
      reason: 'attached_dependency',
      activeReferenceCount: 0,
    }
    await button('复查占用').click()
    await dialog.getByText(/检查失败/).waitFor()
    assert.equal(await boxes.count(), 0)
    response = { ...response, epoch, truncated: true }
    await button('复查占用').click()
    await dialog.getByText(/仅显示部分/).waitFor()
    assert.equal(await boxes.count(), 0)
    response = { ...response, truncated: false, items: [side, { ...saved[1], canInclude: false }] }
    await button('复查占用').click()
    await dialog.getByText('附属会话 · 未加载', { exact: true }).waitFor()
    assert.equal(await boxes.count(), 0)
    response = { ...response, items: saved }
    await button('复查占用').click()
    const review = button('核对删除范围')
    await boxes.first().check()
    assert.equal(await dialog.getByText('终端侧聊 · 未加载', { exact: true }).count(), 2)
    assert.equal(await review.isDisabled(), true)
    await boxes.last().check()
    await review.click()
    const confirm = button('确认删除主会话及 2 个侧聊')
    await confirm.waitFor()
    await button('返回选择').click()
    await button('复查占用').click()
    await boxes.first().waitFor()
    assert.equal(await boxes.first().isChecked(), false)
    assert.equal(await review.isDisabled(), true)
    await boxes.last().check()
    await boxes.first().check()
    await review.click()
    await confirm.waitFor()
    assert.equal(checks, 6)
    assert.equal(lifecycleWrites.length, 0)
    assert.ok(await dialog.locator('form').evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
    await confirm.click()
    // The synthetic server rejects a race after the check. No automatic retry or retained consent.
    await dialog.getByText(/已核验活跃引用：2/).waitFor()
    assert.equal(await confirm.count(), 0)
    assert.equal(lifecycleWrites.length, 1)
    assert.equal(lifecycleWrites[0].body.confirmId, threadId)
    assert.deepEqual(lifecycleWrites[0].body.savedSideChatIds, ['side-1', 'side-2'])
  })
})

for (const action of ['create', 'rename'])
  test('lifecycle: a failed ' + action + ' dialog import unblocks the list without a write', () =>
    loggedIn(async ({ page, sessionRow, created, row, versions, publish, lifecycleWrites }) => {
      const title = '会话操作测试'
      created.push({ target: 'west', thread: row('created-1', title) })
      versions.west.revision++
      publish()
      const entry = sessionRow(title)
      await entry.waitFor()
      const start = page.getByRole('button', { name: '新建会话', exact: true })
      const more = entry.locator('.row-more')
      if (action === 'rename') await more.click()
      // Block only a script imported after the fixture has fully loaded.
      let release
      const gate = new Promise((resolve) => (release = resolve))
      await page.route('**/*.js', async (route) => {
        await gate
        await route.abort()
      })
      const loading = page.getByRole('dialog', { name: '正在加载会话操作' })
      try {
        const trigger =
          action === 'create' ? start : entry.getByRole('button', { name: '重命名', exact: true })
        await trigger.click()
        await loading.waitFor({ timeout: 5000 })
      } finally {
        release()
      }
      await page.getByText('会话操作加载失败，请刷新页面后重试。', { exact: true }).waitFor({ timeout: 5000 })
      await loading.waitFor({ state: 'detached' })
      await more.click()
      await entry.getByRole('button', { name: '重命名', exact: true }).waitFor()
      assert.deepEqual(lifecycleWrites, [])
    }),
  )

test('lifecycle: cancelling a pending dialog ignores a late script failure', () =>
  loggedIn(async ({ page, lifecycleWrites }) => {
    let release
    const gate = new Promise((resolve) => (release = resolve))
    await page.route('**/*.js', async (route) => {
      await gate
      await route.abort()
    })
    const opening = page.getByRole('button', { name: '新建会话', exact: true })
    const loading = page.getByRole('dialog', { name: '正在加载会话操作' })
    const failure = page.waitForEvent('requestfailed', (request) => request.resourceType() === 'script')
    try {
      await opening.click()
      await loading.getByRole('button', { name: '取消' }).click()
      await loading.waitFor({ state: 'detached' })
    } finally {
      release()
    }
    await failure
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    assert.equal(await page.getByText('会话操作加载失败，请刷新页面后重试。').count(), 0)
    assert.ok(await opening.evaluate((el) => document.activeElement === el))
    assert.deepEqual(lifecycleWrites, [])
  }))

test('lifecycle: unknown reference counts, inconsistent or oversized scopes and placeholders never authorize deletion', async () => {
  await loggedIn(async ({ page, sessionRow, created, row, versions, publish, lifecycleWrites }) => {
    const threadId = 'delete-blocked',
      title = '合成待核对范围'
    created.push({ target: 'west', thread: row(threadId, title) })
    versions.west.revision++
    publish()
    const base = {
      targetId: 'west',
      threadId,
      epoch: versions.west.epoch,
      reason: null,
      activeReferenceCount: 0,
      truncated: false,
      items: [],
    }
    const side = {
      threadId: 'side',
      title: null,
      relation: 'attached',
      status: 'notLoaded',
      persistent: true,
      canInclude: true,
    }
    const cases = [
      { activeReferenceCount: null },
      { activeReferenceCount: undefined },
      { activeReferenceCount: '0' },
      { activeReferenceCount: -1 },
      { truncated: true },
      { reason: 'unverifiable', activeReferenceCount: null },
      { items: [{ ...side, status: 'active', canInclude: false }] },
      { reason: 'attached_dependency', items: [side, side] },
      { reason: 'attached_dependency', items: [{ ...side, threadId }] },
      { reason: 'attached_dependency', items: [{ ...side, threadId: '   ' }] },
      {
        reason: 'attached_dependency',
        items: Array.from({ length: 21 }, (_, i) => ({ ...side, threadId: 'side-' + i })),
      },
      { reason: 'attached_dependency', items: [side], stub: true },
    ]
    let reads = 0
    const writes = []
    await page.route('**/west/threads/delete-blocked/delete-diagnostics?*', (route) => {
      const { stub, ...fields } = cases[reads++] ?? {}
      return route.fulfill({ headers: stub ? { 'X-RC-Stub': 'true' } : {}, json: { ...base, ...fields } })
    })
    await page.route('**/west/threads/delete-blocked', (route) => {
      if (route.request().method() !== 'DELETE') return route.fallback()
      const body = route.request().postDataJSON()
      writes.push(body)
      return route.fulfill({
        json: {
          targetId: 'west',
          threadId,
          action: 'delete',
          operationId: body.operationId,
          reviewed: false,
          state: 'rejected',
          deleteBlock: { reason: 'active_references', activeReferenceCount: 2 },
        },
      })
    })
    const entry = sessionRow(title)
    await entry.locator('.row-more').click()
    await entry.locator('.quick-delete').click()
    const dialog = page.getByRole('dialog', { name: '永久删除会话' })
    const button = (name) => dialog.getByRole('button', { name, exact: true })
    await button('取消').waitFor()
    assert.ok(await button('取消').evaluate((el) => document.activeElement === el))
    assert.equal(reads, 0)
    for (let i = 0; i <= cases.length; i++) {
      await Promise.all([
        page.waitForResponse('**/west/threads/delete-blocked/delete-diagnostics?*'),
        button(i === 0 ? '检查占用' : '复查占用').click(),
      ])
      await dialog.locator('.delete-check header button:enabled').waitFor()
      assert.equal(reads, i + 1)
      assert.equal(writes.length, 0)
      assert.equal(await dialog.getByRole('checkbox').count(), 0, 'scope ' + i)
      if (i < cases.length) {
        assert.equal(await button('确认删除').count(), 0, 'scope ' + i)
        assert.equal(await button('核对删除范围').count(), 0)
        if (cases[i].stub) await dialog.getByText(/检查失败/).waitFor()
      }
    }
    await dialog.getByText(/未发现占用/).waitFor()
    await button('确认删除').click()
    await dialog.getByText(/已核验活跃引用：2/).waitFor()
    assert.equal(await button('确认删除').count(), 0)
    assert.equal(writes.length, 1)
    assert.equal(writes[0].confirmId, threadId)
    assert.equal(writes[0].archived, false)
    assert.ok(!Object.hasOwn(writes[0], 'savedSideChatIds'))
    assert.equal(lifecycleWrites.length, 0)
    assert.ok(await entry.isVisible())
  })
})
