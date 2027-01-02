import { goalReads } from './goal_reads.mjs'
import { button, field, check, api } from './registry_fixture.mjs'
import { scope, task, goals, exact, python, commitGoal, ids } from './task_fixture_pair.mjs'
const objective = '😀'.repeat(4000) + '末'

await task(async (page, activate) => {
  const result = await goals(page, activate)
  if (!python) return
  const { view } = result
  const { path, id, target, epoch, base } = scope
  const input = field(view, '目标内容')
  const usage = view.locator('.progress-body dd').first()
  const review = button(view, '核对结果')
  const select = (name) => activate(button(view, name))
  const detail = path + '/details?section=goal'
  const recent = base + '/operations?threadId=' + encodeURIComponent(id)
  const targets = api + 'targets'
  const original = (op) =>
    op.action === 'goal' &&
    op.operationId === ids[0] &&
    op.targetId === target &&
    op.threadId === id &&
    op.state === 'confirmed'
  let reads = 0,
    checked = 0
  page.on('request', (q) => {
    if (q.url() === detail) reads++
    if (q.url() === base + '/operations/' + ids[0]) checked++
  })
  await select('创建目标')
  await input.fill(objective)
  const { goal } = await commitGoal(page, activate, button(view, '仅创建目标'), {
    change: 'create',
    creationMode: 'paused',
    useAttachment: true,
    objective,
  })
  await exact(view, '预期结果 · 附件全文').waitFor()
  await select('展开完整目标')
  check(
    'W19-595',
    goal.attachment === 'file' &&
      goal.objective === objective &&
      goal.updatedAt === 101 &&
      goal.tokensUsed === 42 &&
      goal.timeUsedSeconds === 8 &&
      (await usage.innerText()) === '42' &&
      (await view.locator('.task-text').textContent()) === objective &&
      reads === 1,
    '附件全文仅存于合成内存文件。读文件前计数 31 和 5，原生复核同版本目标后 H088 带出全文及最新 42 和 8',
  )
  const draft = '合成编辑未派发'
  const alert = view.getByRole('alert').filter({ hasText: '目标暂不可修改' })
  const untouched = async () =>
    ids.length === 1 &&
    !checked &&
    reads === 1 &&
    !(await review.count()) &&
    (await input.isEnabled()) &&
    (await input.inputValue()) === draft
  async function preflight(endpoint, change) {
    await select('编辑目标')
    await input.fill(draft)
    let valid = false,
      changed
    await page.route(
      endpoint,
      async (route) => {
        if (route.request().method() !== 'GET') return route.fallback()
        changed = route.request()
        const response = await route.fetch({ maxRedirects: 0 })
        const data = await response.json()
        const item = data.items.find(
          endpoint === targets
            ? (t) => t.id === target && t.manageable && t.connectionState === 'online'
            : original,
        )
        if (response.ok() && item) {
          change(item)
          valid = (await input.isDisabled()) && !(await alert.count())
        }
        await route.fulfill({ response, json: data })
      },
      { times: 1 },
    )
    const before = goalReads()
    const [response] = await Promise.all([
      page.waitForResponse((r) => r.request() === changed),
      select('确认编辑目标'),
    ])
    await review.or(alert).first().waitFor()
    await input.and(view.locator(':enabled')).or(review).first().waitFor()
    return (
      valid &&
      response.ok() &&
      (await before.observed((thread, items, env) =>
        endpoint === targets
          ? !env.manageable && items.some(original)
          : env.manageable &&
            items.some((op) => op.operationId === ids[0] && op.state === 'unknown' && !op.reviewed),
      ))
    )
  }
  const blocked = await preflight(recent, (op) =>
    Object.assign(op, { action: 'settings', state: 'unknown', reviewed: false }),
  )
  await alert.waitFor()
  check(
    'W19-253',
    blocked && (await untouched()),
    '浏览器只在预检 H067 将一条原目标记录改为未核对的设置操作，编辑稿保留，引导核对记录，无目标派发',
  )
  await select('取消')
  const lost = await preflight(targets, (t) => {
    t.manageable = false
  })
  await alert.waitFor()
  check(
    'W19-254',
    lost && (await untouched()),
    '浏览器仅在预检设备快照移除原目标的管理能力，保留编辑稿并停写，未模拟真实撤权',
  )
  await select('取消')
  const pending = await preflight(recent, (op) => Object.assign(op, { state: 'unknown', reviewed: false }))
  await review.waitFor()
  check(
    'W19-252',
    pending &&
      (await view.locator('code').innerText()) === ids[0] &&
      (await review.isEnabled()) &&
      !checked &&
      ids.length === 1,
    '只在浏览器 H067 将同一真实回执暂置未核对，界面保存并显示原操作号与核对入口，未重提编辑',
  )
  await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
  await page.waitForTimeout(630)
  const deferred = reads === 1 && !checked && (await review.isEnabled())
  const [receipt, response] = await Promise.all([
    page.waitForResponse(base + '/operations/' + ids[0]),
    page.waitForResponse(detail),
    activate(review),
  ])
  const op = await receipt.json(),
    current = await response.json()
  await exact(view, '53').waitFor()
  await page.waitForTimeout(715)
  check(
    'W19-612',
    deferred &&
      receipt.ok() &&
      original(op) &&
      receipt.request().method() === 'GET' &&
      checked === 1 &&
      response.ok() &&
      current.targetId === target &&
      current.threadId === id &&
      current.epoch === epoch &&
      current.goal.goal.revision === goal.revision &&
      current.goal.goal.tokensUsed === 53 &&
      current.goal.goal.timeUsedSeconds === 11 &&
      (await usage.innerText()) === '53' &&
      !(await review.count()) &&
      reads === 2 &&
      ids.length === 1,
    '核对中读连接恢复仅记失效。原操作号真实 GET 确认后只重读目标一次，跨过下个合并周期无重复读取或写入',
  )
})
