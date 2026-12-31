import assert from 'node:assert/strict'
import {
  api,
  button,
  field,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
import { details, dialog, exact, scope } from './task_fixture_pair.mjs'
import { signal } from './plan_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const entry = process.env.RC_GOAL_SCOPE
const summary = process.env.RC_GOAL_SUMMARY === '1'
const index = api + 'targets'
const readers = [readerAccess(), readerAccess()]
const chatDraft = '原目标的合成消息草稿'
const edit = '原目标的合成方案编辑'
const saved = '之前编辑的目标草稿'
const gone = (l) => l.waitFor({ state: 'detached' })

// Overlay H045 only when consumed. The historical case isolates one field.
// The summary control follows TargetView and target_views for a read-only grant.
function watchDirectory({ url, alpha, beta, summary }) {
  const raw = window.fetch
  const state = (window.goalScope = { restrict: true, denied: 0, restored: 0, invalid: false })
  window.fetch = function (path, init) {
    const pending = raw.call(this, path, init)
    if (new URL(path, location.href).href !== url || init?.method !== 'GET') return pending
    const restrict = state.restrict
    return pending.then((reply) => {
      const read = reply.json.bind(reply)
      reply.json = async () => {
        const data = await read()
        const online = (id) =>
          data.items.find((t) => t.id === id && t.connectionState === 'online' && t.manageable === true)
        const target = online(alpha)
        if (
          !reply.ok ||
          reply.url !== url ||
          reply.headers.get('x-rc-stub') === 'true' ||
          data.items.length !== 2 ||
          !target ||
          !online(beta)
        )
          state.invalid = true
        else if (restrict) {
          target.manageable = false
          if (summary)
            Object.assign(target, {
              role: 'read',
              connectionState: 'offline',
              lastVerifiedAt: null,
              terminalRestricted: false,
            })
          state.denied++
        } else state.restored++
        return data
      }
      return reply
    })
  }
  state.finish = () => {
    window.fetch = raw
    delete window.goalScope
    return !state.invalid && state.denied > 0 && state.restored > 0
  }
}

async function run(page, writes, activate) {
  assert.equal(mode, 'python')
  assert.ok(['preview', 'details', 'revoke'].includes(entry))
  const editor = field(page, '会话消息输入')
  const plan = dialog(page, '工作计划')
  const goal = dialog(page, '任务目标')
  const input = field(goal, '目标内容')
  const preview = button(page.locator('.chat-header'), '工作计划')
  const launch = button(goal, '创建并开始')
  const create = button(goal, '仅创建目标')
  const seen = []
  const reads = []
  page.on('request', (r) => {
    if (r.url().endsWith('/details?section=goal')) seen.push(r.url())
    if (r.method() === 'GET' && r.url().startsWith(index + '/')) reads.push(r.url())
  })
  await page.goto(origin)
  const [response] = await Promise.all([
    page.waitForResponse(index),
    login(page, 'admin', password, activate),
  ])
  const { items } = await response.json()
  const row = (label) => page.locator('.thread-entry').filter({ has: exact(page, label + ' current') })
  const id = await row('alpha').getAttribute('data-thread-id')
  const targets = ['alpha', 'beta'].map((label, i) => {
    const env = items.find((t) => t.label === label)
    const base = index + '/' + encodeURIComponent(env.id)
    return { label, target: env.id, base, id, path: readers[i].select(base, id), row: row(label) }
  })
  const [a, b] = targets
  check(
    'FE13.goalScope.targets',
    items.length === 2 &&
      a.target !== b.target &&
      items.every((t) => t.manageable && t.connectionState === 'online') &&
      id &&
      (await b.row.getAttribute('data-thread-id')) === id,
    '两台独立在线合成目标可管理，原始线程编号相同',
  )
  const clean = (...extra) =>
    page.evaluate(
      (values) => {
        const text =
          document.body.textContent +
          [...document.querySelectorAll('input,textarea')].map((el) => el.value).join(' ')
        return values.every((v) => !text.includes(v))
      },
      [edit, chatDraft, ...extra],
    )
  const goals = (...expected) =>
    seen.length === expected.length && expected.every((t, i) => seen[i] === t.path + '/details?section=goal')
  async function open(t) {
    const [r] = await Promise.all([
      page.waitForResponse((r) => r.url().startsWith(t.path + '/transcript?') && r.ok()),
      activate(t.row.locator('.thread-row')),
    ])
    const data = await r.json()
    assert.ok(data.epoch && data.targetId === t.target && data.threadId === id)
    if (t.epoch) assert.equal(data.epoch, t.epoch)
    t.epoch = data.epoch
    Object.assign(scope, t)
    await exact(page.locator('.transcript'), t.label + ' paired message').waitFor()
    await editor.waitFor()
    await page.waitForFunction((target) => history.state?.codexRcOpenSession?.target === target, t.target)
    assert.equal(await editor.inputValue(), '')
    assert.equal(await goal.count(), 0)
    assert.ok(await clean())
  }
  async function proposal() {
    const { proposal: p } = await details(page, activate, preview, 'plan')
    const data = await details(page, activate, button(plan, '创建目标'), 'goal')
    await launch.and(goal.locator(':enabled')).waitFor()
    assert.ok(
      data.thread.attached &&
        data.thread.modeRevision &&
        data.thread.status === 'idle' &&
        data.thread.collaborationMode === 'default' &&
        data.goal.creationModes &&
        !data.goal.goal,
    )
    assert.ok(
      p.text &&
        p.revision &&
        data.thread.proposalRevision === p.revision &&
        (await create.isEnabled()) &&
        (await input.isEditable()),
    )
    assert.equal(await input.inputValue(), p.text)
    return p
  }
  await open(a)
  await editor.fill(chatDraft)
  const initial = await proposal()
  await input.fill(edit)
  const originalEditor = await input.elementHandle()
  check(
    'FE13.goalScope.edit',
    initial.text !== edit &&
      (await input.inputValue()) === edit &&
      (await editor.inputValue()) === chatDraft &&
      (await launch.isEnabled()) &&
      (await create.isEnabled()) &&
      goals(a),
    '原会话已编辑聊天和方案，两种创建均可用，未提交',
  )
  if (entry === 'revoke') {
    await signal('revoke')
  } else {
    await page.evaluate(watchDirectory, { url: index, alpha: a.target, beta: b.target, summary })
    await signal('default')
    await page.waitForFunction(() => window.goalScope.denied || window.goalScope.invalid)
    check(
      'FE13.goalScope.denied',
      await page.evaluate(() => !window.goalScope.invalid && window.goalScope.denied > 0),
      summary
        ? '仅向浏览器交付第一台不可管理的离线只读摘要，第二台仍在线可管理'
        : '仅向浏览器交付第一台在线目标不可管理，第二台仍可管理',
    )
  }
  await gone(goal)
  await gone(a.row)
  await gone(exact(page.locator('.transcript'), 'alpha paired message'))
  await gone(editor)
  // WSS can withdraw the live scope before H045 confirms removal. A
  // recoverable disconnect keeps the locator until the membership read.
  if (entry === 'revoke') await page.waitForFunction(() => !history.state?.codexRcOpenSession)
  check(
    'W19-022',
    (await clean(initial.text)) &&
      !(await originalEditor.evaluate((el) => el.isConnected)) &&
      !(await plan.count()) &&
      !(await input.count()) &&
      !(await page.evaluate(() => history.state?.codexRcOpenSession)) &&
      goals(a),
    '管理范围撤下后任务分区、会话行、编辑框及页面定位消失，未重读目标，页面无原稿',
  )
  await originalEditor.dispose()
  const manager = dialog(page, '连接管理')
  const showConnections = async () => {
    if (narrow) await activate(button(page, '展开导航侧栏'))
    await activate(button(page, '连接管理'))
    await manager.waitFor()
  }
  const closeConnections = async () => {
    await activate(button(manager, '关闭管理面板'))
    await gone(manager)
  }
  if (summary) {
    await showConnections()
    const card = (t) => manager.getByRole('article', { name: t.label, exact: true })
    const offline = card(a)
    await exact(offline, '未连接').waitFor()
    await exact(offline, 'SSH · 尚未验证').waitFor()
    const count = reads.length
    await activate(exact(offline, a.label))
    check(
      'FE13.goalScope.summary',
      !(await offline.locator('button,a,input,[role="button"],[tabindex="0"]').count()) &&
        !(await dialog(page, '连接详情').count()) &&
        (await button(card(b), '详情').isEnabled()) &&
        !reads.slice(count).some((url) => url.startsWith(a.base + '/')) &&
        goals(a),
      '第一台仅显示离线摘要和未验证，无连接或详情入口，点击摘要未读该目标。第二台提供详情',
    )
    await closeConnections()
  }
  await open(b)
  const other = await proposal()
  check(
    'FE13.goalScope.peer',
    other.text !== initial.text &&
      other.revision !== initial.revision &&
      (await clean(initial.text)) &&
      goals(a, b),
    '同号另一目标显示自己的方案，未带入原方案编辑和消息草稿',
  )
  const readOnly = () =>
    writes.filter((url) => url === api + 'auth/login').length === 1 &&
    writes.every(
      (url) =>
        url === api + 'auth/login' ||
        targets.some((t) => url === t.base + '/preferences' || url.startsWith(t.path + '/reading?')),
    )
  if (entry === 'revoke') {
    check(
      'FE13.goalScope.revoked',
      !(await a.row.count()) && readOnly(),
      '第一台已被服务撤销，另一目标同号会话仍可操作，浏览器只登录和更新已读或阅读位置',
    )
    return
  }
  await activate(button(goal, '关闭任务目标'))
  await gone(goal)
  if (narrow) await activate(button(page, '返回会话列表'))
  await page.evaluate(() => {
    window.goalScope.restrict = false
  })
  await signal('default')
  await showConnections()
  await page.waitForFunction(() => window.goalScope.restored || window.goalScope.invalid)
  const restored = await page.evaluate(() => window.goalScope.finish())
  await closeConnections()
  await a.row.waitFor()
  check(
    'FE13.goalScope.restored',
    restored && !(await goal.count()) && !(await plan.count()) && (await clean()) && goals(a, b),
    'H045 已恢复两台在线可管理目标，第一台会话行返回，目标面板未自行打开',
  )
  await open(a)
  if (entry === 'preview') {
    const reopened = await proposal()
    check(
      'FE13.goalScope.preview',
      reopened.revision === initial.revision &&
        reopened.text === initial.text &&
        (await clean()) &&
        goals(a, b, a),
      '原代次同会话重开预览显示原方案，当前编辑框不含先前编辑',
    )
  } else {
    await activate(button(page, '当前会话更多操作'))
    const common = dialog(page, '会话管理').getByRole('region', { name: '常用操作', exact: true })
    const data = await details(page, activate, button(common, '任务目标'), 'goal')
    await button(goal, '创建目标').waitFor()
    check(
      'FE13.goalScope.details',
      data.thread.attached &&
        data.thread.proposalRevision === initial.revision &&
        data.goal.creationModes &&
        !data.goal.goal &&
        !(await input.isVisible()) &&
        !(await exact(goal, saved).count()) &&
        (await clean()) &&
        goals(a, b, a),
      '原代次同会话直达普通目标详情，无已有目标、编辑框和旧稿入口',
    )
  }
  check(
    'FE13.goalScope.readOnly',
    readOnly(),
    '仅登录及受限已读和阅读位置更新，未发起任务、设置、消息或交互操作',
  )
}

await pair(() => fixture(narrow, run, (req) => readers.some((r) => r.permit(req))))
