import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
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

function prepare(targets) {
  const send = window.fetch
  const { inject, id } = history.state?.testLocator ?? {}
  // Only the login document has no saved locator. A late initial map can
  // otherwise trigger a catch-up refresh while we inspect the second page.
  const versions = !id && !history.state?.codexRcOpenSession && Promise.withResolvers()
  if (versions) {
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(W, args) {
        const ws = new W(...args)
        ws.addEventListener('message', (e) => {
          const frame = JSON.parse(e.data)
          if (frame.type === 'targets.changed' && frame.schemaVersion === 2) versions.resolve()
        })
        return ws
      },
    })
  }
  window.denials = []
  window.fetch = function (input, init) {
    const url = new URL(input, location.href)
    if (versions && url.href === targets) return versions.promise.then(() => send(input, init))
    const exact = url.pathname.endsWith('/threads') && url.searchParams.get('search') === id
    const reply = send(input, init)
    if (!exact || !inject) return reply
    return reply.then(async (r) => {
      if (!r.ok) return r
      await r.arrayBuffer()
      window.denials.push(inject)
      return Response.json({ detail: 'Synthetic locator refusal' }, { status: inject })
    })
  }
}
const field = (resp, key) => new URL(resp.url()).searchParams.get(key)
const saved = (page) => page.evaluate(() => history.state?.codexRcOpenSession)
const frame = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
async function run(page, writes, activate) {
  await page.addInitScript(prepare, api + 'targets')
  await page.goto(origin)
  const loaded = page.waitForResponse(api + 'targets')
  const { deviceId } = await login(page, 'admin', password, activate)
  const [target] = (await (await loaded).json()).items
  const root = api + 'targets/' + encodeURIComponent(target.id)
  const catalog = root + '/threads?'
  const path = (id) => root + '/threads/' + encodeURIComponent(id)
  const terminal = (r, id, name, archive = false) =>
    r.url().startsWith(path(id) + '/' + name + '?') && field(r, 'archived') === String(archive)
  const row = (name) => page.locator('.thread-entry').filter({ has: page.getByText(name, { exact: true }) })
  const history = page.getByRole('button', { name: /加载更多会话.*alpha/ })
  const heading = page.locator('.chat-heading h2')
  const next = page.waitForResponse((r) => r.url().startsWith(catalog) && field(r, 'cursor'))
  await activate(history)
  const second = await next
  const cold = row('alpha second')
  const id = await cold.getAttribute('data-thread-id')
  assert.ok(id && second.ok() && (await second.json()).threads.some((t) => t.id === id && !t.attached))
  const enter = async (row, id, archive = false) => {
    const [answer] = await Promise.all([
      page.waitForResponse((r) => terminal(r, id, 'transcript', archive)),
      activate(row.locator('.thread-row')),
    ])
    assert.ok(answer.ok())
    await page.waitForFunction((id) => history.state?.codexRcOpenSession?.threadId === id, id)
    return saved(page)
  }
  const remembered = await enter(cold, id)
  await button(page, '恢复会话').waitFor()
  assert.ok(remembered.target === target.id && !remembered.archived)
  const requests = []
  page.on('request', (r) => {
    if (r.method() === 'GET' && r.url().startsWith(root + '/')) requests.push(r)
  })
  const again = async (id, inject = 0) => {
    await page.evaluate(
      ({ remembered, id, inject }) => {
        history.replaceState(
          {
            ...history.state,
            codexRcOpenSession: { ...remembered, threadId: id },
            testLocator: { id, inject },
          },
          '',
        )
      },
      { remembered, id, inject },
    )
    requests.length = 0
    const exact = page.waitForResponse(
      (r) => r.url().startsWith(catalog) && field(r, 'search') === id && field(r, 'archived') === 'false',
    )
    await page.reload()
    const answer = await exact
    assert.ok(answer.ok() && (await answer.request().headerValue('x-rc-device')) === deviceId)
    return answer.json()
  }
  const position = (id, archive = false) =>
    Promise.all(
      ['transcript', 'reading'].map((key) => page.waitForResponse((r) => terminal(r, id, key, archive))),
    )
  const reads = position(id)
  const actual = await again(id)
  const [r, mark] = await reads
  await button(page, '恢复会话').waitFor()
  check(
    'W07-075',
    actual.threads.length === 1 &&
      actual.threads[0].id === id &&
      !actual.threads[0].attached &&
      (await saved(page)).threadId === id &&
      (await heading.textContent()) === 'alpha second' &&
      r.ok() &&
      mark.ok() &&
      (await r.json()).epoch === remembered.epoch &&
      field(mark, 'epoch') === remembered.epoch,
    '从第二页打开冷会话后刷新。真实 H080 携原始会话号与普通范围复核，H108 和 H102 同代次，只读并保留明确恢复按钮',
  )
  for (const [status, key] of [
    [400, 'W07-100'],
    [403, 'W07-098'],
    [404, 'W07-099'],
  ]) {
    const real = await again(id, status)
    await page.waitForFunction(() => window.denials.length > 0)
    await row('alpha current').waitFor()
    if (status !== 400) await page.waitForFunction(() => !history.state?.codexRcOpenSession)
    await frame(page)
    const state = await saved(page)
    check(
      key,
      real.threads.some((t) => t.id === id) &&
        (await page.evaluate(() => window.denials.join())) === String(status) &&
        (status === 400 ? state?.threadId === id : !state) &&
        (await heading.textContent()) === 'Codex RC' &&
        !requests.some((r) => terminal(r, id, 'reading') || terminal(r, id, 'transcript')),
      '仅在交付时将真实 H080 200 改成 ' +
        status +
        '，未选中聊天，未读历史。' +
        (status === 400 ? '保留页面定位。仅验证普通错误，不覆盖 401' : '清除页面定位。未变更真实权限'),
    )
  }
  const missing = randomUUID()
  const none = await again(missing)
  await page.waitForFunction(() => !history.state?.codexRcOpenSession)
  check(
    'W07-082',
    !none.threads.length &&
      (await heading.textContent()) === 'Codex RC' &&
      !requests.some((r) => terminal(r, missing, 'reading') || terminal(r, missing, 'transcript')),
    '把已确认的本页定位替换为已不存在的合成会话号。H080 真实返回空集合，清除定位且不读其历史',
  )
  await page.getByRole('combobox', { name: '筛选类型', exact: true }).selectOption('status')
  const filter = page.getByRole('combobox', { name: '筛选值', exact: true })
  const [archived] = await Promise.all([
    page.waitForResponse((r) => r.url().startsWith(catalog) && field(r, 'archived') === 'true'),
    filter.selectOption('archived'),
  ])
  if (mode === 'rust') {
    check(
      'W07-076.blocked',
      archived.status() === 422 &&
        (await archived.headerValue('x-rc-stub')) === 'true' &&
        !(await row('alpha archived').count()) &&
        !(await saved(page)),
      'Rust H080 归档目录 422 占位，无法建立归档定位，未显示归档会话或记录定位',
    )
  } else {
    const old = row('alpha archived')
    const archivedId = await old.getAttribute('data-thread-id')
    const original = await enter(old, archivedId, true)
    requests.length = 0
    const after = position(archivedId, true)
    const [restored] = await Promise.all([
      page.waitForResponse((r) => r.url().startsWith(catalog) && field(r, 'archived') === 'true'),
      page.reload(),
    ])
    const [body, read] = await after
    await heading.filter({ hasText: 'alpha archived' }).waitFor()
    const slot = await saved(page)
    check(
      'W07-076',
      original.archived &&
        slot.archived &&
        slot.threadId === archivedId &&
        slot.epoch === original.epoch &&
        restored.ok() &&
        body.ok() &&
        read.ok() &&
        (await filter.inputValue()) === 'archived' &&
        !requests.some((r) => r.url().includes('/active-threads')) &&
        !(await button(page, '恢复会话').count()),
      '明确进入归档并选择未加载行。刷新按原代次和归档范围读 H080、H108、H102，跳过活跃列表，只读且没有恢复按钮',
    )
  }
  assert.ok(!writes.some((u) => u.startsWith(root + '/')))
}
await pair(() => fixture(narrow, run))
