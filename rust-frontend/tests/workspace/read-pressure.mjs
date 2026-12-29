import assert from 'node:assert/strict'

const banner = (page) => page.getByRole('region', { name: '待处理交互', exact: true })
const agree = (page, disabled) =>
  banner(page).getByRole('button', { name: '同意本次', exact: true, disabled })
const warning = (page) =>
  page.getByRole('alert').filter({ hasText: /待处理列表未更新|部分待处理会话暂不可用/ })
const busy = (route, headers = { 'retry-after': '1' }) =>
  route.fulfill({ status: 429, headers, json: { code: 'HTTP_429', detail: '环境读取请求过多，请稍候。' } })
const changed = ({ versions, publish }) => {
  versions.west.revision++
  publish()
}

export async function assertTransientPressure(ctx) {
  const { page, sessionRow, interactionWrites } = ctx
  await agree(page, false).waitFor()
  const retry = Promise.withResolvers()
  const resume = Promise.withResolvers()
  const times = []
  await page.route('**/targets/west/pending', async (route) => {
    times.push(Date.now())
    if (times.length === 1) return busy(route, { 'retry-after': '1' })
    retry.resolve()
    await resume.promise
    await route.fallback()
  })
  try {
    changed(ctx)
    await agree(page, true).waitFor({ timeout: 3500 })
    await sessionRow('项目 B').locator('.red-dot').waitFor()
    // A full catalog refresh in the same revision must join this wait.
    await page.getByRole('button', { name: '扫描会话', exact: true }).click()
    await Promise.race([retry.promise, page.waitForTimeout(3000)])
    assert.equal(times.length, 2)
    assert.ok(times[1] - times[0] >= 950)
    assert.equal(await warning(page).count(), 0)
    assert.equal(interactionWrites.length, 0)
  } finally {
    resume.resolve()
  }
  await agree(page, false).waitFor()
  assert.equal(await warning(page).count(), 0)
  assert.equal(interactionWrites.length, 0)
}

export async function assertPersistentPressure(ctx) {
  const { page, sessionRow, interactionWrites } = ctx
  await agree(page, false).waitFor()
  let failures = 0
  let recovered = false
  await page.route('**/targets/west/pending', async (route) => {
    if (recovered) return route.fallback()
    failures++
    await busy(route)
  })
  changed(ctx)
  await warning(page).waitFor({ timeout: 6000 })
  assert.equal(failures, 3)
  assert.match(await warning(page).innerText(), /^west · 待处理列表未更新（设备读取繁忙/)
  await agree(page, true).waitFor()
  await sessionRow('项目 A').waitFor()
  await sessionRow('项目 B').locator('.red-dot').waitFor()
  recovered = true
  changed(ctx)
  await warning(page).waitFor({ state: 'detached' })
  await agree(page, false).waitFor()
  assert.equal(interactionWrites.length, 0)
}

export async function assertLateIndexFailure(ctx) {
  const { page, interactionWrites } = ctx
  await agree(page, false).waitFor()
  const blocked = Promise.withResolvers()
  const release = Promise.withResolvers()
  const verified = Promise.withResolvers()
  let reads = 0
  await page.route('**/targets/west/pending', async (route) => {
    if (++reads === 1) {
      blocked.resolve()
      await release.promise
      return route.fulfill({ status: 409, json: { code: 'HTTP_409', detail: '连接已变化' } })
    }
    await route.fallback()
    verified.resolve()
  })
  try {
    await page.getByRole('button', { name: '扫描会话', exact: true }).click()
    await Promise.race([blocked.promise, page.waitForTimeout(2000)])
    assert.equal(reads, 1)
    changed(ctx)
    await Promise.race([verified.promise, page.waitForTimeout(2500)])
    assert.ok(reads >= 2)
    await agree(page, false).waitFor()
  } finally {
    release.resolve()
  }
  await page.getByRole('button', { name: '扫描会话', exact: true }).waitFor()
  await agree(page, false).waitFor({ timeout: 1500 })
  assert.equal(await warning(page).count(), 0)
  assert.equal(interactionWrites.length, 0)
}

