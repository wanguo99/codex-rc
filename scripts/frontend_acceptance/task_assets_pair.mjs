import { button, check } from './registry_fixture.mjs'
import { task, scope, ids, details, dialog, exact, python } from './task_fixture_pair.mjs'

const scenario = process.env.RC_TASK_SCENARIO
await task(async (page, activate) => {
  const { base, path, epoch, target } = scope
  const release = path + '/plan-release'
  const get = base + '/plan-tool?epoch=' + encodeURIComponent(epoch)
  const events = []
  const item = (url) => new URL(url).pathname.match(/\/(TaskProgress|PlanRelease)-[^/]+\.js$/)?.[1]
  page.on('request', (r) => {
    const url = r.url()
    const name = item(url)
    if (name) events.push(name)
    if (url.startsWith(path + '/details')) events.push('details')
    if (url.startsWith(release)) events.push('release')
    if (url.startsWith(base + '/plan-tool'))
      events.push(url === get && r.method() === 'GET' ? 'tool' : 'write')
  })
  const block = scenario === 'panel' ? 'TaskProgress' : scenario === 'release' ? 'PlanRelease' : null
  let failedRequests = 0
  if (block)
    await page.route('**/assets/' + block + '-*.js', (r) => {
      failedRequests++
      return r.abort('failed')
    })
  // A failed modulepreload can be followed by the import itself. Count both,
  // while still requiring the exact number and order of HTTP API requests.
  const failureOnly = (...before) =>
    failedRequests > 0 &&
    failedRequests <= 2 &&
    events.join() === before.concat(Array(failedRequests).fill(block)).join()
  const settled = () =>
    page.evaluate(
      () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))),
    )
  const open = button(page.locator('.chat-header'), '工作计划')
  const panel = dialog(page, '工作计划')
  if (scenario === 'panel') {
    const draft = page.getByLabel('会话消息输入', { exact: true })
    await draft.fill('保留合成草稿')
    await Promise.all([page.waitForEvent('requestfailed', (r) => item(r.url()) === block), activate(open)])
    await settled()
    check(
      'W19-469',
      failureOnly() &&
        !(await panel.count()) &&
        (await draft.inputValue()) === '保留合成草稿' &&
        !ids.length &&
        (await page.evaluate(() => sessionStorage.getItem('codex-rc.startup-retry') === null)),
      '工作计划分包拦截 ' + failedRequests + ' 次，未打开浮窗、读取详情或重载，原聊天输入不变',
    )
    return
  }
  await details(page, activate, open, 'plan')
  const view = panel.locator('.plan-tool')
  const summary = exact(view, '计划工具设置')
  await summary.waitFor()
  const apply = button(view, '应用到原会话')
  const failed = python && block ? page.waitForEvent('requestfailed', (r) => item(r.url()) === block) : null
  const [reply] = await Promise.all([page.waitForResponse(get), activate(summary)])
  if (!python) {
    await button(view, '重试读取设置').waitFor()
    check(
      'FE8.Rust.assets',
      reply.headers()['x-rc-stub'] === 'true' &&
        events.join() === 'TaskProgress,details,tool' &&
        !(await apply.count()) &&
        !ids.length,
      'H071 占位，未加载应用分包、查询预检或发出变更',
    )
    return
  }
  const data = await reply.json()
  const valid =
    reply.ok() && data.targetId === target && data.epoch === epoch && data.writable && data.enabled === false
  await button(view, '开启计划工具').waitFor()
  if (failed) {
    await failed
    await settled()
    check(
      'W19-471',
      valid &&
        failureOnly('TaskProgress', 'details', 'tool') &&
        !(await apply.count()) &&
        (await button(view, '开启计划工具').isEnabled()) &&
        !ids.length,
      '应用分包拦截 ' + failedRequests + ' 次，配置及开关可用，未出现应用按钮或触发预检和写入',
    )
  } else {
    await apply.waitFor()
    check(
      'W19-470',
      valid &&
        events.join() === 'TaskProgress,details,tool,PlanRelease' &&
        (await apply.isEnabled()) &&
        !ids.length,
      '明确 H071 后取得原会话应用控件，配置只读一次，未触发 H099 或变更',
    )
  }
})
