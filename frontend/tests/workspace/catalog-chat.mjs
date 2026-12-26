import { assertHistoryActivity } from './history-activity.mjs'
import assert from 'node:assert/strict'
import { assertLiveTranscript } from '../live-transcript.mjs'
import { resolve } from 'node:path'
import { assertStatusTextAlignment } from '../status-geometry.mjs'
import { assertStableLongDraft } from '../composer-geometry.mjs'

async function assertMultilineArrows(composer, text) {
  const caret = () => composer.evaluate((el) => el.selectionStart)
  await composer.fill(text)
  await composer.evaluate((el) => el.setSelectionRange(0, 0))
  await composer.press('ArrowUp')
  assert.equal(await composer.inputValue(), text, 'Up on the first line must leave the draft intact')
  await composer.press('ArrowDown')
  const secondLine = await caret()
  assert.ok(secondLine > 0 && secondLine < text.length, 'Down must move to the next visual line')
  await composer.press('ArrowUp')
  assert.equal(await composer.inputValue(), text)
  assert.ok((await caret()) < secondLine, 'Up must move back within the draft')
  await composer.evaluate((el) => el.setSelectionRange(el.value.length, el.value.length))
  await composer.press('ArrowDown')
  assert.equal(await composer.inputValue(), text, 'Down on the last line must leave the draft intact')
}