export async function assertHistoryPressure(ctx) {
  const { page, sessionRow, interactionWrites } = ctx
  const older = sessionRow('历史项目')
  await page.getByRole('button', { name: /加载更多会话/ }).click()
  await older.waitFor()
  const scan = page.getByRole('button', { name: '扫描会话', exact: true })
  const alert = page.getByRole('alert').filter({ hasText: 'west · 历史目录暂不可用' })
  // The current, authorized snapshot still covers the loaded sessions.
  // A full rate window has no Retry-After and must not start a retry loop.
  let held = ''
  await page.route('**/targets/west/threads?*', (route) =>
    held !== null && route.request().url().includes(held) ? busy(route, {}) : route.fallback(),
  )
  for (const match of ['', 'cursor=older']) {
    held = match
    await scan.click()
    await alert.waitFor()
    assert.match(await alert.innerText(), /请求频率过高/)
    await agree(page, false).waitFor()
    assert.ok(await older.isVisible())
    held = null
    await scan.click()
    await alert.waitFor({ state: 'detached' })
    assert.ok(await older.isVisible(), 'a successful refresh should restore the requested history depth')
  }
  assert.equal(interactionWrites.length, 0)
}

export async function assertAnswerDraft(ctx) {
  const { page, controls, updateAttention, windowWrites, sessionRow } = ctx
  await agree(page, false).waitFor()
  updateAttention(false)
  await banner(page).waitFor({ state: 'detached' })
  const details = []
  await page.route('**/targets/west/threads/shared/interactions', (route) => {
    details.push(Date.now())
    return details.length === 1 ? busy(route) : route.fallback()
  })
  const question = {
    key: 'fixture-draft',
    method: 'agentMessage/asyncQuestion',
    title: 'Codex 提问',
    options: [],
    submitted: false,
    blocking: false,
    questions: [{ id: 'q', question: '请输入说明', header: '说明', isOther: true, options: [] }],
  }
  controls.windowFixtures = { east: [], west: [question] }
  updateAttention(true, question.key)
  const input = banner(page).getByRole('button', { name: '输入', exact: true })
  await input.waitFor({ timeout: 3500 })
  assert.ok(details[1] - details[0] >= 950)
  await input.click()
  const field = banner(page).getByLabel('说明：其他操作或答案')
  const answer = '未发送的说明'
  await field.fill(answer)
  const submit = (disabled) => banner(page).getByRole('button', { name: '提交答案', exact: true, disabled })
  await submit(false).waitFor()
  let held = true
  await page.route('**/targets/west/pending', (route) =>
    held
      ? route.fulfill({ status: 503, json: { code: 'TARGET_READ_UNAVAILABLE', detail: 'fixture' } })
      : route.fallback(),
  )
  changed(ctx)
  await submit(true).waitFor()
  await sessionRow('项目 B').locator('.red-dot').waitFor()
  changed(ctx)
  await warning(page).filter({ hasText: '设备暂时无响应' }).waitFor()
  assert.equal(await field.inputValue(), answer)
  held = false
  changed(ctx)
  await submit(false).waitFor()
  assert.equal(await field.inputValue(), answer)
  assert.equal(await warning(page).count(), 0)
  assert.equal(windowWrites.length, 0)
}

export async function assertAccessLost(ctx) {
  const { page, sessionRow, interactionWrites } = ctx
  await agree(page, false).waitFor()
  await page.route('**/targets/west/pending', (route) =>
    route.fulfill({ status: 403, json: { code: 'HTTP_403', detail: 'fixture' } }),
  )
  await page.getByRole('button', { name: '扫描会话', exact: true }).click()
  await banner(page).waitFor({ state: 'detached' })
  await sessionRow('项目 B').waitFor({ state: 'detached' })
  await sessionRow('项目 A').waitFor()
  assert.equal(await warning(page).count(), 0)
  assert.equal(interactionWrites.length, 0)
}
