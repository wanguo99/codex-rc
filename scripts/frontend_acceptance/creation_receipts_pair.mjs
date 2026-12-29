// The server receives the exact UI requests over loopback HTTPS. Only the
// second response is lost in delivery. Naming and settings are never sent.
import {
  api,
  mode,
  narrow,
  origin,
  password,
  login,
  button,
  check,
  fixture,
  pair,
} from './registry_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
let device, create, epoch
const permit = (q) => {
  if (q.url() !== create || q.method() !== 'POST' || q.headers()['x-rc-device'] !== device) return false
  const b = q.postDataJSON()
  return b.connectionEpoch === epoch && !!b.operationId && b.cwd === '/workspace' && !b.directoryToken
}
const query = (r) => new URL(r.url()).searchParams
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const selections = []
  page.on('websocket', (socket) =>
    socket.on('framesent', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'transcript.subscribe') selections.push(frame.scope)
    }),
  )
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  create = base + '/threads'
  const dirs = base + '/directories',
    index = base + '/operations',
    history = base + '/operation-history?'
  const requests = [],
    responses = []
  page.on('request', (q) => {
    if (q.url().startsWith(base) || q.url() === api + 'targets') requests.push(q)
  })
  page.on('response', (r) => {
    if (r.url().startsWith(base) || r.url() === api + 'targets') responses.push(r)
  })
  const sent = () => requests.filter((q) => q.method() !== 'GET')
  const prior = async (mark, post) => {
    const range = requests.slice(mark, requests.indexOf(post))
    const seen = [api + 'targets', base + '/pending', index].map((url) => range.find((q) => q.url() === url))
    const replies = seen.map((q) => responses.find((r) => r.request() === q))
    return (
      seen.every(
        (q, i) =>
          q?.method() === 'GET' &&
          q.headers()['x-rc-device'] === device &&
          replies[i]?.ok() &&
          (!i || range.indexOf(q) > range.indexOf(seen[i - 1])),
      ) &&
      (await replies[0].json()).items.some((t) => t.id === target.id && t.manageable) &&
      (await replies[1].json()).epoch === epoch &&
      Array.isArray((await replies[2].json()).items)
    )
  }
  const open = button(page, '新建会话')
  await page.getByText('alpha current', { exact: true }).first().waitFor()
  await activate(open)
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const control = (name) => button(dialog, name)
  const recent = page.waitForResponse(dirs)
  await activate(control('工作目录'))
  const data = await (await recent).json()
  epoch = data.epoch
  await activate(dialog.getByRole('radio', { name: /workspace/ }))
  await activate(control('选择此目录'))
  const submit = control('创建会话')
  const name = dialog.getByLabel('会话名（可选）')
  await name.fill('First selection')
  const before = requests.length
  const classify = page.waitForResponse((r) => r.url() === create && r.request().method() === 'POST')
  classify.catch(() => undefined)
  await activate(submit)
  const denied = await classify,
    invalid = await denied.json()
  const warning = dialog.getByRole('alert')
  await warning.waitFor()
  const rejected = denied.request().postDataJSON().operationId
  check(
    'W10-029',
    (await prior(before, denied.request())) &&
      (rust
        ? denied.status() === 409 && invalid.phase === 'before_dispatch' && invalid.code === 'STALE_SCOPE'
        : denied.ok() && invalid.state === 'rejected') &&
      !!(await warning.innerText()).trim() &&
      (await submit.isEnabled()) &&
      (await name.inputValue()) === 'First selection' &&
      (await control('工作目录').innerText()).includes('/workspace') &&
      sent().length === 1,
    '真实目录候选在原生元数据核验时被判为链接，创建被拒，保留路径、名称和错误，可重新操作',
  )
  const historyRes = page.waitForResponse((r) => r.url().startsWith(history))
  historyRes.catch(() => undefined)
  await activate(control('查看操作记录'))
  const result = await historyRes
  const historyPage = await result.json()
  const records = page.getByRole('dialog', { name: '操作记录', exact: true })
  await records.waitFor()
  const item = records.locator('.operation-history-item').filter({ hasText: rejected })
  if (rust) await records.getByText('暂无操作记录。', { exact: true }).waitFor()
  else await item.waitFor()
  check(
    'W10-040',
    result.ok() &&
      result.request().headers()['x-rc-device'] === device &&
      !query(result).has('threadId') &&
      (rust
        ? historyPage.items.length === 0 && !(await item.count())
        : historyPage.items.some(
            (i) => i.action === 'create' && i.operationId === rejected && i.state === 'rejected',
          ) && (await item.count()) === 1) &&
      sent().length === 1,
    '从错误后的设备入口独立查询操作记录，不限定会话。' +
      (rust
        ? 'Rust 派发前即拒绝，记录为空'
        : (mode === 'rust' ? 'Rust' : 'Python') + ' 只列出同一原始编号的已拒绝操作'),
  )
  await activate(button(records, '关闭操作记录'))
  await activate(open)
  await activate(control('工作目录'))
  await activate(dialog.getByRole('radio', { name: /workspace/ }))
  await activate(control('选择此目录'))
  await name.fill('Do not replay')
  if (!rust) await dialog.getByLabel('初始模型', { exact: true }).selectOption('planning-sample')
  const start = requests.length
  let receipt, post
  await page.route(
    create,
    async (route) => {
      if (!permit(route.request())) return route.fallback()
      post = route.request()
      const r = await route.fetch({ maxRedirects: 0 })
      receipt = { ok: r.ok(), data: await r.json() }
      await route.abort('failed')
    },
    { times: 1 },
  )
  // Delay only the first background exact lookup. The manual reconciliation
  // below is free to use the authenticated index or fetch a second lookup.
  const exact = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route(
    (url) => url.href.startsWith(index + '/'),
    async (route) => {
      if (route.request().method() !== 'GET') return route.fallback()
      const r = await route.fetch({ maxRedirects: 0 })
      exact.resolve(r)
      await release.promise
      await route.fulfill({ response: r })
    },
    { times: 1 },
  )
  await activate(submit)
  const unresolved = dialog.getByText('操作结果待核对', { exact: true })
  await unresolved.waitFor()
  const op = post.postDataJSON().operationId
  const reviewed = await Promise.race([
    exact.promise,
    wait(9000, undefined, { ref: false }).then(() => {
      throw Error('No automatic receipt read')
    }),
  ])
  const record = await reviewed.json()
  check(
    'W11-050',
    receipt.ok &&
      receipt.data.state === 'confirmed' &&
      !!receipt.data.threadId &&
      op !== rejected &&
      (await prior(start, post)) &&
      post.postDataJSON().cwd === '/workspace' &&
      !post.postDataJSON().directoryToken &&
      (await submit.isDisabled()) &&
      sent().length === 2,
    '用户再次选用常用目录，独立新操作号按设备、权限、历史操作复查。SSH 先核当前账号和原路径，元数据核验通过后仅创建一次空白会话',
  )
  check(
    'W10-039.pending',
    reviewed.ok() &&
      reviewed.url() === index + '/' + op &&
      record.operationId === op &&
      record.action === 'create' &&
      record.state === 'confirmed' &&
      record.threadId === receipt.data.threadId &&
      (await submit.isDisabled()) &&
      (await unresolved.isVisible()),
    '丢失成功回包后自动追查使用原始操作编号，真实确认仍在途时禁止重复创建',
  )
  const review = control('核对新建操作')
  await dialog.getByText(op, { exact: true }).waitFor()
  const refresh = page.waitForResponse(index)
  refresh.catch(() => undefined)
  const created = receipt.data.threadId
  const opening = page.waitForResponse((r) =>
    r.url().startsWith(create + '/' + encodeURIComponent(created) + '/transcript?'),
  )
  opening.catch(() => undefined)
  await activate(review)
  const reread = await refresh
  const matches = (await reread.json()).items.filter((i) => i.operationId === op)
  const heading = page.getByRole('heading', { name: 'Recovered blank', exact: true })
  await heading.waitFor()
  const transcript = await opening
  const resultPage = await transcript.json()
  check(
    narrow ? 'W10-192' : 'W10-038',
    reread.ok() &&
      matches.length === 1 &&
      matches[0].state === 'confirmed' &&
      matches[0].action === 'create' &&
      transcript.ok() &&
      resultPage.threadId === created &&
      resultPage.targetId === target.id &&
      resultPage.epoch === epoch &&
      !resultPage.turns.length &&
      sent().length === 2,
    '手动核对以原操作号匹配该设备的创建回执，确认后打开同一空白会话',
  )
  release.resolve()
  await wait(350)
  check(
    'W10-039',
    (await heading.isVisible()) &&
      selections.length > 0 &&
      selections.every((s) => s.target === target.id && s.threadId === created && s.epoch === epoch) &&
      sent().length === 2 &&
      sent().every(permit) &&
      !requests.some((q) => q.url().endsWith('/rename') || q.url().endsWith('/settings')),
    '延后确认保持原会话，未补发此前输入的名称、设置或创建',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