export async function runCatalogChat(context) {
  await assertHistoryActivity()
  const {
    page,
    scanWrites,
    api,
    b,
    deviceFilter,
    statusFilter,
    assertPresence,
    listViews,
    directoryFilter,
    sessionRow,
    lifecycleWrites,
    showSessionList,
    versions,
    preferences,
    initialBanner,
    accountMenu,
    openAccountMenu,
    mobileRail,
    profile,
    reads,
    writes,
    promptLibraries,
    controls,
  } = context
  await page.getByRole('button', { name: '扫描会话', exact: true }).click()
  await page.locator('.list-heading').getByText('扫描完成', { exact: true }).waitFor()
  assert.deepEqual(scanWrites.sort(), [api + '/targets/east/scan', api + '/targets/west/scan'])
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
  await page.getByRole('heading', { name: '项目 A', exact: true }).waitFor()
  await page.evaluate(
    (link) => navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: link })),
    {
      type: 'open-thread',
      threadId: b.id,
      targetId: 'west',
    },
  )
  assert.equal(await page.getByRole('heading', { name: '项目 A', exact: true }).isVisible(), true)
  await deviceFilter.selectOption('west')
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).click()
  await page.getByRole('heading', { name: '项目 B', exact: true }).waitFor()
  await deviceFilter.selectOption('')
  assert.equal(await page.locator('.thread-row').first().locator('.session-title-text').innerText(), '项目 B')
  await statusFilter.selectOption('attention')
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor({ state: 'detached' })
  await statusFilter.selectOption('all')
  await page.getByRole('button', { name: '目录列表', exact: true }).click()
  await page.locator('.folder-header').first().waitFor()
  assert.equal(await page.locator('.folder-header').count(), 2)
  await page.locator('.folder-header button').first().click()
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor({ state: 'detached' })
  await page.locator('.folder-header button').first().click()
  await page.getByRole('button', { name: '折叠全部目录', exact: true }).click()
  await page.locator('.thread-entry .thread-row').first().waitFor({ state: 'detached' })
  await page.getByRole('button', { name: '展开全部目录', exact: true }).click()
  await page.getByRole('button', { name: '全部会话', exact: true }).click()
  await page.getByRole('button', { name: /加载更多会话/ }).click()
  await page.locator('.thread-row').filter({ hasText: '历史项目' }).waitFor()
  await assertPresence('历史项目', 'cold', 'rgb(145, 160, 170)', 'rgb(124, 135, 147)')
  await listViews.getByRole('button', { name: '活跃会话', exact: true }).click()
  await page.locator('.thread-row').filter({ hasText: '历史项目' }).waitFor({ state: 'detached' })
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).first().waitFor()
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor()
  await listViews.getByRole('button', { name: '全部会话', exact: true }).click()
  await page.locator('.thread-row').filter({ hasText: '历史项目' }).waitFor()
  await directoryFilter.selectOption('/fixture/archive')
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor({ state: 'detached' })
  const scan = page.getByRole('button', { name: '扫描会话', exact: true })
  const unavailable = page.getByRole('alert').filter({ hasText: 'west · 历史目录暂不可用' })
  controls.westUnavailable = true
  try {
    await scan.click()
    await unavailable.waitFor()
    assert.equal(await directoryFilter.inputValue(), '/fixture/archive')
    assert.ok(await sessionRow('历史项目').isVisible())
  } finally {
    controls.westUnavailable = false
  }
  await scan.click()
  await unavailable.waitFor({ state: 'detached' })
  assert.equal(await directoryFilter.inputValue(), '/fixture/archive')
  assert.ok(await sessionRow('历史项目').isVisible())
  await directoryFilter.selectOption('')
  await statusFilter.selectOption('unloaded')
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor({ state: 'detached' })
  await page.locator('.thread-row').filter({ hasText: '历史项目' }).waitFor()
  await statusFilter.selectOption('all')
  await sessionRow('历史项目').locator('.thread-row').click()
  await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
  await page.reload()
  await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
  await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
  assert.equal(await sessionRow('历史项目').count(), 0)
  assert.equal(lifecycleWrites.length, 0)
  await page.setViewportSize({ width: 390, height: 800 })
  await showSessionList()
  const bHeading = page.getByRole('heading', { name: '项目 B', exact: true })
  const bMessage = page.getByText('项目 B 最近消息', { exact: true })
  await sessionRow('项目 B').locator('.thread-row').click()
  await bMessage.waitFor()
  await page.reload()
  await page.locator('.workspace.mobile-chat').waitFor()
  await bHeading.waitFor()
  await bMessage.waitFor()
  await showSessionList()
  await page.reload()
  await sessionRow('项目 A').waitFor()
  assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
  await sessionRow('项目 B').locator('.thread-row').click()
  await bMessage.waitFor()
  assert.equal(await page.locator('.account-trigger').count(), 0)
  assert.ok(await page.locator('.chat-header').evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
  await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
  assert.ok(
    await page
      .locator('.chat-sub')
      .evaluate(
        (el) =>
          el.getBoundingClientRect().top - el.previousElementSibling.getBoundingClientRect().bottom <= 2,
      ),
  )
  versions.west.epoch = 'west-upgrade'
  await page.reload()
  await bMessage.waitFor()
  await page.waitForFunction(() => history.state?.codexRcOpenSession?.epoch === 'west-upgrade')
  assert.equal(lifecycleWrites.length, 0)
  preferences.west.scope = 'c'.repeat(64)
  versions.west.epoch = 'west-replaced-epoch'
  await page.reload()
  await sessionRow('项目 B').waitFor()
  await page.waitForFunction(() => !history.state?.codexRcOpenSession)
  assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
  await initialBanner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
  await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
  await initialBanner.waitFor({ state: 'detached' })
  await openAccountMenu()
  const mobileAccount = page.getByRole('menu', { name: '用户账户菜单', exact: true })
  assert.ok(
    await mobileAccount.evaluate((el) => {
      const rect = el.getBoundingClientRect()
      return rect.left >= 0 && rect.right <= innerWidth && rect.top >= 0 && rect.bottom <= innerHeight
    }),
  )
  await mobileAccount.getByRole('menuitem', { name: '用户资料', exact: true }).click()
  await mobileRail.waitFor({ state: 'hidden' })
  await profile.getByRole('button', { name: '关闭用户资料', exact: true }).click()
  assert.equal(await accountMenu.evaluate((el) => el === document.activeElement), true)
  await page.getByRole('button', { name: '目录列表', exact: true }).click()
  await page.locator('.folder-header').first().waitFor()
  await page.getByRole('button', { name: '全部会话', exact: true }).click()
  await page.setViewportSize({ width: 1280, height: 800 })
  const aLimitPath = api + '/targets/east/limits'
  const priorLimitReads = reads.filter((path) => path === aLimitPath).length
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  assert.equal(await page.locator('.chat-header .account-trigger').count(), 0)
  assert.equal(await page.locator('.list-header .account-trigger').count(), 0)
  assert.equal(await page.locator('.rail-account-footer .account-trigger').count(), 1)
  await assertLiveTranscript(page, controls, reads)
  controls.finishedTiming = true
  async function jumpLatest() {
    const pane = page.locator('.transcript')
    await pane.evaluate(async (el) => {
      await document.fonts.ready
      for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame)
      el.scrollTop = el.scrollHeight - el.clientHeight - 140
    })
    await page.getByRole('button', { name: '跳到最新消息' }).click({ timeout: 5000 })
  }
  await jumpLatest()
  const worked = page.locator('.turn-completion').filter({ hasText: 'Worked for 5m 30s' })
  await worked.waitFor()
  assert.match(await worked.innerText(), /^Worked for 5m 30s\s*•\s*(?:[01]\d|2[0-3]):[0-5]\d$/)
  assert.equal(await worked.count(), 1)
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: resolve(process.env.CODEX_RC_SCREENSHOT_DIR, 'workspace-desktop.png') })
  const status = page.getByRole('group', { name: '会话状态栏', exact: true })
  await status.getByText('fixture-model', { exact: false }).waitFor()
  await status.getByRole('button', { name: /额度 75% · 60%/ }).waitFor()
  const reset = status.locator('.quota-reset-control')
  await reset.filter({ hasText: /重置 5h .* · 7d / }).waitFor({ state: 'attached' })
  await assertStatusTextAlignment(status)
  const eastReset = await reset.getAttribute('title')
  assert.match(eastReset, /5h \d{4}\/\d{2}\/\d{2} \(周[日一二三四五六]\) \d{2}:\d{2} · 7d /)
  await status.getByRole('button', { name: /额度 75% · 60%/ }).click()
  const quotaDetails = page.getByRole('dialog', { name: '账户额度', exact: true })
  await quotaDetails.getByText('合成额度', { exact: true }).waitFor()
  await quotaDetails.getByRole('button', { name: '关闭额度详情', exact: true }).click()
  const initialLimitCount = reads.filter((path) => path === aLimitPath).length
  assert.equal(initialLimitCount - priorLimitReads, 1)
  assert.equal(await page.getByText('历史消息 A 0', { exact: true }).count(), 0)
  const execution = page.getByRole('switch', { name: '实时执行记录', exact: true })
  // The retained next turn has no activity. Its live panel must not reuse the previous turn's output.
  await execution.click()
  const emptyActivity = page.getByText('本轮暂无可用执行记录。', { exact: true })
  await emptyActivity.waitFor()
  assert.equal(await page.getByText('完整合成输出', { exact: true }).count(), 0)
  await execution.click()
  await emptyActivity.waitFor({ state: 'detached' })
  await page.locator('.transcript').evaluate((element) => {
    element.scrollTop = element.scrollHeight
  })
  const latest = page.locator('.transcript .bubble').filter({ hasText: '项目 A 最近消息' })
  const anchorBefore = (await latest.boundingBox()).y
  await page.getByRole('button', { name: '加载更早消息', exact: true }).evaluate((element) => element.click())
  await page.getByText('历史消息 A 0', { exact: true }).waitFor()
  await page.waitForFunction(
    (y) =>
      Math.abs(
        [...document.querySelectorAll('.transcript .bubble')]
          .find((node) => node.textContent.trim() === '项目 A 最近消息')
          ?.getBoundingClientRect().y - y,
      ) < 8,
    anchorBefore,
  )
  assert.equal(await latest.count(), 1)
  const composer = page.getByLabel('会话消息输入')
  const multiline = '第一行草稿\n第二行草稿\n第三行草稿'
  await assertMultilineArrows(composer, multiline)
  await assertMultilineArrows(composer, '自动折行的长消息'.repeat(48))
  await composer.fill('测试草稿 A')
  await composer.press('Home')
  await composer.press('ArrowUp')
  assert.equal(await composer.inputValue(), '历史输入 A')
  await composer.press('ArrowDown')
  assert.equal(await composer.inputValue(), '测试草稿 A')
  await jumpLatest()
  await page.setViewportSize({ width: 390, height: 800 })
  await page.waitForFunction(() => {
    const pane = document.querySelector('.transcript')
    return pane && pane.scrollHeight - pane.clientHeight - pane.scrollTop < 40
  })
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: resolve(process.env.CODEX_RC_SCREENSHOT_DIR, 'workspace-mobile.png') })
  for (const text of [multiline, '测试草稿 A']) {
    await composer.fill(text)
    await page.getByRole('button', { name: '上一条历史输入', exact: true }).click()
    assert.equal(await composer.inputValue(), '历史输入 A')
    await page.getByRole('button', { name: '下一条历史输入', exact: true }).click()
    assert.equal(await composer.inputValue(), text)
  }
  await page.setViewportSize({ width: 320, height: 460 })
  await page.waitForFunction(() => Math.abs(document.querySelector('.unified-reader').clientHeight - 460) < 2)
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: resolve(process.env.CODEX_RC_SCREENSHOT_DIR, 'workspace-320.png') })
  const editorBounds = await composer.boundingBox()
  assert.ok(
    editorBounds &&
      editorBounds.x >= 0 &&
      editorBounds.x + editorBounds.width <= 320 &&
      editorBounds.y + editorBounds.height <= 460,
  )
  await assertStableLongDraft(page, '.transcript')
  assert.equal(await composer.inputValue(), '测试草稿 A')
  const unfoldStatus = status.getByRole('button', { name: '展开会话状态', exact: true })
  await unfoldStatus.click()
  await reset.waitFor()
  await assertStatusTextAlignment(status)
  assert.ok(
    await reset.evaluate((cell) => {
      const r = cell.getBoundingClientRect()
      return r.left >= 0 && r.right <= innerWidth && cell.scrollWidth <= cell.clientWidth + 1
    }),
  )
  await status.getByRole('button', { name: '收起会话状态', exact: true }).click()
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).click()
  await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
  assert.equal(await composer.inputValue(), '')
  await status.getByRole('button', { name: /额度 30% · 60%/ }).waitFor()
  assert.notEqual(await reset.getAttribute('title'), eastReset)
  await composer.fill('测试草稿 B')
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await worked.waitFor()
  assert.equal(await worked.count(), 1)
  assert.equal(await composer.inputValue(), '测试草稿 A')
  await status.getByRole('button', { name: /额度 75% · 60%/ }).waitFor()
  assert.equal(await reset.getAttribute('title'), eastReset)
  assert.equal(reads.filter((path) => path === aLimitPath).length, initialLimitCount)
  controls.denyTranscript = true
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).click()
  await page.getByText('你的远程工作台', { exact: true }).waitFor()
  await page.getByRole('button', { name: /用户账户菜单$/ }).waitFor()
  assert.equal(await page.getByRole('heading', { name: '登录工作台' }).count(), 0)
  controls.denyTranscript = false
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
  // Denial for B must not drop the authorized earlier page or draft for A.
  await page.getByText('历史消息 A 0', { exact: true }).waitFor()
  assert.equal(await composer.inputValue(), '测试草稿 A')
  assert.equal(await page.getByText('历史消息 A 0', { exact: true }).count(), 1)
  assert.equal(await page.getByText('项目 B 最近消息', { exact: true }).count(), 0)
  await page.getByRole('button', { name: '搜索会话', exact: true }).click()
  await page.getByRole('textbox', { name: '搜索会话', exact: true }).fill('项目 A')
  await page.getByRole('textbox', { name: '搜索会话', exact: true }).press('Enter')
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor({ state: 'detached' })
  await page
    .getByRole('region', { name: '待处理交互列表' })
    .getByText(/项目 B/)
    .waitFor()
  assert.deepEqual(writes, [
    api + '/auth/login',
    api + '/auth/password',
    api + '/appearance',
    api + '/appearance',
  ])
  {
    assert.ok(reads.includes('/api/v2/targets/east/threads/shared/transcript'))
    assert.ok(reads.includes('/api/v2/targets/west/threads/shared/transcript'))
    assert.ok(reads.includes('/api/v2/targets/west/pending'))
    controls.omitWestPage = true
    await page.getByRole('textbox', { name: '搜索会话', exact: true }).fill('')
    const reloaded = page.waitForResponse((response) => {
      const url = new URL(response.url())
      return url.pathname.endsWith('/targets/west/threads') && url.searchParams.get('search') === ''
    })
    await page.getByRole('textbox', { name: '搜索会话', exact: true }).press('Enter')
    await reloaded
    await page
      .getByRole('region', { name: '待处理交互列表' })
      .getByText(/项目 B/)
      .waitFor()
    await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor({ state: 'detached' })
  }
  await page.getByRole('textbox', { name: '搜索会话', exact: true }).fill('')
  await page.getByRole('textbox', { name: '搜索会话', exact: true }).press('Enter')
  await page.getByRole('button', { name: '常用提示词', exact: true }).click()
  const promptDialog = page.getByRole('dialog', { name: '常用提示词', exact: true })
  await promptDialog.getByRole('button', { name: '账号收藏', exact: true }).waitFor()
  await promptDialog.getByRole('button', { name: /添加常用提示词/ }).click()
  await promptDialog.getByLabel('新的常用提示词').fill('新账号收藏')
  await promptDialog.getByRole('button', { name: '添加', exact: true }).click()
  await promptDialog.getByRole('button', { name: '新账号收藏', exact: true }).waitFor()
  assert.ok(promptLibraries[0].items.includes('新账号收藏'))
  await promptDialog.getByRole('button', { name: '关闭常用提示词' }).click()
  Object.assign(context, { status, promptDialog })
}
