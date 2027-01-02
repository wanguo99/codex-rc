import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { engine } from '../fixture-browser.mjs'
import { openSessionActions } from '../session-inspection.mjs'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const button = (scope, name) => scope.getByRole('button', { name, exact: true })

async function capture(page, name) {
  const dir = process.env.CODEX_RC_SCREENSHOT_DIR
  if (!dir) return
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: resolve(dir, name + '.png'), animations: 'disabled', caret: 'hide' })
}

async function keyboardChoices(ctx, key = 'Enter') {
  const { page, controls, windowWrites } = ctx
  const options = Array.from({ length: 12 }, (_, index) => ({
    label: '选项 ' + index,
    description: '长说明需要折行，以便检查键盘导航和滚动位置。'.repeat(8),
  }))
  controls.windowFixtures = {
    east: [],
    west: [
      {
        key: 'same-request',
        method: 'item/tool/requestUserInput',
        title: '选择方案',
        submitted: false,
        reason: '',
        options: [],
        questions: [{ id: 'choice', header: '选择', question: '请选择方案', isOther: false, options }],
      },
    ],
  }
  await loginWorkspace(ctx)
  await button(page.locator('.interaction-window-stack'), '查看').click()
  const choices = page.locator('.question-choice-group .option')
  await choices.first().focus()
  async function visible(index) {
    await page.waitForFunction((i) => {
      const item = document.querySelectorAll('.question-choice-group .option')[i]
      if (!item || item !== document.activeElement || item.getAttribute('aria-pressed') !== 'true')
        return false
      const rect = item.getBoundingClientRect()
      const body = item.closest('.dialog-body').getBoundingClientRect()
      const { offsetTop, height } = window.visualViewport
      return (
        rect.top >= Math.max(body.top, offsetTop) - 1 &&
        rect.bottom <= Math.min(body.bottom, offsetTop + height) + 1
      )
    }, index)
  }
  const scroll = () => page.evaluate(() => [scrollY, document.querySelector('.thread-list').scrollTop])
  const initial = await scroll()
  for (let i = 1; i < options.length; i++) {
    await page.keyboard.press('ArrowDown')
    await visible(i)
  }
  await page.keyboard.press('ArrowDown')
  await visible(0)
  await page.keyboard.press('ArrowUp')
  await visible(11)
  if (key === 'Enter') await capture(page, 'keys')
  if (engine === 'chromium') {
    const viewport = await page.context().newCDPSession(page)
    await viewport.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1.25 })
    await page.waitForFunction(() => window.visualViewport.scale > 1.2)
    await visible(11)
    await viewport.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
    await viewport.detach()
  }
  assert.deepEqual(await scroll(), initial)
  const last = choices.last()
  await last.dispatchEvent('keydown', { key: 'ArrowUp', isComposing: true })
  const confirm = key === 'Space' ? ' ' : key
  await last.dispatchEvent('keydown', { key: confirm, isComposing: true })
  await last.dispatchEvent('keydown', { key: confirm, repeat: true })
  await visible(11)
  await last.evaluate((el) => (el.closest('.dialog-body').scrollTop = 0))
  await page.keyboard.press(key)
  await visible(11)
  assert.equal(windowWrites.length, 0)
  await Promise.all([
    page.waitForResponse('**/interactions/same-request/responses'),
    page.keyboard.press(key),
  ])
  assert.equal(windowWrites.length, 1)
  assert.deepEqual(windowWrites[0].body.answers, { choice: ['选项 11'] })
}

async function spaceChoices(ctx) {
  await keyboardChoices(ctx, 'Space')
}

