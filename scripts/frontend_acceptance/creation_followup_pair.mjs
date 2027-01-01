// Real blank creations in a disposable SSH target. The first catalog and
// control deliveries are paused, then the final rename reply is lost.
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  narrow,
  mode,
  origin,
  password,
  login,
  button,
  check,
  fixture,
  pair,
} from './registry_fixture.mjs'
let create, device, epoch, path, desiredName, desiredModel
const permit = (q) => {
  if (q.headers()['x-rc-device'] !== device) return false
  const body = q.postDataJSON()
  if (body.connectionEpoch !== epoch || !body.operationId) return false
  if (q.url() === create) return q.method() === 'POST' && body.cwd === '/workspace' && !body.directoryToken
  if (q.url() === path + '/rename')
    return q.method() === 'POST' && !!desiredName && body.name === desiredName && body.archived === false
  return (
    q.url() === path + '/settings' &&
    q.method() === 'PATCH' &&
    !!desiredModel &&
    body.model === desiredModel &&
    Object.keys(body).every((k) => ['operationId', 'connectionEpoch', 'model', 'effort'].includes(k))
  )
}
async function until(fn) {
  const start = performance.now()
  while (performance.now() - start < 8500) {
    if (await fn()) return
    await wait(35)
  }
  throw Error('Expected independent request did not arrive')
}
async function run(page, _writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const selections = [],
    requests = [],
    responses = []
  page.on('websocket', (socket) =>
    socket.on('framesent', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.subscribe') selections.push(f.scope)
    }),
  )
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  create = base + '/threads'
  const records = base + '/operations'
  const models = base + '/models?'
  const dirs = base + '/directories'
  const targets = api + 'targets',
    pending = base + '/pending'
  page.on('request', (q) => {
    if (q.url().startsWith(base) || q.url() === targets) requests.push(q)
  })
  page.on('response', (r) => {
    if (r.url().startsWith(base) || r.url() === targets) responses.push(r)
  })
  const reply = (q) => responses.find((r) => r.request() === q)
  const mutations = () => requests.filter((q) => q.method() !== 'GET')
  const created = () => mutations().filter((q) => q.url() === create)
  const named = () => mutations().filter((q) => q.url() === path + '/rename')
  const applied = () => mutations().filter((q) => q.url() === path + '/settings')
  const gate = Promise.withResolvers()
  const held = []
  let waiting = true
  const intercept = async (route) => {
    const q = route.request()
    if (!waiting || q.method() !== 'GET') return route.fallback()
    held.push(q)
    await gate.promise
    await route.fallback()
  }
  const catalog = (u) => u.href.startsWith(create + '?') || u.href === base + '/active-threads'
  const blocked = (u) => catalog(u) || (u.href.startsWith(create + '/') && u.href.endsWith('/control'))
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const name = dialog.getByLabel('会话名（可选）')
  const model = dialog.getByLabel('初始模型', { exact: true }),
    effort = dialog.getByLabel('推理强度', { exact: true })
  const submit = button(dialog, '创建会话')
  const heading = (label) => page.getByRole('heading', { name: label, exact: true })
  const back = button(page, '返回会话列表')
  const failures = page.locator('.reader-lifecycle').getByRole('alert')
  const live = () => selections.at(-1)
  const sameScope = (id) => live()?.threadId === id && live()?.target === target.id && live()?.epoch === epoch
  const latest = async (q) => {
    const recorded = await reply(q).json()
    return (
      reply(q).ok() &&
      q.headers()['x-rc-device'] === device &&
      recorded.targetId === target.id &&
      recorded.epoch === epoch
    )
  }
  const index = (id) => records + '?threadId=' + encodeURIComponent(id)
  let opened
  await page.getByText('alpha current', { exact: true }).first().waitFor()
  await page.route(create, async (route) => {
    if (!permit(route.request())) return route.fallback()
    const res = await route.fetch({ maxRedirects: 0 })
    const data = await res.json()
    if (!res.ok() || data.state !== 'confirmed' || !data.threadId)
      throw Error('Blank creation was not confirmed')
    opened = data.threadId
    path = create + '/' + encodeURIComponent(opened)
    await route.fulfill({ response: res })
  })
  async function start(title, selection) {
    desiredName = title
    desiredModel = rust ? '' : selection
    const n = created().length
    if (n && narrow) await activate(back)
    const chooser = page.waitForResponse((r) => r.url().startsWith(models))
    chooser.catch(() => undefined)
    await activate(button(page, '新建会话'))
    const current = await chooser
    const data = await current.json()
    const recent = page.waitForResponse(dirs)
    recent.catch(() => undefined)
    await activate(button(dialog, '工作目录'))
    const catalog = await (await recent).json()
    epoch ??= catalog.epoch
    if (
      epoch !== catalog.epoch ||
      catalog.targetId !== target.id ||
      new URL(current.url()).searchParams.get('epoch') !== epoch
    )
      throw Error()
    await activate(dialog.getByRole('radio', { name: /workspace/ }).first())
    await activate(button(dialog, '选择此目录'))
    if (title) await name.fill('  ' + title + '  ')
    if (rust) {
      await dialog.getByText(/模型列表不可用，将沿用设备默认设置/).waitFor()
      if (
        data.available ||
        data.items.length ||
        current.headers()['x-rc-stub'] !== 'true' ||
        (await model.count())
      )
        throw Error('Expected unavailable model response')
    }
    if (desiredModel) {
      if (!data.available || !data.items.some((m) => m.model === desiredModel)) throw Error()
      await model.selectOption(desiredModel)
      if (desiredModel === 'current-choice') await effort.selectOption('medium')
    }
    if (!n) await page.route(blocked, intercept)
    const successful = page.waitForResponse((r) => r.url() === create && r.request().method() === 'POST')
    successful.catch(() => undefined)
    await activate(submit)
    const result = await successful
    const receipt = await result.json()
    const q = result.request()
    if (
      !result.ok() ||
      !permit(q) ||
      created().length !== n + 1 ||
      receipt.threadId !== opened ||
      receipt.operationId !== q.postDataJSON().operationId
    )
      throw Error()
    await dialog.waitFor({ state: 'detached' })
    return { id: opened, req: q, op: receipt.operationId }
  }
  const first = await start('Accepted title', 'current-choice')
  const history = () => requests.find((q) => q.url().startsWith(path + '/transcript?'))
  await until(() => sameScope(first.id) && reply(history())?.ok())
  const initialPage = await reply(history()).json()
  await until(() => held.some((q) => catalog(new URL(q.url()))))
  await until(() => requests.some((q) => q.url().startsWith(path + '/reading?')))
  const reading = requests.find((q) => q.url().startsWith(path + '/reading?'))
  const key = new URL(reading.url()).searchParams
  await until(() => reply(reading) && held.some((q) => q.url() === path + '/control'))
  const bookmark = await reply(reading).json()
  check(
    'W10-030',
    (await latest(history())) &&
      initialPage.threadId === first.id &&
      !initialPage.turns.length &&
      sameScope(first.id) &&
      !held.some((q) => reply(q)) &&
      reading.method() === 'GET' &&
      reading.headers()['x-rc-device'] === device &&
      reply(reading).ok() &&
      key.get('epoch') === epoch &&
      !!key.get('scope') &&
      key.get('archived') === 'false' &&
      bookmark.revision === 0 &&
      bookmark.mark === null &&
      !(await page.locator('.thread-entry[data-thread-id="' + first.id + '"]').count()) &&
      (await page.locator('.chat .transcript').isVisible()),
    '新建返回原始编号，目录与控制响应仍在等待时已出现空白正文、同目标代次首屏和同号正文订阅，未启动新轮次',
  )
  waiting = false
  gate.resolve()
  const authorized = async (q, prior) => {
    const range = requests.slice(requests.indexOf(prior) + 1, requests.indexOf(q))
    const search = (u) => range.find((k) => k.url() === u && reply(k)?.ok())
    const allowed = search(targets),
      ops = search(index(first.id))
    if (
      !allowed ||
      !ops ||
      allowed.headers()['x-rc-device'] !== device ||
      ops.headers()['x-rc-device'] !== device
    )
      return false
    const peers = await reply(allowed).json()
    return (
      peers.items.some((t) => t.id === target.id && t.manageable) &&
      Array.isArray((await reply(ops).json()).items)
    )
  }
  await until(() => reply(named()[0]))
  const rename = named()[0],
    r = reply(rename)
  const namedData = await r.json()
  const fresh = requests
    .slice(requests.indexOf(first.req) + 1, requests.indexOf(rename))
    .find((q) => q.url() === pending && reply(q)?.ok())
  check(
    'W10-032' + (rust ? '.blocked' : ''),
    named().length === 1 &&
      permit(rename) &&
      rename.postDataJSON().operationId !== first.op &&
      (await authorized(rename, first.req)) &&
      !!fresh &&
      (await latest(fresh)) &&
      (rust
        ? r.status() === 422 && namedData.phase === 'before_dispatch' && namedData.code === 'NOT_IMPLEMENTED'
        : r.ok() && namedData.state === 'confirmed' && namedData.threadId === first.id),
    '明确输入标题后先创建，再按新编号复查设备、待办和操作，独立操作号命名。' +
      (rust ? 'Rust H104 422，未派发' : (mode === 'rust' ? 'Rust' : 'Python') + ' 仅命名一次'),
  )
  if (rust) {
    await failures.waitFor()
    check(
      'W10-033',
      sameScope(first.id) &&
        created().length === 1 &&
        mutations().length === 2 &&
        !(await heading('Accepted title').count()) &&
        (await failures.innerText()).includes('会话已创建，名称未设置。可从会话菜单重新命名。'),
      'Rust 拒绝命名时保留已创建会话，引导菜单重命名，未重复创建',
    )
    return
  }
  await until(() => reply(applied()[0]))
  const setting = applied()[0],
    changed = await reply(setting).json()
  const sent = setting.postDataJSON()
  const control = requests
    .slice(requests.indexOf(rename) + 1, requests.indexOf(setting))
    .find((q) => q.url() === path + '/control' && reply(q)?.ok())
  await heading('Accepted title').waitFor()
  check(
    'W10-035',
    sameScope(first.id) &&
      created().length === 1 &&
      applied().length === 1 &&
      permit(setting) &&
      sent.effort === 'medium' &&
      sent.operationId !== first.op &&
      sent.operationId !== rename.postDataJSON().operationId &&
      (await authorized(setting, rename)) &&
      !!control &&
      (await latest(control)) &&
      (await reply(control).json()).thread.id === first.id &&
      reply(setting).ok() &&
      changed.state === 'confirmed' &&
      changed.action === 'settings' &&
      changed.threadId === first.id &&
      changed.operationId === sent.operationId &&
      !(await failures.count()),
    '命名后独立复查新会话控制、设备权限与回执，仅发送已选模型和推理强度，未修改权限，唯一设置回执已确认',
  )
  const second = await start('', 'unavailable-choice')
  await until(() => reply(applied()[0]))
  await heading('Blank 2').waitFor()
  await failures.waitFor()
  const rejected = await reply(applied()[0]).json()
  check(
    'W10-036',
    sameScope(second.id) &&
      created().length === 2 &&
      applied().length === 1 &&
      !named().length &&
      rejected.state === 'unknown' &&
      rejected.action === 'settings' &&
      rejected.threadId === second.id &&
      rejected.operationId === applied()[0].postDataJSON().operationId &&
      rejected.operationId !== second.op &&
      (await failures.innerText()).includes('会话已创建，模型设置未确认。请在会话内核对，勿重复创建。'),
    '设置已派发后原生报错，服务将结果标为未知，保留刚创建的空白会话与核对提示，未命名或重发创建',
  )
  const third = await start('Refused title', '')
  await until(() => reply(named()[0]))
  await failures.waitFor()
  await heading('Blank 3').waitFor()
  const failed = await reply(named()[0]).json()
  check(
    'W10-033',
    sameScope(third.id) &&
      created().length === 3 &&
      named().length === 1 &&
      !applied().length &&
      failed.state === 'rejected' &&
      failed.action === 'rename' &&
      failed.threadId === third.id &&
      failed.operationId === named()[0].postDataJSON().operationId &&
      failed.operationId !== third.op &&
      (await failures.innerText()).includes('会话已创建，名称未设置。可从会话菜单重新命名。'),
    '命名前原生目录复查被拒，仍在同一空白会话，引导菜单重命名，未重建',
  )
  let lost
  const release = Promise.withResolvers()
  const interceptName = async (route) => {
    if (!permit(route.request())) return route.fallback()
    const res = await route.fetch({ maxRedirects: 0 })
    lost = { reply: res, data: await res.json(), op: route.request().postDataJSON().operationId }
    await route.abort('failed')
  }
  await page.route((u) => u.href.startsWith(create + '/') && u.href.endsWith('/rename'), interceptName)
  await page.route(
    (u) => u.href.startsWith(records + '/'),
    async (route) => {
      if (route.request().method() !== 'GET' || route.request().url() !== records + '/' + lost?.op)
        return route.fallback()
      const real = await route.fetch({ maxRedirects: 0 })
      await release.promise
      await route.fulfill({ response: real })
    },
    { times: 1 },
  )
  const fourth = await start('Delayed title', '')
  const inspect = button(page, '核对命名操作')
  await failures.waitFor()
  await inspect.waitFor()
  await until(() => sameScope(fourth.id))
  check(
    'W10-034',
    lost.reply.ok() &&
      lost.data.state === 'confirmed' &&
      lost.data.threadId === fourth.id &&
      lost.op === lost.data.operationId &&
      lost.op !== fourth.op &&
      named().length === 1 &&
      created().length === 4 &&
      (await failures.innerText()).includes('会话已创建，名称待核对。请点击「核对命名操作」。') &&
      (await page.locator('.receipt-id').filter({ hasText: lost.op }).count()) === 1,
    '丢弃已成功的独立命名回包，新建会话保留，显示原操作号和核对入口，未重复命名或创建',
  )
  const reviewed = page.waitForResponse(index(fourth.id))
  reviewed.catch(() => undefined)
  await activate(inspect)
  const rr = await reviewed
  const seen = (await rr.json()).items.filter((x) => x.operationId === lost.op)
  await inspect.waitFor({ state: 'detached' })
  await heading('Delayed title').waitFor()
  release.resolve()
  check(
    'W10-047',
    rr.ok() &&
      seen.length === 1 &&
      seen[0].state === 'confirmed' &&
      seen[0].threadId === fourth.id &&
      seen[0].action === 'rename' &&
      sameScope(fourth.id) &&
      created().length === 4 &&
      named().length === 1 &&
      mutations().length === 9 &&
      new Set(mutations().map((q) => q.postDataJSON().operationId)).size === 9 &&
      !(await failures.count()),
    '按同一会话的操作目录手动核对原命名编号，确认后解除待核对并展示已保存标题，未重发原请求',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
