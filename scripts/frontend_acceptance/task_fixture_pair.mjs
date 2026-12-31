// One isolated, idle thread. Mutations require explicit, unique, scoped intent.
import assert from 'node:assert/strict'
import { isDeepStrictEqual } from 'node:util'
import {
  api,
  mode,
  narrow,
  origin,
  password,
  login,
  button,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

export const python = mode === 'python'
export const exact = (root, text) => root.getByText(text, { exact: true })
export const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
export const scope = {}
const intents = []
export const ids = []
export const reads = []

export function allow(url, fields, method = 'PATCH') {
  assert.ok(python || taskWrite(url, method))
  intents.push({ url, fields, method, check: typeof fields === 'function' ? fields : null })
}

// A review records a manual check of an existing operation. It has an empty
// payload, is never assigned a new ID and can only target the last intent.
let planId
export function allowPlanReview() {
  assert.ok(python && !intents.length && planId && planId === ids.at(-1))
  planId = undefined
  const url = scope.base + '/operations/' + encodeURIComponent(ids.at(-1)) + '/review'
  intents.push({ url, method: 'POST', review: true })
  return url
}

function permit(req) {
  const { base, path, id, epoch } = scope
  if (!path || !['PATCH', 'POST'].includes(req.method())) return false
  const body = req.postDataJSON()
  if (req.method() === 'PATCH' && req.url() === base + '/preferences') {
    const { connectionEpoch, scope, revision, data } = body
    return (
      !!connectionEpoch &&
      !!scope &&
      Number.isSafeInteger(revision) &&
      Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
      !data.pins.length &&
      !data.manualOrder.length &&
      Object.keys(data.seen).length === 1 &&
      !!data.seen[id]
    )
  }
  if (req.method() === 'PATCH' && req.url().startsWith(path + '/reading?')) {
    const q = new URL(req.url()).searchParams
    return !!q.get('epoch') && !!q.get('scope') && q.get('archived') === 'false'
  }
  const next = intents[0]
  if (!next || next.url !== req.url() || next.method !== req.method()) return false
  if (next.review) {
    if (!isDeepStrictEqual(body, {})) return false
    intents.shift()
    return true
  }
  const { operationId, connectionEpoch, ...fields } = body
  if (
    !operationId ||
    ids.includes(operationId) ||
    connectionEpoch !== epoch ||
    !isDeepStrictEqual(fields, next.check?.(fields) ?? next.fields)
  )
    return false
  planId = req.url() === base + '/plan-tool' && req.method() === 'PATCH' ? operationId : undefined
  ids.push(operationId)
  intents.shift()
  return true
}

export async function details(page, activate, trigger, section) {
  const { path, id, target, epoch } = scope
  const [res] = await Promise.all([
    page.waitForResponse(path + '/details?section=' + section),
    activate(trigger),
  ])
  const data = await res.json()
  check(
    'FE8.H088.' + section,
    res.ok() &&
      res.request().method() === 'GET' &&
      res.headers()['x-rc-stub'] !== 'true' &&
      data.thread.id === id &&
      data.threadId === id &&
      data.epoch === epoch &&
      data.targetId === target,
    '详情读取来自同一会话、目标和连接代次',
  )
  return data
}
export async function goals(page, activate, requireCurrent = false) {
  await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  const data = await details(page, activate, button(dialog(page, '工作计划'), '创建或执行'), 'goal')
  const view = dialog(page, '任务目标')
  if (!goalOK && !requireCurrent) {
    await view.getByText(/当前后台暂时无法提供目标信息/).waitFor()
    check(
      'FE8.Rust.goal',
      data.goal === null &&
        !(await button(view, '创建目标').count()) &&
        !(await button(view, '编辑目标').count()) &&
        !ids.length,
      'Rust 详情未返回目标能力，创建和编辑均不可用，未请求目标写入',
    )
    return
  }
  return { view, goal: data.goal }
}

export function task(run) {
  return pair(() =>
    fixture(
      narrow,
      async (page, writes, activate) => {
        page.on('response', (r) => {
          if (r.request().method() === 'GET' && r.url().startsWith(api)) reads.push(r)
        })
        await page.goto(origin)
        const [index] = await Promise.all([
          page.waitForResponse(api + 'targets'),
          login(page, 'admin', password, activate),
        ])
        const target = (await index.json()).items[0].id
        const base = api + 'targets/' + encodeURIComponent(target)
        const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
        const id = await row.getAttribute('data-thread-id')
        const path = base + '/threads/' + encodeURIComponent(id)
        Object.assign(scope, { id, path, base, target })
        const [reply] = await Promise.all([
          page.waitForResponse((r) => r.url().startsWith(path + '/transcript?')),
          activate(row),
        ])
        const data = await reply.json()
        scope.epoch = data.epoch
        await exact(page.locator('.transcript'), 'alpha paired message').waitFor()
        check(
          'FE8.thread',
          !!data.epoch && data.threadId === id && data.targetId === target,
          '绑定合成已接入会话、目标和代次',
        )
        await run(page, activate, writes)
        check(
          'FE8.intents',
          // Account-level plan-tool settings and thread actions both issue receipts.
          // List preferences and reading positions are checked separately by permit.
          !intents.length && writes.filter(isTaskWrite).length === ids.length,
          '合成写入均由明确操作触发，操作号不重复，未重放请求',
        )
      },
      permit,
    ),
  )
}

export function version(goal) {
  assert.ok(goal.revision && Number.isInteger(goal.updatedAt))
  return { expectedUpdatedAt: goal.updatedAt, expectedRevision: goal.revision }
}

export async function commitGoal(page, activate, trigger, fields) {
  const { path, base, id, target, epoch } = scope
  const url = path + '/goal'
  const offset = reads.length
  let approved
  allow(url, () => {
    approved = reads.length
    return fields
  })
  const [response, details] = await Promise.all([
    page.waitForResponse((r) => r.url() === url && r.request().method() === 'PATCH'),
    page.waitForResponse(path + '/details?section=goal'),
    activate(trigger),
  ])
  const receipt = await response.json()
  const current = await details.json()
  check(
    'FE8.H089.' + fields.change,
    response.ok() &&
      receipt.targetId === target &&
      receipt.threadId === id &&
      receipt.operationId === ids.at(-1) &&
      receipt.state === 'confirmed' &&
      receipt.action === 'goal' &&
      details.ok() &&
      current.targetId === target &&
      current.thread.id === id &&
      current.threadId === id &&
      current.epoch === epoch,
    '同一目标动作和操作号返回确认，重新读取当前会话目标',
  )
  assert.ok(Number.isInteger(approved))
  const recent = reads.slice(offset, approved)
  const find = async (url) => {
    const result = recent.find((r) => r.url() === url)
    assert.ok(result?.ok())
    return result.json()
  }
  const control = await find(path + '/control')
  const operations = await find(base + '/operations?threadId=' + encodeURIComponent(id))
  const environments = await find(api + 'targets')
  check(
    'W19-251.' + fields.change,
    control.targetId === target &&
      control.epoch === epoch &&
      control.thread.id === id &&
      control.thread.attached &&
      operations.items.every((op) => op.threadId === id && op.targetId === target) &&
      environments.items.some(
        (item) => item.id === target && item.manageable && item.connectionState === 'online',
      ),
    '按下确认后、目标写入前读取会话、近期操作和在线可管理目标，范围和代次一致',
  )
  return { receipt, goal: current.goal.goal, control: control.thread }
}

function isTaskWrite(url) {
  return (
    url === scope.base + '/plan-tool' ||
    (url.startsWith(scope.path + '/') && !url.startsWith(scope.path + '/reading?'))
  )
}

// Only the explicit FE11 entry exercises H072 on both backends.
export const toolWrites = python || process.argv[1] === import.meta.dirname + '/fe11_tool_pair.mjs'

export const goalOK = python || process.argv[1] === import.meta.dirname + '/fe11_goal_pair.mjs'
function taskWrite(url, method) {
  if (method === 'POST' && process.argv[1] === import.meta.dirname + '/plan_return_pair.mjs')
    return url === scope.path + '/plan-release' || url === scope.path + '/resume'
  if (method !== 'PATCH') return false
  if (toolWrites && url === scope.base + '/plan-tool') return true
  return goalOK && [scope.path + '/goal', scope.path + '/settings'].includes(url)
}
