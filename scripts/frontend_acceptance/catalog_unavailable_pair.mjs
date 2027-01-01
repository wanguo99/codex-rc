// The only permitted operations besides login and reads are two scoped history searches.
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
const rust = mode === 'rust'
const term = 'quartz frost'
const permitted = new Set()
let device
function permit(q) {
  if (q.method() !== 'POST' || !permitted.has(q.url()) || q.headers()['x-rc-device'] !== device) return false
  const body = q.postDataJSON()
  return body.archived === false && body.keywords === true && body.cursor === null && body.query === term
}
async function run(page, writes, activate) {
  const targets = page.waitForResponse(api + 'targets')
  const live = page.waitForResponse((r) => r.url().endsWith('/active-threads'))
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await targets).json()).items[0],
    active = await (await live).json()
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const saved = row('history')
  const id = await saved.getAttribute('data-thread-id'),
    current = await row('current').getAttribute('data-thread-id')
  const thread = (key) => base + '/threads/' + encodeURIComponent(key)
  const models = base + '/models?',
    diag = thread(id) + '/delete-diagnostics?'
  const requests = [],
    responses = []
  page.on('request', (r) => requests.push(r))
  page.on('response', (r) => responses.push(r))
  const hits = (url) => requests.filter((q) => q.url().startsWith(url))
  const scoped = (r) =>
    r.request().method() === 'GET' &&
    r.request().headers()['x-rc-device'] === device &&
    new URL(r.url()).searchParams.get('epoch') === active.epoch
  check(
    'FE4.unavailable.initial',
    target.manageable &&
      target.connectionState === 'online' &&
      active.targetId === target.id &&
      !!active.epoch &&
      active.loadedIds.includes(current) &&
      !!id &&
      !active.loadedIds.includes(id) &&
      writes.length === 1,
    '原设备普通目录一条活跃、一条未加载，具备管理资格',
  )
  const modelResponse = page.waitForResponse((r) => r.url().startsWith(models))
  await activate(button(page, '新建会话'))
  const result = await modelResponse
  const form = page.getByRole('dialog', { name: '新建会话', exact: true })
  await form.getByText(/模型列表不可用，将沿用设备默认设置/).waitFor()
  await page.waitForLoadState('networkidle')
  const modelState = await result.json()
  const unavailable = (r) =>
    rust ? r.ok() && r.headers()['x-rc-stub'] === 'true' : r.status() === 503 && !r.headers()['x-rc-stub']
  check(
    'W10-021',
    scoped(result) &&
      unavailable(result) &&
      (!rust || (modelState.available === false && !modelState.items.length)) &&
      hits(models).length === 1 &&
      (await button(form, '重试').isEnabled()) &&
      (await button(form, '工作目录').isEnabled()) &&
      (await button(form, '创建会话').isDisabled()) &&
      !(await form.getByLabel('初始模型', { exact: true }).count()) &&
      writes.length === 1,
    rust
      ? '模型目录占位，提示沿用默认，目录和手动重试可用，未循环读取或创建'
      : '原生 model/list 失败，H065 返回 503，提示沿用默认，目录和手动重试可用，未循环读取或创建',
  )
  await activate(button(form, '关闭新建会话'))
  await form.waitFor({ state: 'detached' })
  await activate(saved.locator('.row-more'))
  await activate(saved.locator('.quick-delete'))
  const dialog = page.getByRole('dialog', { name: '永久删除会话', exact: true })
  const retry = button(dialog, '复查占用')
  const failure = dialog.getByRole('alert').filter({ hasText: '检查失败，请核对连接和服务版本后复查。' })
  async function inspect(name) {
    const response = page.waitForResponse((r) => r.url().startsWith(diag))
    await activate(button(dialog, name))
    const r = await response
    if (!scoped(r) || new URL(r.url()).searchParams.get('archived') !== 'false') throw Error()
    return r
  }
  const first = await inspect('检查占用')
  await failure.waitFor()
  const safe = async () =>
    !(await button(dialog, '确认删除').count()) &&
    !(await dialog.getByRole('checkbox').count()) &&
    (await retry.isEnabled())
  const blocked = unavailable(first) && hits(diag).length === 1 && (await safe())
  const second = await inspect('复查占用')
  const body = await second.json()
  if (rust) await failure.waitFor()
  else await dialog.getByText(/未发现占用/).waitFor()
  check(
    'W10-107',
    blocked &&
      hits(diag).length === 2 &&
      writes.length === 1 &&
      second.ok() &&
      first.url() === second.url() &&
      body.threadId === id &&
      body.targetId === target.id &&
      body.epoch === active.epoch &&
      (rust
        ? unavailable(second) && body.activeReferenceCount === null && (await safe())
        : !second.headers()['x-rc-stub'] &&
          body.activeReferenceCount === 0 &&
          body.items.length === 0 &&
          (await button(dialog, '确认删除').isEnabled()) &&
          !(await failure.count())),
    rust
      ? 'H087 检查及复查均占位，禁止确认与选择，继续保留复查'
      : '普通历史诊断的原生范围核验失败，H087 返回 503，禁止确认与选择，人工复查同一作用域后恢复，无删除',
  )
  await activate(button(dialog, '取消'))
  await dialog.waitFor({ state: 'detached' })
  await page.waitForLoadState('networkidle')
  if (!narrow) return
  const input = page.getByRole('textbox', { name: '搜索会话', exact: true })
  const endpoint = (key) => thread(key) + '/history-search'
  permitted.add(endpoint(id))
  permitted.add(endpoint(current))
  const query = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && !!new URL(r.url()).searchParams.get('search'),
  )
  await input.fill(term)
  await input.press('Enter')
  const search = await query
  const searchButton = button(page, '搜索历史消息')
  await searchButton.waitFor()
  const before = responses.length
  if (writes.length !== 1) throw Error()
  await activate(searchButton)
  await page.getByText('已查 2 个会话 · 部分内容未能检查', { exact: true }).waitFor()
  const after = responses.slice(before)
  const scans = after.filter((r) => permitted.has(r.url()))
  const [a, b] = scans
  const pending = after.slice(after.indexOf(b) + 1).find((r) => r.url() === base + '/pending')
  const result2 = await b.json()
  const ok = async () => {
    if (rust)
      return (
        unavailable(b) &&
        !result2.matches.length &&
        !pending &&
        !(await page.locator('.thread-list .thread-entry').count())
      )
    const queue = await pending?.json()
    const match = b.url() === endpoint(id) ? saved : row('current')
    return (
      b.ok() &&
      !b.headers()['x-rc-stub'] &&
      result2.matches.length === 1 &&
      result2.matches[0].excerpt === 'quartz frost result' &&
      pending.ok() &&
      queue.complete &&
      queue.targetId === target.id &&
      queue.epoch === active.epoch &&
      (await page.locator('.thread-list .thread-entry').count()) === 1 &&
      (await match.locator('.thread-preview').innerText()) === '消息：quartz frost result'
    )
  }
  check(
    'W09-040',
    search.ok() &&
      scans.length === 2 &&
      a.url() !== b.url() &&
      scans.every((r) => permit(r.request())) &&
      unavailable(a) &&
      (await ok()) &&
      writes.length === 3 &&
      !(await button(page, '继续搜索').count()),
    rust
      ? '手机端手动检索两行，H090 均占位，标记部分检查，不展示摘要或续查'
      : '手机端第一行 H090 原生检索失败返回 503，继续第二行，H070 核验后仅显示该行实际命中，保留部分检查标记',
  )
}
await pair(() => fixture(narrow, run, permit))