async function panelApprovalFocus(ctx) {
  const { page, sessionRow, interactionWrites, commandWrites } = ctx
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  const draft = page.locator('.chat .composer textarea')
  await draft.fill('保留草稿')
  const region = page.getByRole('region', { name: '待处理交互', exact: true })
  const accept = button(region, '同意本次')
  await accept.waitFor()
  await button(page, '固定侧栏').press('Enter')
  const rail = page.locator('.tool-rail')
  for (const [title, closeLabel] of [
    ['连接管理', '关闭管理面板'],
    ['系统设置', '关闭设置'],
    ['使用教程', '关闭使用教程'],
  ]) {
    const trigger = button(rail, title)
    await trigger.press('Enter')
    const close = button(page, closeLabel)
    await close.press('Shift+Tab')
    // The last control before the panel used to be a covered approval button.
    assert.ok(await rail.evaluate((el) => el.contains(document.activeElement)), title)
    assert.ok(await accept.evaluate((el) => !!el.closest('[inert]')), title)
    await close.press('Enter')
    await close.waitFor({ state: 'detached' })
    await accept.waitFor()
    assert.ok(await trigger.evaluate((el) => el === document.activeElement), title)
    assert.equal(await draft.inputValue(), '保留草稿')
    await sessionRow('项目 B').locator('.red-dot').waitFor()
  }
  await button(page, '快捷处理 项目 B').press('Enter')
  const expand = region.getByRole('button', { name: /展开待处理交互/ })
  // W18-565 now focuses the enabled approval. Keyboard users must still
  // be able to reach the summary without activating an approval.
  await page.waitForFunction(() => document.activeElement?.matches('.interaction-banner-buttons .primary'))
  assert.ok(await accept.evaluate((el) => el === document.activeElement && !el.disabled))
  assert.equal(await expand.getAttribute('aria-expanded'), 'false')
  const actions = await region.locator('button:visible:enabled').count()
  for (let i = 0; i < actions; i++) {
    await page.keyboard.press('Shift+Tab')
    assert.ok(await region.evaluate((el) => el.contains(document.activeElement)))
    if (await expand.evaluate((el) => el === document.activeElement)) break
  }
  await page.waitForFunction(() => document.activeElement?.matches('.interaction-banner-main'))
  await expand.press('Enter')
  await button(page, '收起交互面板').waitFor()
  assert.equal(await draft.inputValue(), '保留草稿')
  assert.equal(interactionWrites.length, 0)
  assert.equal(commandWrites.length, 0)
}

async function panelSummaryFocus(ctx) {
  const { page, updateAttention, interactionWrites, commandWrites, windowWrites } = ctx
  updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const held = Promise.withResolvers()
  const path = '**/targets/west/threads/shared/interactions'
  await page.route(path, async (route) => {
    await held.promise
    await route.fallback()
  })
  const loading = page.waitForRequest(path)
  try {
    updateAttention(true, 'keyboard')
    await loading
    await button(page, '快捷处理 项目 B').press('Enter')
    await page.waitForFunction(() => document.activeElement?.matches('.interaction-banner-main'))
    assert.match(await page.locator('.interaction-dock').innerText(), /正在核对请求/)
  } finally {
    held.resolve()
  }
  const accept = button(page.locator('.interaction-dock'), '同意本次')
  await page.waitForFunction(() => document.activeElement?.matches('.interaction-banner-buttons .primary'))
  assert.ok(await accept.evaluate((el) => el === document.activeElement && !el.disabled))
  assert.deepEqual([interactionWrites.length, commandWrites.length, windowWrites.length], [0, 0, 0])
}

