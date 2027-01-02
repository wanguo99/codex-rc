// H108 projection fixture. Routes go to the isolated service without interception.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  login,
  fixture,
  pair,
  check,
  button,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const { select, permit } = readerAccess()
const rust = mode === 'rust'
const query = (r) => new URL(r.url()).searchParams

async function run(page, writes, activate) {
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha history', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = select(base, id)
  const chat = page.locator('.chat .transcript')
  const next = button(chat, '加载更早消息')
  const responses = []
  page.on('response', (r) => {
    if (r.url().startsWith(path) || r.url() === base + '/pending') responses.push(r)
  })
  await activate(row.locator('.thread-row'))
  const short = chat.locator('.message.agent').filter({ hasText: 'Single proposal' })
  const article = chat.locator('.message.agent').filter({ hasText: 'Long proposal' })
  const tools = chat.locator('.tool-item')
  const action = button(chat, '加载完整文本')
  if (rust) {
    await activate(next)
    await action.waitFor()
    await activate(next)
  }
  await chat.getByText('Stored response', { exact: true }).waitFor()
  const records = responses.filter((r) => r.url().startsWith(path + '/transcript?'))
  const parts = await Promise.all(records.map((r) => r.json()))
  const turns = parts.flatMap((p) => p.turns)
  const items = (key) => turns.find((t) => t.id === key)?.items
  const proposal = items('primary')[0],
    large = items('long')[0],
    repeated = items('duplicate')
  const aliases = chat
    .locator('.message.agent')
    .filter({ hasText: /Stored response|Other incompatible form/ })
  const full = 'Long proposal ' + 'point '.repeat(10000) + 'end of long item'
  const read = () => responses.filter((r) => r.url().startsWith(path + '/items/shared?'))
  const expectedType = rust ? 'plan' : 'agentMessage'
  const content = article.locator('.markdown-body p')
  await short.locator('h2').waitFor()
  await content.waitFor()
  check(
    'FE5.plan.scope',
    records.length === (rust ? 3 : 2) &&
      records.every((r) => r.ok() && r.request().headers()['x-rc-device'] === deviceId) &&
      parts.every((p) => p.threadId === id && p.targetId === target.id && p.epoch === parts[0].epoch) &&
      !read().length &&
      proposal.type === expectedType &&
      proposal.id === 'shared' &&
      proposal.startedAtMs === 1000 &&
      proposal.completedAtMs === 2300 &&
      proposal.text === '## Single proposal\n\n**Visible once**',
    '已登录设备只读三轮，核对服务原始方案类型、项目号、时间、原文和连接范围',
  )
  check(
    'W13-043.history',
    (await short.count()) === 1 &&
      (await short.locator('h2').textContent()) === 'Single proposal' &&
      (await short.locator('strong').textContent()) === 'Visible once' &&
      (await button(short, '复制').isVisible()) &&
      !(await tools.filter({ hasText: 'Single proposal' }).count()),
    '普通历史在原轮次和编号下只展示一份 Codex 方案回复，标题、强调和回复按钮都可见',
  )
  check(
    'W13-043.distinct',
    large.id === proposal.id &&
      large.type === expectedType &&
      large.truncatedText &&
      full.startsWith(large.text) &&
      (rust ? large.text.length === 60000 : large.text.length < 30000) &&
      (await article.count()) === 1 &&
      (await content.textContent()) === large.text &&
      !!(await short.getAttribute('data-message-key')) &&
      (await short.getAttribute('data-message-key')) !== (await article.getAttribute('data-message-key')),
    '同编号跨轮次仍为两个不同锚点，长方案先显示服务提供的节选，保留截断状态',
  )
  const incompatible = tools.filter({ hasText: 'Other incompatible form' })
  check(
    'FE5.plan.collision',
    (await aliases.count()) === 1 &&
      (await aliases.locator('p').textContent()) === 'Stored response' &&
      repeated.every((i) => i.id === 'duplicate-id') &&
      repeated.map((i) => i.type).join() === (rust ? 'plan,agentMessage' : 'agentMessage') &&
      (await incompatible.count()) === (rust ? 1 : 0),
    rust
      ? '同轮 ID 冲突时保留服务原始工具项和回复，不生成第二个相同锚点的气泡'
      : '同轮 ID 冲突时服务已保留一条普通回复，页面不补造内容',
  )
  for (const offset of [0, 30000, 60000]) {
    const response = page.waitForResponse((r) => r.url().startsWith(path + '/items/shared?'))
    response.catch(() => undefined)
    await activate(action)
    const r = await response
    const body = await r.json()
    const q = query(r)
    const request = r.request()
    const valid =
      request.method() === 'GET' &&
      request.headers()['x-rc-device'] === deviceId &&
      q.get('turnId') === 'long' &&
      q.get('archived') === 'false' &&
      q.get('field') === 'text' &&
      q.get('offset') === String(offset) &&
      read().length === offset / 30000 + 1
    if (rust) {
      await chat.locator('.content-truncated .error').waitFor()
      check(
        'W13-031.plan.blocked',
        valid &&
          r.status() === 422 &&
          body.code === 'NOT_IMPLEMENTED' &&
          (await content.textContent()) === large.text &&
          (await action.isEnabled()) &&
          (await short.count()) === 1,
        '长方案虽已按回复展示，Rust H094 仍拒绝读取，保留 60000 字符节选和手动入口，其他轮次不受影响',
      )
      break
    }
    if (offset === 60000) await action.waitFor({ state: 'detached' })
    else await chat.locator('.content-truncated button:enabled').waitFor()
    const checkPage = responses.slice(responses.indexOf(r) + 1).find((x) => x.url() === base + '/pending')
    const index = await checkPage.json()
    check(
      offset ? 'W13-033.plan.' + offset : 'W13-031.plan',
      valid &&
        r.ok() &&
        body.text === full.slice(offset, offset + 30000) &&
        body.totalLength === full.length &&
        body.nextOffset === (offset === 60000 ? null : offset + 30000) &&
        (await content.textContent()) === full.slice(0, offset + 30000) &&
        checkPage.ok() &&
        index.targetId === target.id &&
        index.epoch === parts[0].epoch &&
        (await short.count()) === 1,
      '按原方案的轮次和编号续读偏移 ' + offset + '，核对正文、后继偏移和 H070 代次，同编号的其他轮次保持不变',
    )
  }
  check(
    'FE5.plan.readonly',
    writes.every(
      (url) =>
        url === api + 'auth/login' || url === base + '/preferences' || url.startsWith(path + '/reading?'),
    ),
    '未恢复或执行方案，仅使用登录和阅读偏好写入',
  )
}
await pair(() => fixture(narrow, run, permit))
