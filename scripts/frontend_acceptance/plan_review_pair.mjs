import { button, narrow, check } from './registry_fixture.mjs'
import { task, python, dialog, exact, details, scope, allow, ids, reads } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  const { base, path, id, target, epoch } = scope
  const url = path + '/plan-release'
  const get = url + '?epoch=' + encodeURIComponent(epoch)
  const config = base + '/plan-tool?epoch=' + encodeURIComponent(epoch)
  await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  const panel = dialog(page, '工作计划')
  const view = panel.locator('.plan-tool')
  const summary = exact(view, '计划工具设置')
  const trigger = button(view, '应用到原会话')
  const confirmation = dialog(page, '确认应用计划工具')
  const submit = button(confirmation, '确认应用')
  const inspect = () =>
    Promise.all([page.waitForResponse(get), activate(trigger)]).then(([response]) => response)
  const reported = (data) =>
    data.targetId === target && data.threadId === id && data.epoch === epoch && !data.pendingOperationId
  const ready = (data) => reported(data) && data.state === 'ready' && /^[0-9a-f]{64}$/.test(data.revision)
  const receipt = (data, state) =>
    data.targetId === target &&
    data.threadId === id &&
    data.action === 'plan_release' &&
    data.operationId === ids.at(-1) &&
    data.state === state
  const [first] = await Promise.all([page.waitForResponse(config), activate(summary)])
  if (!python) {
    await button(view, '重试读取设置').waitFor()
    check(
      'FE8.Rust.review',
      first.headers()['x-rc-stub'] === 'true' &&
        !(await trigger.count()) &&
        !reads.some((r) => r.url() === get) &&
        !ids.length,
      'Rust 账号配置为占位，无法进入原会话应用流程，未触发 H099 或 H100',
    )
    return
  }
  await trigger.waitFor()
  const preflight = await inspect()
  const current = await preflight.json()
  await confirmation.waitFor()
  check(
    'FE8.review.ready',
    preflight.ok() && ready(current) && !ids.length && (await submit.isEnabled()),
    '同一账号空闲会话已明确保存工具设置，可以提交一次应用',
  )
  allow(url, { expectedRevision: current.revision, confirmed: true }, 'POST')
  const [result] = await Promise.all([page.waitForResponse(url), activate(submit)])
  const unknown = await result.json()
  check(
    'FE8.review.unknown',
    result.ok() && ids.length === 1 && receipt(unknown, 'unknown') && !unknown.reviewed,
    '本次原生响应无法确认，H100 返回同一操作号的未知回执',
  )
  const pending = exact(view, '应用结果待核对，请勿重复提交。')
  const read = button(view, '核对结果')
  await pending.waitFor()
  await activate(button(panel, '关闭工作计划'))
  await panel.waitFor({ state: 'hidden' })
  await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  await panel.waitFor()
  await activate(summary)
  await trigger.waitFor()
  const wait = await inspect()
  const stuck = await wait.json()
  await pending.waitFor()
  check(
    'W19-457',
    wait.ok() &&
      stuck.state === 'waiting' &&
      stuck.pendingOperationId === ids[0] &&
      stuck.epoch === epoch &&
      stuck.targetId === target &&
      stuck.threadId === id &&
      (await exact(view, ids[0]).isVisible()) &&
      (await read.isEnabled()) &&
      !(await trigger.count()) &&
      !(await submit.count()) &&
      ids.length === 1,
    '重新打开后预检找回同一编号，只能核对回执，没有重新暂停订阅',
  )
  const op = base + '/operations/' + encodeURIComponent(ids[0])
  const [before] = await Promise.all([page.waitForResponse(op), activate(read)])
  const record = await before.json()
  await pending.waitFor()
  check(
    'FE8.review.peer',
    before.ok() && receipt(record, 'unknown') && !record.reviewed && ids.length === 1,
    '只对本次隔离操作的同号未知回执执行人工核对',
  )
  const peer = await page.context().request.post(op + '/review', {
    headers: { Origin: new URL(op).origin, 'X-RC-Device': before.request().headers()['x-rc-device'] },
    data: {},
    maxRedirects: 0,
  })
  const reviewed = await peer.json()
  check(
    'FE8.review.mark',
    peer.ok() && receipt(reviewed, 'unknown') && reviewed.reviewed,
    '隔离客户端显式登记人工复核，原生状态仍未确认',
  )
  const [after] = await Promise.all([page.waitForResponse(op), activate(read)])
  const latest = await after.json()
  await exact(view, '已人工核对，请重新检查会话状态。').waitFor()
  check(
    'W19-455',
    after.ok() &&
      receipt(latest, 'unknown') &&
      latest.reviewed &&
      !(await read.count()) &&
      (await trigger.isEnabled()) &&
      ids.length === 1,
    '人工复核只解除回执锁定，没有显示已暂停或已卸载',
  )
  const recheck = await inspect()
  const next = await recheck.json()
  await exact(view, '正在等待会话卸载。看到「恢复会话」后请手动恢复。').waitFor()
  check(
    'W19-439',
    recheck.ok() &&
      reported(next) &&
      next.state === 'waiting' &&
      next.revision === null &&
      !(await submit.count()) &&
      ids.length === 1,
    '再次预检仍在等待卸载，提示手动恢复，没有确认、重发或自动恢复',
  )
})