async function terminalAndStatus(ctx) {
  const { page, a2, b, sessionRow } = ctx
  ctx.updateAttention(false, undefined, false)
  a2.model = ''
  a2.reasoningEffort = 'high'
  delete b.model
  b.reasoningEffort = null
  const frames = []
  await page.routeWebSocket('**/api/v2/terminal', (ws) => {
    ws.onMessage((raw) => {
      const type = typeof raw === 'string' ? JSON.parse(raw).type : 'input'
      if (type !== 'resize') frames.push(type)
      if (type === 'open') {
        ws.send(
          JSON.stringify({ type: 'ready', user: 'test', host: 'host.invalid', port: 22, cwd: '/fixture' }),
        )
        ws.send(Buffer.from('fixture-ready'))
      }
    })
    ws.onClose(() => frames.push('closed'))
  })
  await loginWorkspace(ctx)
  async function verifyStatus(title, model, effort) {
    await sessionRow(title).locator('.thread-row').click()
    const status = page.locator('.session-status-bar')
    const trigger = button(status, '模型与权限：' + model)
    assert.equal(await trigger.innerText(), model + ' ▾')
    assert.equal(await button(status, '推理强度：' + effort).innerText(), effort + ' ▾')
    return trigger
  }
  await verifyStatus('项目 B', '模型未知', '默认')
  await verifyStatus('辅助项目', '模型未知', 'high')
  const model = await verifyStatus('项目 A', 'fixture-model', '默认')
  await button(page, 'SSH 终端').click()
  const terminal = page.locator('.ssh-terminal')
  await terminal.getByText('fixture-ready', { exact: false }).first().waitFor()
  const box = await terminal.boundingBox()
  await model.click()
  const dialog = page.getByRole('dialog', { name: '模型与权限设置' })
  await dialog.locator('select option[value="fixture-next"]').waitFor({ state: 'attached' })
  assert.ok(await terminal.evaluate((node) => node.inert))
  const obscured = await dialog.locator('button,select').evaluateAll((nodes) =>
    nodes
      .filter((node) => {
        const { x, y, width, height } = node.getBoundingClientRect()
        return !node.contains(document.elementFromPoint(x + width / 2, y + height / 2))
      })
      .map((node) => node.outerHTML.slice(0, 100)),
  )
  assert.deepEqual(obscured, [])
  const divider = await dialog.getByRole('separator').boundingBox()
  assert.ok(divider.width >= (await dialog.locator('select').first().boundingBox()).width - 1)
  await capture(page, 'terminal')
  const close = button(dialog, '关闭模型与权限设置')
  await close.press('Shift+Tab')
  assert.ok(await button(dialog, '关闭').evaluate((el) => el === document.activeElement))
  await page.keyboard.press('Tab')
  assert.ok(await close.evaluate((el) => el === document.activeElement))
  await page.evaluate(() => {
    const clipboardData = new DataTransfer()
    clipboardData.setData('text/plain', 'synthetic paste')
    document.activeElement.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, clipboardData }))
  })
  await dialog.locator('select').first().selectOption('fixture-next')
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'detached' })
  assert.ok(await model.evaluate((el) => el === document.activeElement))
  assert.ok(await terminal.evaluate((node) => !node.inert))
  const quota = page.locator('.session-status-bar').getByRole('button', { name: /额度 75% · 60%/ })
  await quota.click()
  const details = page.getByRole('dialog', { name: '账户额度', exact: true })
  await details.getByText('合成额度', { exact: true }).waitFor()
  assert.ok(await terminal.evaluate((node) => node.inert), 'Quota dialog must block terminal input')
  assert.ok(await page.locator('main.chat').evaluate((node) => node.inert))
  const dismiss = button(details, '关闭额度详情')
  await dismiss.click({ trial: true })
  await capture(page, 'quota')
  await page.keyboard.press('Tab')
  assert.ok(await dismiss.evaluate((el) => el === document.activeElement))
  await page.keyboard.press('Escape')
  await details.waitFor({ state: 'detached' })
  assert.ok(await quota.evaluate((el) => el === document.activeElement))
  assert.ok(await terminal.evaluate((node) => !node.inert))
  assert.deepEqual(await terminal.boundingBox(), box)
  assert.deepEqual(frames, ['open'])
  assert.equal(ctx.settingsWrites.length, 0)
  assert.equal(ctx.commandWrites.length, 0)
}

