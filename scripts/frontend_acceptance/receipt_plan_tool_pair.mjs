import assert from 'node:assert/strict'
import { button, check } from './registry_fixture.mjs'
import { task, python, dialog, exact, details, scope, allow, ids, reads } from './task_fixture_pair.mjs'

// A single synthetic config write. Recheck only its original operation ID,
// never submit a review or replay that write.
await task(async (page, activate) => {
  const { base, target, epoch, id } = scope
  await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  const view = dialog(page, '工作计划').locator('.plan-tool')
  const path = base + '/plan-tool'
  const config = path + '?epoch=' + encodeURIComponent(epoch)
  const [first] = await Promise.all([page.waitForResponse(config), activate(exact(view, '计划工具设置'))])
  if (!python) {
    await button(view, '重试读取设置').waitFor()
    check(
      'FE8.Rust.plan.receipt.blocked',
      first.headers()['x-rc-stub'] === 'true' &&
        !ids.length &&
        !(await button(view, '开启计划工具').count()) &&
        !(await button(view, '核对结果').count()),
      'Rust H071 真实占位，不生成计划工具写入或待核对号，不推断 H068 与 Python 一致',
    )
    return
  }
  const prior = await first.json()
  assert.ok(prior.writable && prior.targetId === target && prior.epoch === epoch && prior.enabled === false)
  await activate(button(view, '开启计划工具'))
  allow(path, { enabled: true, expectedRevision: prior.revision, confirmed: true })
  const [ack] = await Promise.all([page.waitForResponse(path), activate(button(view, '确认开启'))])
  const operation = ids[0]
  const endpoint = base + '/operations/' + operation
  const valid = (row) =>
    row.targetId === target &&
    row.threadId === null &&
    row.action === 'plan_tool' &&
    row.operationId === operation &&
    row.reviewed === false &&
    row.state === 'unknown'
  assert.ok(valid(await ack.json()))
  const query = button(view, '核对结果'),
    manual = button(view, '已核对配置')
  await query.waitFor()
  let next,
    count = 0,
    confirmed = 0
  await page.route(endpoint, async (route) => {
    if (!next || route.request().method() !== 'GET') return route.abort()
    const update = next
    next = null
    count++
    const source = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
    const data = await source.json()
    if (!source.ok() || !valid(data)) return route.abort()
    confirmed++
    await route.fulfill(
      Object.keys(update).length ? { response: source, json: { ...data, ...update } } : { response: source },
    )
  })
  const requests = () => reads.filter((r) => r.url() === config).length
  async function probe(update) {
    next = update
    const n = count + 1
    const [result] = await Promise.all([page.waitForResponse(endpoint), activate(query)])
    const value = await result.json()
    await query.waitFor()
    return (
      !next &&
      count === n &&
      confirmed === n &&
      ids.length === 1 &&
      result.ok() &&
      Object.keys(update).every((key) => value[key] === update[key]) &&
      requests() === 1 &&
      (await exact(view, operation).isVisible()) &&
      !(await manual.count()) &&
      !(await button(view, '关闭计划工具').count())
    )
  }
  check(
    'W21-128.thread',
    await probe({ threadId: id }),
    '真实 H068 未知计划工具回执，仅交付时附当前合法会话 ID，仍拒绝按会话认领账号回执，保留原号，不解锁配置核对',
  )
  check(
    'W21-128.target',
    await probe({ targetId: 'other-target' }),
    '同一真实回执仅换目标，保持待核对，不读配置',
  )
  check('W21-128.action', await probe({ action: 'rename' }), '仅把原动作换成改名，保留原账号操作，不解锁')
  const last = operation.at(-1) === '1' ? '2' : '1'
  check(
    'W21-128.operation',
    await probe({ operationId: operation.slice(0, -1) + last }),
    '仅修改操作号末位，原回执不能被替代',
  )
  check(
    'W21-128.reviewed',
    await probe({ reviewed: 'false' }),
    '仅把已核对标记改为字符串，拒绝不符合结构的回执',
  )
  check('W21-128.state', await probe({ state: 'other' }), '仅交付未知的状态枚举，不冒充成功或可复核结果')
  next = {}
  const [receipt, current] = await Promise.all([
    page.waitForResponse(endpoint),
    page.waitForResponse(config),
    activate(query),
  ])
  await manual.waitFor()
  const actual = await current.json()
  check(
    'W21-128',
    valid(await receipt.json()) &&
      actual.targetId === target &&
      actual.epoch === epoch &&
      actual.pendingOperationId === operation &&
      actual.enabled === true &&
      actual.effective === true &&
      requests() === 2 &&
      confirmed === 7 &&
      count === 7 &&
      ids.length === 1 &&
      (await manual.isEnabled()),
    '最终原样交付 H068，目标、原号、空会话、动作和布尔标记均匹配，再读 H071 同代次未决配置。仅此时人工核对可用，未触发人工核对或再次写入',
  )
})
