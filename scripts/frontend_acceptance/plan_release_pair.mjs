import { button, narrow, check } from './registry_fixture.mjs'
import { task, python, dialog, exact, details, scope, allow, ids, reads } from './task_fixture_pair.mjs'

export async function release(page, activate, inspectOnly = false) {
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
  if (!python && !inspectOnly) {
    await button(view, '重试读取设置').waitFor()
    check(
      'FE8.Rust.release',
      first.headers()['x-rc-stub'] === 'true' &&
        !(await trigger.count()) &&
        !reads.some((r) => r.url() === get) &&
        !ids.length,
      'Rust 账号配置为占位，无法进入原会话应用流程，未触发 H099 或 H100',
    )
    return
  }
  await trigger.waitFor()
  const initial = await first.json()
  check(
    'W19-435',
    initial.enabled === false &&
      initial.writable &&
      initial.epoch === epoch &&
      initial.targetId === target &&
      !reads.some((r) => r.url() === get) &&
      !ids.length,
    '展开后只有当前账号 H071，点击应用前尚无原会话预检和写入',
  )
  const unavailable = '暂时无法核对会话，请稍后重试。'
  for (const [w, status, label] of [
    ['W19-440', 'unsaved', '此会话尚无可恢复的历史记录。'],
    ['W19-436', 'busy', '请等当前轮结束后再应用。'],
    ['W19-441', 'unavailable', unavailable],
    ['W19-438', 'goal', '有活动目标，请等目标完成或暂停后再应用。原目标会保留。'],
    ['W19-437', 'pending', '请先处理待交互请求，或等待排队消息处理完毕。'],
  ]) {
    const response = await inspect()
    const data = await response.json()
    check(
      w + '.reply',
      response.ok() && reported(data) && data.state === status && data.revision === null,
      'H099 验证同代会话，不可应用时没有有效修订',
    )
    await exact(view, label).waitFor()
    check(w, !(await submit.count()) && (await trigger.isEnabled()) && !ids.length, label)
  }
  async function confirm(enabled, showImpact = false) {
    const response = await inspect()
    const data = await response.json()
    await confirmation.waitFor()
    check(
      'FE8.H099.ready.' + ids.length,
      response.ok() && ready(data) && data.enabled === enabled && (await submit.isEnabled()),
      '独立核对同一会话、代次和已保存账号开关，取得 64 位修订',
    )
    if (showImpact) {
      const content = (await confirmation.innerText()).replace(/\s+/g, '')
      check(
        enabled ? 'W19-449' : 'W19-450',
        [
          'alphacurrent',
          '已保存为「' + (enabled ? '开启' : '关闭') + '」',
          '其他终端退出同一会话',
          '桌面客户端',
          '共用此SSH',
          '本账号所有RC页面将暂停订阅这一条会话',
          '保留原目标',
          'MCP',
          '工具临时状态可能丢失',
          '手动恢复',
          '60秒',
          '75秒',
          '恢复监控',
        ].every((x) => content.includes(x)) && !ids.length,
        '确认框逐项列出原会话、账号开关、影响范围、其他客户端、目标、MCP、手动恢复与等待时间',
      )
      check(
        'W19-445.confirm.' + enabled,
        await page
          .locator('.plan-tool[open] button')
          .filter({ hasText: /(开启|关闭)计划工具/ })
          .isDisabled(),
        '独立确认期间禁止修改账号开关',
      )
      await activate(button(confirmation, '取消'))
      await confirmation.waitFor({ state: 'hidden' })
      check(
        'W19-451.' + enabled,
        (await panel.isVisible()) &&
          (await trigger.evaluate((el) => el === document.activeElement)) &&
          !ids.length,
        '取消恢复应用按钮焦点，工作计划仍在，未发起写入',
      )
    }
    return data.revision
  }
  if (inspectOnly) return confirm(false, true)
  const updated = await (await confirm(false, true).then(inspect)).json()
  await exact(view, '设置已变化，请收起后重新展开计划工具设置。').waitFor()
  check(
    'W19-442',
    ready(updated) && updated.enabled === true && !(await submit.count()) && !ids.length,
    '同一会话已取到开启状态，旧面板仍显示关闭，要求重新展开',
  )
  await activate(summary)
  await trigger.waitFor({ state: 'hidden' })
  const [reopened] = await Promise.all([page.waitForResponse(config), activate(summary)])
  await button(view, '关闭计划工具').waitFor()
  check('FE8.H071.again', (await reopened.json()).enabled === true, '重新展开后 H071 已显示真实开启值')
  for (const [w, change] of [
    ['W19-443', { epoch: 'obsolete' }],
    ['W19-444', { revision: null }],
  ]) {
    let valid = false
    await page.route(
      get,
      async (route) => {
        const response = await route.fetch()
        const body = await response.json()
        valid = response.ok() && ready(body) && body.enabled
        await route.fulfill({ response, json: { ...body, ...change } })
      },
      { times: 1 },
    )
    await inspect()
    await exact(view, unavailable).waitFor()
    check(
      w,
      valid && !(await submit.count()) && (await trigger.isEnabled()) && !ids.length,
      '对真实 H099 的代次或修订做一次受控交付，拒绝进入确认，不提交',
    )
  }
  await confirm(true, true)
  async function apply(revision, lost = false) {
    if (lost)
      await page.evaluate((path) => {
        const original = window.fetch
        window.fetch = async (...args) => {
          const result = await original(...args)
          if (result.url === path && args[1]?.method === 'POST') {
            window.fetch = original
            await result.arrayBuffer()
            throw new TypeError('Synthetic lost reply')
          }
          return result
        }
      }, url)
    allow(url, { expectedRevision: revision, confirmed: true }, 'POST')
    const [response] = await Promise.all([page.waitForResponse(url), activate(submit)])
    return response.json()
  }
  const old = await confirm(true)
  const rejected = await apply(old)
  await exact(view, '未能暂停订阅，请重新核对会话。').waitFor()
  check(
    'W19-454',
    receipt(rejected, 'rejected') &&
      ids.length === 1 &&
      (await trigger.isEnabled()) &&
      !(await button(view, '核对结果').count()),
    '提交后同账号配置版本变化，H100 明确拒绝，重新提供预检入口，无重放或误报',
  )
  const current = await confirm(true)
  const confirmed = await apply(current, narrow)
  check(
    'W19-452',
    old !== current && ids.length === 2 && receipt(confirmed, 'confirmed'),
    '按新的会话修订、明确确认和新操作号提交一次，服务确认暂停原会话 RC 订阅',
  )
  if (narrow) {
    await exact(view, '应用结果待核对，请勿重复提交。').waitFor()
    check(
      'W19-456',
      (await exact(view, ids.at(-1)).isVisible()) && !(await trigger.count()) && ids.length === 2,
      '浏览器丢失确认回包，保留原号和核对入口，不再提交',
    )
    const [result] = await Promise.all([
      page.waitForResponse(base + '/operations/' + ids.at(-1)),
      activate(button(view, '核对结果')),
    ])
    check(
      'W19-458',
      result.ok() && receipt(await result.json(), 'confirmed') && ids.length === 2,
      '按原号核对已确认回执，没有重发暂停请求',
    )
  }
  await exact(view, '已暂停本会话的 RC 订阅。卸载后请点「恢复会话」手动恢复。').waitFor()
  check(
    'W19-453',
    !(await trigger.count()) && !(await button(view, '核对结果').count()) && ids.length === 2,
    '确认后提示已暂停、等待卸载后手动恢复，不重试也不自动恢复',
  )
  await activate(button(panel, '关闭工作计划'))
  const waiting = page.getByText(/正在等待 Codex 卸载会话。请确认其他终端/)
  await waiting.waitFor()
  const note = await waiting.innerText()
  await exact(page.locator('.chat-header'), '等待卸载').waitFor()
  check(
    'W19-459',
    note.includes('退出同一会话') &&
      note.includes('卸载后点「恢复会话」') &&
      note.includes('75 秒') &&
      note.includes('恢复监控'),
    '真实目录或控制快照提示退出、等待、手动恢复以及 75 秒后可能恢复监控',
  )
  check(
    'W19-460',
    !(await button(page, '接入会话').count()) &&
      !(await button(page, '恢复会话').count()) &&
      !(await page.getByLabel('会话消息输入').count()) &&
      ids.length === 2,
    '等待卸载期间无接入、恢复、输入入口，未自动发起生命周期操作',
  )
}
if (process.argv[1] === import.meta.filename) await task((page, activate) => release(page, activate))