async function historySearch(ctx) {
  const { page, sessionRow } = ctx
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const items = ['alpha', 'beta', 'gamma first', 'gamma last'].map((text, index) => ({
    id: String(index),
    type: 'agentMessage',
    text,
  }))
  const partial = { id: 'partial', type: 'agentMessage', text: '长回复开头', truncatedText: true }
  const full = { ...partial, text: partial.text + '，仅在原文中命中' }
  let previews = 0
  await page.route('**/targets/east/threads/shared/items/partial?*', (route) => {
    previews++
    return route.fulfill({ json: { text: full.text, nextOffset: null } })
  })
  await page.route('**/targets/east/threads/shared/transcript?*', (route) =>
    route.fulfill({
      json: {
        targetId: 'east',
        epoch: 'east-epoch',
        threadId: 'shared',
        turns: [{ id: 'turn', status: 'completed', items: [...items, partial] }],
        nextCursor: null,
      },
    }),
  )
  await page.route('**/targets/east/threads/shared/history-search', (route) => {
    const { query } = route.request().postDataJSON()
    const item = [...items, full].find((it) => it.text.includes(query))
    return route.fulfill({
      json: {
        matches: [{ turnId: 'turn', itemId: item.id, role: 'assistant', excerpt: item.text }],
        scanned: items.length + 1,
        partialCount: 0,
        nextCursor: null,
        limitReached: false,
      },
    })
  })
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByText('gamma last', { exact: true }).waitFor()
  await button(await openSessionActions(page), '查找消息').click()
  const query = page.getByLabel('查找已加载消息')
  const history = page.getByRole('dialog', { name: '搜索会话历史' })
  const position = page.locator('.message-search').getByRole('status')
  async function check(word, count, text) {
    await position.getByText(count, { exact: true }).waitFor()
    assert.equal(await query.inputValue(), word)
    await page.locator('.message-match').getByText(text, { exact: true }).waitFor()
  }
  await query.fill('alpha')
  await check('alpha', '1 / 1', 'alpha')
  await button(page, '搜索更早历史').click()
  await history.getByLabel('历史搜索词').fill('beta')
  await page.keyboard.press('Escape')
  await history.waitFor({ state: 'detached' })
  assert.ok(await button(page, '搜索更早历史').evaluate((el) => el === document.activeElement))
  await check('alpha', '1 / 1', 'alpha')
  for (const word of ['beta', 'gamma']) {
    await button(page, '搜索更早历史').click()
    await history.getByLabel('历史搜索词').fill(word)
    await button(history, '开始搜索').click()
    const locate = button(history, '定位已加载消息')
    await locate.waitFor()
    await history.getByLabel('历史搜索词').fill('not executed')
    await locate.click()
    await history.waitFor({ state: 'detached' })
    if (word === 'beta') {
      await check('beta', '1 / 1', 'beta')
      await capture(page, 'search')
    }
  }
  await check('gamma', '1 / 2', 'gamma first')
  await button(page, '下一个匹配').click()
  await check('gamma', '2 / 2', 'gamma last')
  await button(page, '上一个匹配').click()
  await check('gamma', '1 / 2', 'gamma first')
  // A loaded message ID alone does not mean the matched text is in the chat preview.
  await button(page, '搜索更早历史').click()
  await history.getByLabel('历史搜索词').fill('仅在原文')
  await button(history, '开始搜索').click()
  await history.getByText(full.text, { exact: true }).waitFor()
  assert.equal(await button(history, '定位已加载消息').count(), 0)
  assert.ok(await button(history, '当前聊天页无此匹配').isDisabled())
  await capture(page, 'search-preview')
  assert.equal(previews, 0)
  await button(history, '查看原消息').click()
  await history.locator('.history-search-preview').getByText(full.text, { exact: true }).waitFor()
  assert.equal(previews, 1)
  await page.keyboard.press('Escape')
  await history.waitFor({ state: 'detached' })
  await check('gamma', '1 / 2', 'gamma first')
  // The same truncated reply remains locatable when its visible prefix matches.
  await button(page, '搜索更早历史').click()
  await history.getByLabel('历史搜索词').fill(partial.text)
  await button(history, '开始搜索').click()
  await button(history, '定位已加载消息').click()
  await history.waitFor({ state: 'detached' })
  await check(partial.text, '1 / 1', partial.text)
  assert.equal(previews, 1)
  // Only an expansion in the chat itself changes the loaded search scope.
  await query.fill('仅在原文')
  await position.getByText('无匹配', { exact: true }).waitFor()
  await button(page, '加载完整文本').click()
  await page.locator('.transcript').getByText(full.text, { exact: true }).waitFor()
  await button(page, '下一个匹配').click()
  await check('仅在原文', '1 / 1', full.text)
  await query.fill('beta')
  await button(page, '搜索更早历史').click()
  await history.getByLabel('历史搜索词').fill('仅在原文')
  await button(history, '开始搜索').click()
  await button(history, '定位已加载消息').click()
  await history.waitFor({ state: 'detached' })
  await check('仅在原文', '1 / 1', full.text)
  assert.equal(previews, 2)
  await capture(page, 'search-expanded')
  // Even the same thread, turn and item IDs on another target must start with its own text.
  const other = { ...partial, text: '另一目标的开头' }
  await page.route('**/targets/west/threads/shared/transcript?*', (route) =>
    route.fulfill({
      json: {
        targetId: 'west',
        epoch: 'west-epoch',
        threadId: 'shared',
        turns: [{ id: 'turn', status: 'completed', items: [other] }],
        nextCursor: null,
      },
    }),
  )
  for (const [title, text] of [
    ['项目 B', other.text],
    ['项目 A', partial.text],
  ]) {
    await sessionRow(title).locator('.thread-row').click()
    await page.locator('.transcript').getByText(text, { exact: true }).waitFor()
    await button(await openSessionActions(page), '查找消息').click()
    await query.fill('仅在原文')
    await position.getByText('无匹配', { exact: true }).waitFor()
    assert.equal(await page.locator('.message-match').count(), 0)
    await query.fill(text)
    await check(text, '1 / 1', text)
  }
  assert.equal(previews, 2)
}

