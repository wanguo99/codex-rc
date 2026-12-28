import { button, narrow, check } from './registry_fixture.mjs'
import { task, toolWrites, dialog, exact, details, scope, allow, ids, reads } from './task_fixture_pair.mjs'

const connection = process.env.RC_TASK_SCENARIO === 'connection'
const code = (n) => 'W19-' + (connection ? n + 34 : n)

async function mount(page, activate) {
  if (!connection) {
    await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
    return dialog(page, '工作计划')
  }
  if (narrow) await activate(button(page, '返回会话列表'))
  if (narrow) await activate(button(page, '展开导航侧栏'))
  await activate(button(page, '连接管理'))
  const card = dialog(page, '连接管理').locator(
    '.environment-card[data-environment-id=' + JSON.stringify(scope.target) + ']',
  )
  await activate(button(card, '详情'))
  return dialog(page, '连接详情')
}

await task(async (page, activate) => {
  const { base, epoch, target } = scope
  const url = base + '/plan-tool'
  const get = url + '?epoch=' + encodeURIComponent(epoch)
  const context = await mount(page, activate)
  const view = context.locator('.plan-tool')
  const summary = exact(view, '计划工具设置')
  const retry = button(view, '重试读取设置')
  const click = (name) => activate(button(view, name))
  const valid = (data) =>
    data.targetId === target &&
    data.epoch === epoch &&
    data.writable &&
    data.reason === null &&
    data.enabled === data.effective &&
    /^[0-9a-f]{64}$/.test(data.revision)
  const match = (receipt, status) =>
    receipt.action === 'plan_tool' &&
    receipt.operationId === ids.at(-1) &&
    receipt.targetId === target &&
    receipt.threadId == null &&
    receipt.state === status
  async function read(action) {
    const [response] = await Promise.all([page.waitForResponse(get), action()])
    return response
  }
  await summary.waitFor()
  check('FE8.H071.lazy', !reads.some((r) => r.url() === get) && !ids.length, '打开上级面板不预取计划工具配置')
  let projected = false
  if (toolWrites)
    await page.route(
      get,
      async (route) => {
        const response = await route.fetch()
        const data = await response.json()
        projected = response.ok() && valid(data) && data.enabled === false
        await route.fulfill({ status: 503, json: { detail: '合成设置读取暂不可用' } })
      },
      { times: 1 },
    )
  const first = await read(() => activate(summary))
  await retry.waitFor()
  if (!toolWrites) {
    const data = await first.json()
    check(
      'FE8.Rust.H071',
      first.ok() &&
        first.headers()['x-rc-stub'] === 'true' &&
        !data.writable &&
        data.reason === 'unsupported' &&
        !(await button(view, '开启计划工具').count()) &&
        !(await button(view, '应用到原会话').count()) &&
        !ids.length,
      'Rust H071 为占位，不显示设置写入和应用入口',
    )
    const again = await read(() => activate(retry))
    check(
      code(369) + '.blocked',
      again.headers()['x-rc-stub'] === 'true' && !(await button(view, '确认开启').count()) && !ids.length,
      '重试仍为只读占位，不执行 H072 或应用请求',
    )
    return
  }
  check(
    code(narrow ? 362 : 361),
    projected && first.status() === 503 && !ids.length && (await retry.isEnabled()),
    '明确展开时读取 H071，受控交付一次 503 后显示重试，不显示写入成功',
  )
  const second = await read(() => activate(retry))
  let active = await second.json()
  await button(view, '开启计划工具').waitFor()
  check(
    code(369),
    second.ok() && valid(active) && !active.enabled && !(await retry.count()),
    '只读重试回到同一账号和代次，取得已关闭状态与有效修订',
  )
  const account = await view.locator('.tool-content > strong').innerText()
  check(
    code(370),
    account.endsWith(' · 系统账号') &&
      account.includes(connection ? '@127.0.0.1' : 'alpha') &&
      (await view.getByText(/账号配置 · update_plan 已关闭/).isVisible()) &&
      !ids.length,
    '账号标签和有效配置状态一致，首次读取不修改',
  )
  async function toggle(enabled, state, index, lost = false) {
    const label = enabled ? '开启' : '关闭'
    await click(label + '计划工具')
    const confirm = button(view, '确认' + label)
    await confirm.waitFor()
    const before = active.revision
    check(
      'FE8.H072.confirm.' + index,
      ids.length === index && (await view.getByText(/同账号的其他客户端也会受影响/).isVisible()),
      '仅在确认后允许修改固定键，确认前没有写入',
    )
    allow(url, { enabled, expectedRevision: before, confirmed: true })
    if (lost)
      await page.evaluate((path) => {
        const original = window.fetch
        window.fetch = async (...args) => {
          const result = await original(...args)
          if (result.url === path && args[1]?.method === 'PATCH') {
            window.fetch = original
            await result.arrayBuffer()
            throw new TypeError('Synthetic lost reply')
          }
          return result
        }
      }, url)
    const [response, current] = await Promise.all([
      page.waitForResponse(url),
      lost ? null : page.waitForResponse(get),
      activate(confirm),
    ])
    const data = await response.json()
    check(
      'FE8.H072.response.' + index,
      response.ok() && match(data, state) && ids.length === index + 1,
      '真实配置回执验证操作号、目标、动作和作用域，未提交会话设置或消息',
    )
    if (lost) return
    active = await current.json()
    check(
      'FE8.H071.recheck.' + index,
      current.ok() && valid(active) && before !== active.revision,
      '每次确认后重查服务端实际配置和新修订',
    )
  }
  await toggle(true, 'rejected', 0)
  await view.getByText(/设置未保存/).waitFor()
  check(
    code(385),
    !active.enabled && (await button(view, '开启计划工具').isEnabled()) && ids.length === 1,
    '合成端在确认前变更版本，旧配置写入被真实服务拒绝，不自动重试',
  )
  await toggle(true, 'confirmed', 1)
  await button(view, '关闭计划工具').waitFor()
  check(code(380), active.enabled && ids.length === 2, '明确确认后版本匹配，固定设置从关闭变为开启')
  check(
    code(383),
    await view.getByText(/账号配置已保存。已加载的会话仍沿用原设置/).isVisible(),
    '仅在配置回读吻合后显示保存提示，说明存量会话沿用旧值',
  )
  await toggle(false, 'confirmed', 2)
  await button(view, '开启计划工具').waitFor()
  check(code(381), !active.enabled && ids.length === 3, '仅更改同一账号固定计划工具设置，回读已关闭')
  await toggle(true, 'confirmed', 3)
  await view.getByText(/配置已变化，请重新核对/).waitFor()
  check(
    code(384),
    !active.enabled && ids.length === 4,
    '服务完成开启后合成端再次变更，回读不匹配时提示重新核对',
  )
  await toggle(true, 'confirmed', 4, true)
  await view.getByText(/保存结果待核对/).waitFor()
  const [checked, refreshed] = await Promise.all([
    page.waitForResponse(base + '/operations/' + ids.at(-1)),
    page.waitForResponse(get),
    click('核对结果'),
  ])
  await button(view, '关闭计划工具').waitFor()
  active = await refreshed.json()
  check(
    code(387),
    checked.ok() &&
      match(await checked.json(), 'confirmed') &&
      valid(active) &&
      active.enabled &&
      ids.length === 5,
    '浏览器丢弃真实成功回包后只按原 ID 查询并重读已开启配置',
  )
  if (!narrow) {
    for (const [key, n] of [
      ['Enter', 363],
      ['Space', 364],
    ]) {
      await click('关闭计划工具')
      const confirm = button(view, '确认关闭')
      await confirm.waitFor()
      const before = reads.filter((r) => r.url() === get).length
      await summary.press(key)
      await confirm.waitFor({ state: 'hidden' })
      const closed =
        (await view.getAttribute('open')) === null && reads.filter((r) => r.url() === get).length === before
      const response = await read(() => summary.press(key))
      const next = await response.json()
      await button(view, '关闭计划工具').waitFor()
      check(
        code(n + 4),
        closed && !(await confirm.count()) && ids.length === 5 && next.revision === active.revision,
        key + ' 收起并撤销本次未提交的确认，收起过程没有配置请求',
      )
      check(
        code(n),
        response.ok() && valid(next) && next.revision === active.revision && ids.length === 5,
        key + ' 展开复核同一目标配置，未再次修改',
      )
    }
  }
})
