import { button, check, narrow } from './registry_fixture.mjs'
import {
  task,
  python,
  dialog,
  exact,
  details,
  scope,
  allow,
  ids,
  reads,
  allowPlanReview,
} from './task_fixture_pair.mjs'

const connection = process.env.RC_TASK_SCENARIO === 'connection'
const code = (n) => 'W19-' + (connection ? n + 34 : n)
await task(async (page, activate, writes) => {
  const { base, epoch, target } = scope
  if (connection) {
    if (narrow) {
      await activate(button(page, '返回会话列表'))
      await activate(button(page, '展开导航侧栏'))
    }
    await activate(button(page, '连接管理'))
    const card = dialog(page, '连接管理').locator(
      '.environment-card[data-environment-id=' + JSON.stringify(target) + ']',
    )
    await activate(button(card, '详情'))
  } else await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  const view = dialog(page, connection ? '连接详情' : '工作计划').locator('.plan-tool')
  const summary = exact(view, '计划工具设置')
  const url = base + '/plan-tool'
  const get = url + '?epoch=' + encodeURIComponent(epoch)
  const [first] = await Promise.all([page.waitForResponse(get), activate(summary)])
  if (!python) {
    await button(view, '重试读取设置').waitFor()
    check(
      'FE8.Rust.H071.unknown',
      first.headers()['x-rc-stub'] === 'true' &&
        !(await button(view, '开启计划工具').count()) &&
        !(await button(view, '核对结果').count()) &&
        !ids.length,
      'Rust H071 占位，未出现写入和核对入口',
    )
    return
  }
  const click = (name) => activate(button(view, name))
  const data = await first.json()
  await button(view, '开启计划工具').waitFor()
  const apply = button(view, '应用到原会话')
  if (!connection) await apply.waitFor()
  check(
    'W19-431.' + (connection ? 'account' : 'thread'),
    data.writable &&
      data.targetId === target &&
      data.epoch === epoch &&
      data.enabled === false &&
      (await apply.count()) === (connection ? 0 : 1),
    '只有工作计划内同会话可见应用控件，连接详情不提供应用入口',
  )
  await click('开启计划工具')
  await button(view, '确认开启').waitFor()
  check('W19-431.confirm', !(await apply.count()) && !ids.length, '账号设置待确认时原会话应用控件不挂载')
  allow(url, { enabled: true, expectedRevision: data.revision, confirmed: true })
  const [result] = await Promise.all([page.waitForResponse(url), click('确认开启')])
  const id = ids[0]
  const op = base + '/operations/' + id
  const same = (record, reviewed = false) =>
    record.action === 'plan_tool' &&
    record.threadId === null &&
    record.operationId === id &&
    record.targetId === target &&
    record.state === 'unknown' &&
    record.reviewed === reviewed
  const locked = async () =>
    ids.length === 1 &&
    (await exact(view, id).isVisible()) &&
    !(await button(view, '关闭计划工具').count()) &&
    !(await button(view, '开启计划工具').count())
  const manual = button(view, '已核对配置')
  await exact(view, '保存结果待核对，请勿重复提交。').waitFor()
  check(
    code(386),
    same(await result.json()) && (await locked()) && !(await manual.count()),
    '真实未决账号回执只显示原号和核对入口，未重新写入',
  )
  async function inspect(n, enabled, label) {
    const [record, config] = await Promise.all([
      page.waitForResponse(op),
      page.waitForResponse(get),
      click('核对结果'),
    ])
    const current = await config.json()
    await exact(view, '当前账号配置' + label + '。核对后可再次修改。').waitFor()
    check(
      code(387) + '.' + n,
      record.ok() &&
        same(await record.json()) &&
        config.ok() &&
        current.pendingOperationId === id &&
        current.epoch === epoch &&
        current.targetId === target &&
        (await locked()),
      '按原号读取账号回执，未知时同账号重读，待处理编号保持一致',
    )
    check(
      code(n),
      current.enabled === enabled && current.effective === (enabled === true) && (await manual.isEnabled()),
      '核对期间配置' + label + '，仍须明确人工确认',
    )
  }
  for (const [key, n, expected, content, close] of [
    ['Enter', 388, null, '未单独设置', 367],
    ['Space', 390, false, '已关闭', 368],
  ]) {
    await inspect(n, expected, content)
    if (!narrow) {
      const count = () => reads.filter((r) => r.url() === op || r.url() === get).length
      const before = count()
      await summary.press(key)
      await manual.waitFor({ state: 'hidden' })
      const hidden = (await view.getAttribute('open')) === null
      await summary.press(key)
      await button(view, '核对结果').waitFor()
      check(
        code(close) + '.review',
        hidden && !(await manual.count()) && (await locked()) && count() === before,
        key + ' 折叠撤销本次人工核对资格。重开保留原操作号，没有重读或重写',
      )
    }
  }
  await inspect(389, true, '已开启')
  const prompt = async (accept) => {
    let valid = false
    page.once('dialog', async (dialog) => {
      valid = dialog.type() === 'confirm' && dialog.message() === '确认已核对配置？不会重新写入。'
      await (accept && valid ? dialog.accept() : dialog.dismiss())
    })
    await activate(manual)
    check(code(391) + '.' + accept, valid, '浏览器原生确认明确只标记核对，不重新写入')
  }
  const checks = () => reads.filter((r) => r.url() === op).length
  const before = checks()
  await prompt(false)
  check(
    code(392),
    (await locked()) && (await manual.isEnabled()) && checks() === before && !writes.includes(op + '/review'),
    '放弃确认仍待核对，没有新增回执读取和核对写入',
  )
  await activate(summary)
  await manual.waitFor({ state: 'hidden' })
  await activate(summary)
  await button(view, '核对结果').waitFor()
  check(
    code(narrow ? 366 : 365),
    !(await manual.count()) && (await locked()) && checks() === before,
    '折叠后清除本次人工核对资格，重新展开仅保留原号',
  )
  await inspect(389, true, '已开启')
  const review = allowPlanReview()
  const order = []
  page.on('response', (r) => {
    if ([op, review, get].includes(r.url())) order.push(r.url())
  })
  const [prior, reviewed, after] = await Promise.all([
    page.waitForResponse(op),
    page.waitForResponse(review),
    page.waitForResponse(get),
    prompt(true),
  ])
  const latest = await after.json()
  await button(view, '关闭计划工具').waitFor()
  check(
    code(393),
    same(await prior.json()) &&
      same(await reviewed.json(), true) &&
      latest.pendingOperationId === null &&
      latest.enabled === true &&
      latest.epoch === epoch &&
      latest.targetId === target &&
      order.join() === [op, review, get].join() &&
      writes.filter((x) => x === review).length === 1 &&
      ids.length === 1 &&
      !(await manual.count()),
    '原号重读仍未知，只登记一次已核对，再刷新已开启配置，未重复变更',
  )
})
