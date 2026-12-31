import { button, field, check, api } from './registry_fixture.mjs'
import { scope, task, details, dialog, exact, allow, ids, reads } from './task_fixture_pair.mjs'

const retry = process.env.RC_TASK_SCENARIO === 'retry'
await task(async (page, activate) => {
  const { path, base, id, target, epoch } = scope
  const url = path + '/plan-release'
  const preview = url + '?epoch=' + encodeURIComponent(epoch)
  const prefs = base + '/plan-tool?epoch=' + encodeURIComponent(epoch)
  const original = (url) =>
    url.startsWith(base + '/threads?') && new URL(url).searchParams.get('search') === id
  const lookup = (r) => original(r.url())
  const active = base + '/active-threads'
  const input = field(page, '会话消息输入')
  const resume = button(page, '恢复会话')
  const draft = '合成卸载保留草稿'
  await input.fill(draft)
  await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  const panel = dialog(page, '工作计划')
  const tools = panel.locator('.plan-tool')
  const apply = button(tools, '应用到原会话')
  const [initial] = await Promise.all([page.waitForResponse(prefs), activate(exact(tools, '计划工具设置'))])
  const setting = await initial.json()
  check(
    'FE8.return.setting',
    initial.ok() &&
      initial.request().method() === 'GET' &&
      initial.headers()['x-rc-stub'] !== 'true' &&
      setting.targetId === target &&
      setting.epoch === epoch &&
      setting.writable &&
      setting.enabled === false &&
      !ids.length,
    '同一账号和代次返回真实的计划工具设置，未提交修改或卸载',
  )
  const [ready] = await Promise.all([page.waitForResponse(preview), activate(apply)])
  const inspected = await ready.json()
  const submit = button(dialog(page, '确认应用计划工具'), '确认应用')
  const scoped = (d) => d.targetId === target && d.epoch === epoch
  const firstPage = async () => {
    const r = reads.find(
      (r) => r.url().startsWith(base + '/threads?') && !new URL(r.url()).searchParams.get('search'),
    )
    if (!r) return false
    const d = await r.json()
    return (
      r.ok() && scoped(d) && d.threads.length === 30 && !!d.nextCursor && !d.threads.some((t) => t.id === id)
    )
  }
  const live = await reads.find((r) => r.url() === active && r.ok())?.json()
  check(
    'FE8.return.ready',
    !!live &&
      scoped(live) &&
      live.loadedComplete &&
      live.loadedIds.includes(id) &&
      initial.ok() &&
      ready.ok() &&
      (await firstPage()) &&
      scoped(inspected) &&
      inspected.threadId === id &&
      inspected.state === 'ready' &&
      /^[a-f0-9]{64}$/.test(inspected.revision) &&
      (await submit.isEnabled()) &&
      !ids.length,
    '当前已接入，原 ID 不在历史三十条首页，真实 H099 核验同目标及版本，显示独立确认',
  )
  const valid = (d) =>
    scoped(d) &&
    d.loadedComplete &&
    !d.loadedIds.includes(id) &&
    d.threads.length === 1 &&
    d.threads[0].id === id &&
    !d.threads[0].attached &&
    d.threads[0].status === 'notLoaded'
  let intercepted = false
  if (retry)
    await page.route(
      (u) => original(u.href),
      async (route) => {
        if (route.request().method() !== 'GET') return route.fallback()
        const result = await route.fetch({ maxRedirects: 0 })
        intercepted = result.ok() && valid(await result.json())
        await route.fulfill({
          status: 503,
          json: { detail: '合成目录暂不可用', code: 'TARGET_READ_UNAVAILABLE' },
        })
      },
      { times: 1 },
    )
  const mark = reads.length
  allow(url, { confirmed: true, expectedRevision: inspected.revision }, 'POST')
  const [released] = await Promise.all([page.waitForResponse(url), activate(submit)])
  const ack = await released.json()
  check(
    'FE8.return.confirmed',
    released.ok() &&
      ack.threadId === id &&
      ack.targetId === target &&
      ack.action === 'plan_release' &&
      ack.operationId === ids[0] &&
      ack.state === 'confirmed' &&
      ids.length === 1,
    '仅显式提交一次 H100，真实确认后由合成宿主立即卸载',
  )
  if (await panel.isVisible()) await activate(button(panel, '关闭工作计划'))
  const list = () => reads.slice(mark).filter(lookup)
  if (retry) {
    await page
      .getByText(/历史目录暂不可用/)
      .first()
      .waitFor({ state: 'attached', timeout: 25000 })
    check(
      'FE8.return.retry',
      intercepted &&
        list().length === 1 &&
        list()[0].status() === 503 &&
        !(await resume.count()) &&
        ids.length === 1,
      '首次精确定位实际有结果，仅浏览器改作目标级 503，暂不开放恢复',
    )
  }
  await resume.waitFor({ timeout: 36000 })
  const lookups = list()
  const found = lookups.at(-1)
  const located = await found?.json()
  const before = reads.slice(retry ? reads.indexOf(lookups[0]) + 1 : mark, reads.indexOf(found))
  const pages = await Promise.all(before.filter((r) => r.ok() && r.url() === active).map((r) => r.json()))
  const unloaded = pages.some(
    (d) => scoped(d) && d.loadedComplete && !d.loadedIds.includes(id) && !d.threads.some((t) => t.id === id),
  )
  const safe =
    lookups.length === (retry ? 2 : 1) &&
    unloaded &&
    !!found &&
    found.ok() &&
    found.request().method() === 'GET' &&
    valid(located) &&
    new URL(found.url()).searchParams.get('archived') === 'false' &&
    (await resume.isEnabled()) &&
    ids.length === 1
  if (retry)
    check(
      'W19-464',
      safe,
      '目标级 503 后下一次完整活动目录才重查原会话，回读同代次可恢复记录，未自动恢复或发送',
    )
  else
    check(
      'W19-463',
      safe,
      '合成原生端立即卸载，完整活动目录确认原 ID 已离开，仅一次按原始 ID 精确定位首页外的未加载记录，未自动恢复',
    )
  const endpoint = path + '/resume'
  const offset = reads.length
  let stop
  allow(
    endpoint,
    () => {
      stop = reads.length
      return {}
    },
    'POST',
  )
  const [restored] = await Promise.all([page.waitForResponse(endpoint), activate(resume)])
  const receipt = await restored.json()
  await input.waitFor()
  const recent = reads.slice(offset, stop)
  const get = async (url) =>
    recent.find((r) => r.url() === url && r.ok() && r.request().method() === 'GET')?.json()
  const env = await get(api + 'targets')
  const pending = await get(base + '/pending')
  const ops = await get(base + '/operations?threadId=' + encodeURIComponent(id))
  check(
    'W19-465',
    env?.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online') &&
      pending &&
      scoped(pending) &&
      pending.complete &&
      ops?.items.some(
        (op) => op.operationId === ids[0] && op.action === 'plan_release' && op.state === 'confirmed',
      ) &&
      restored.ok() &&
      receipt.operationId === ids[1] &&
      receipt.action === 'resume' &&
      receipt.state === 'confirmed' &&
      receipt.threadId === id &&
      receipt.targetId === target &&
      receipt.operationId !== ids[0] &&
      (await input.inputValue()) === draft &&
      ids.length === 2,
    '明确点击后核验设备、待办和原会话操作，唯一 H105 恢复同一 ID，原聊天草稿逐字保留，没有启动任务',
  )
})