async function delayedSettings(ctx) {
  const { page, sessionRow, settingsWrites } = ctx
  ctx.updateAttention(false, undefined, false)
  const chunk = '**/assets/ModelPermissionsDialog-*.js'
  const blocked = Promise.withResolvers()
  await page.route(chunk, async (route) => {
    await blocked.promise
    await route.continue()
  })
  await loginWorkspace(ctx)
  await sessionRow('项目 A').click()
  const model = button(page, '模型与权限：fixture-model')
  const request = page.waitForRequest(chunk)
  await model.press('Enter')
  const pending = await request
  const more = button(page, '当前会话更多操作')
  await button(await openSessionActions(page), '会话详情').click()
  await button(page, '关闭会话详情').press('Escape')
  await page.getByRole('dialog', { name: '会话详情' }).waitFor({ state: 'detached' })
  assert.ok(await more.evaluate((el) => el === document.activeElement))
  blocked.resolve()
  await page.evaluate(async (url) => {
    await import(url)
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  }, pending.url())
  const dialog = page.getByRole('dialog', { name: '模型与权限设置' })
  assert.equal(await dialog.count(), 0)
  assert.ok(await more.evaluate((el) => el === document.activeElement))
  await model.press('Enter')
  await dialog.waitFor()
  await button(dialog, '关闭模型与权限设置').press('Escape')
  await dialog.waitFor({ state: 'detached' })
  assert.ok(await model.evaluate((el) => el === document.activeElement))
  assert.equal(settingsWrites.length, 0)
}

async function unavailableHistorySearch(ctx) {
  const { page, sessionRow } = ctx
  ctx.updateAttention(false, undefined, false)
  await page.route('**/assets/HistorySearchPanel-*.js', (route) => route.abort())
  await page.route('**/assets/ModelPermissionsDialog-*.js', (route) => route.abort())
  await page.route('**/assets/QuotaDetailsDialog-*.js', (route) => route.abort())
  await loginWorkspace(ctx)
  await sessionRow('项目 A').click()
  const model = button(page, '模型与权限：fixture-model')
  await model.press('Enter')
  await page.getByText('模型与权限设置加载失败，请刷新页面后重试。', { exact: true }).waitFor()
  assert.ok(await model.evaluate((node) => node === document.activeElement && !node.closest('[inert]')))
  const quota = page.getByRole('button', { name: /额度 75% · 60%/ })
  await quota.press('Enter')
  await page.getByText('账户额度加载失败，请刷新页面后重试。', { exact: true }).waitFor()
  assert.ok(await quota.evaluate((node) => node === document.activeElement && !node.closest('[inert]')))
  await button(await openSessionActions(page), '查找消息').click()
  const query = page.getByLabel('查找已加载消息')
  await query.fill('最近消息')
  const trigger = button(page, '搜索更早历史')
  await trigger.press('Enter')
  await page.getByText('历史搜索加载失败，请刷新页面后重试。', { exact: true }).waitFor()
  assert.equal(await query.inputValue(), '最近消息')
  assert.ok(await trigger.evaluate((node) => node === document.activeElement && !node.closest('[inert]')))
  await page.keyboard.press('Escape')
  await query.waitFor({ state: 'detached' })
}

async function narrowScan(ctx) {
  const { page, statusFilter, scanWrites, api } = ctx
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const scan = button(page, '扫描会话')
  await scan.waitFor()
  await page.setViewportSize({ width: 740, height: 900 })
  await page.locator('.workspace.mobile-layout').waitFor()
  await scan.waitFor()
  await capture(page, 'narrow')
  const gate = Promise.withResolvers()
  await page.route('**/targets/*/scan', async (route) => {
    await gate.promise
    await route.fallback()
  })
  try {
    await scan.press('Enter')
    const busy = button(page, '扫描中')
    await busy.waitFor()
    assert.ok(await busy.isDisabled())
    await busy.evaluate((node) => node.click())
  } finally {
    gate.resolve()
  }
  await page.locator('.list-heading').getByText('扫描完成', { exact: true }).waitFor()
  assert.deepEqual(scanWrites.sort(), [api + '/targets/east/scan', api + '/targets/west/scan'])
  await page.setViewportSize({ width: 690, height: 390 })
  await statusFilter.selectOption('archived')
  const refresh = page.getByRole('button', { name: '刷新历史', exact: true, disabled: false })
  await refresh.waitFor()
  await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).searchParams.get('archived') === 'true'),
    refresh.click(),
  ])
  assert.equal(scanWrites.length, 2)
}

export async function checkAccessibleControls() {
  for (const [run, options] of [
    [keyboardChoices, { viewport: { width: 844, height: 390 } }],
    [spaceChoices, { viewport: { width: 844, height: 390 } }],
    [panelApprovalFocus],
    [panelSummaryFocus],
    [terminalAndStatus, { terminal: true }],
    [historySearch],
    [delayedSettings],
    [unavailableHistorySearch],
    [narrowScan],
  ]) {
    await withWorkspaceFixture(async (ctx) => {
      ctx.page.setDefaultTimeout(8000)
      await run(ctx)
    }, options)
    console.log('Verified', run.name)
  }
}
