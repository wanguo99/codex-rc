// Only the isolated Python fixture supplies cases, identities, TLS and the native endpoint.
import assert from 'node:assert/strict'
import { isDeepStrictEqual } from 'node:util'
import { setTimeout as wait } from 'node:timers/promises'
import { api, button, check, mode, narrow, pair } from './registry_fixture.mjs'
import {
  client,
  ids,
  one,
  latest,
  open,
  cleared,
  submit,
  peersAgree,
  until,
  stage,
} from './interaction_pair.mjs'

const { family, section, rows } = JSON.parse(process.env.RC_TEST_APPROVAL_SERIES ?? '{}')
const labels = {
  accept: '允许本次',
  acceptForSession: '本会话内允许',
  acceptAlways: '始终允许',
  decline: '拒绝',
  cancel: family === 'mcp' ? '取消调用' : '拒绝并中断',
}
const methods = {
  file: 'item/fileChange/requestApproval',
  permission: 'item/permissions/requestApproval',
  mcp: 'mcpServer/elicitation/request',
}
const method = methods[family] ?? 'item/commandExecution/requestApproval'
const titles = {
  command: '命令执行审批',
  writeStdin: '向终端输入审批',
  humanCommand: '人工确认审批',
  network: '网络访问审批',
  file: '文件修改审批',
  permission: '权限申请',
  mcp: 'MCP 工具审批 · synthetic.inactive',
}
const panels = { expanded: '浮窗详情', compact: '紧凑栏', inline: '内嵌卡' }
const inline = (peer) => peer.page.locator('.reader-inline-interaction .request-card')
const triggered = (peer) => peer.writes.filter((url) => url.endsWith('/responses')).length
const noExtra = (a, b, n) =>
  !triggered(a) && triggered(b) === n && !a.outgoing.length && b.outgoing.length === n && ids.size === n
const cases = new Set()

// Observe only the application's requests that start in this explicit action
// and precede the matching H092 POST. Never substitute a fixture read.
function observe(peer, displayed, expectedPosts = 1) {
  const { base, path, thread, target, epoch } = peer
  const url = path + '/interactions/' + encodeURIComponent(displayed.key) + '/responses'
  const reads = new Map([
    [
      api + 'targets',
      ['H045', (v) => v.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online')],
    ],
    [
      base + '/operations?' + new URLSearchParams({ threadId: thread }),
      [
        'H067',
        (v) =>
          Array.isArray(v.items) &&
          v.items.every((row) => row.targetId === target && row.threadId === thread),
      ],
    ],
    [
      path + '/control',
      [
        'H086',
        (v) =>
          v.targetId === target &&
          v.epoch === epoch &&
          v.thread.id === thread &&
          v.thread.pendingKeys.includes(displayed.key),
      ],
    ],
    [
      path + '/interactions',
      [
        'H091',
        (v) =>
          v.targetId === target &&
          v.epoch === epoch &&
          v.threadId === thread &&
          v.attached &&
          v.needsAttention &&
          !v.pendingUncertain &&
          isDeepStrictEqual(one(v.pending), displayed),
      ],
    ],
  ])
  let post = 0
  const jobs = []
  const track = (req) => {
    if (req.method() === 'POST' && req.url() === url) post++
    const read = reads.get(req.url())
    if (post || !read || req.method() !== 'GET') return
    const [name, valid] = read
    jobs.push(
      (async () => {
        const r = await req.response()
        if (r?.ok() && valid(await r.json())) return name
      })().catch(() => null),
    )
  }
  peer.page.on('request', track)
  return async () => {
    peer.page.off('request', track)
    const verified = new Set(await Promise.all(jobs))
    return post === expectedPosts && [...reads.values()].every(([name]) => verified.has(name))
  }
}

// The presentation preference is pre-seeded only in the second, disposable
// browser context. Both browsers still consume the service's own WSS and API.
async function switchInline(peer) {
  const changed = await peer.page.evaluate(() => {
    const keys = Object.keys(localStorage).filter((key) =>
      key.startsWith('codex-rc.workspace.appearance.v1:'),
    )
    if (keys.length !== 1) return false
    const key = keys[0],
      state = JSON.parse(localStorage.getItem(key))
    localStorage.setItem(key, JSON.stringify({ ...state, autoInteractionPopup: false }))
    return true
  })
  assert.ok(changed)
  const previous = peer.streams.at(-1)
  const session = peer.page.waitForResponse(api + 'auth/session')
  await peer.page.reload()
  assert.equal((await (await session).json()).deviceId, peer.device)
  await peer.row.waitFor()
  await until(
    () =>
      peer.streams.at(-1) !== previous && peer.streams.at(-1)?.versions?.[peer.target]?.epoch === peer.epoch,
  )
  await open(peer)
}

function context(request, id) {
  if (
    request.method !== method ||
    request.title !== titles[family] ||
    request.submitted ||
    request.contextIncomplete
  )
    return false
  if (family === 'mcp')
    return (
      request.approvalKind === 'mcpTool' &&
      request.reason.includes('Fixture ' + id) &&
      request.reason.includes('display only')
    )
  if (request.reason !== 'Fixture ' + id || request.cwd !== '/synthetic') return false
  if (family === 'permission')
    return (
      request.permissions?.network.enabled === true &&
      one(request.permissions.fileSystem.read) === '/synthetic/view' &&
      one(request.permissions.fileSystem.write) === '/synthetic/answer'
    )
  if (family === 'network')
    return request.networkContext?.host === 'fixture.invalid' && request.networkContext.protocol === 'https'
  if (family === 'file')
    return (
      request.grantRoot === '/synthetic/answer' &&
      request.fileChanges?.includes('/synthetic/answer/sample.txt') &&
      request.diff?.includes('-prior\n+' + id)
    )
  return request.approvalKind === family && request.command === 'Display label ' + id
}

async function display(a, b, id, panel) {
  await stage(id)
  const [left, right] = await Promise.all(
    [a, b].map(async (peer) => {
      const view = await latest(peer, (r) => r.method === method && !cases.has(r.key))
      assert.equal(view.epoch, peer.epoch)
      await peer.dot.waitFor({ state: 'attached' })
      return one(view.pending)
    }),
  )
  assert.ok(peersAgree(left, right))
  cases.add(right.key)
  await a.dock.waitFor()
  if (panel === 'expanded') await b.activate(b.dock.locator('.interaction-banner-main'))
  const area = panel === 'inline' ? inline(b) : b.dock
  if (panel === 'compact') await area.locator('.interaction-banner').waitFor()
  else await (panel === 'inline' ? area : area.locator('.request-card')).waitFor()
  if (panel === 'inline') assert.equal(await b.dock.count(), 0)
  return { left, right, area }
}
async function act(peer, area, panel, choice, key) {
  const compact = panel === 'compact'
  const name = compact && choice === 'accept' ? '同意本次' : labels[choice]
  const action = button(area, name)
  await action.waitFor()
  await until(() => action.isEnabled())
  if (key === 'pointer') return () => peer.activate(action)
  const group = key.endsWith('+Enter')
  const focused = group ? area.getByRole('group', { name: '审批选项', exact: true }) : action
  await focused.focus()
  await focused.scrollIntoViewIfNeeded()
  assert.ok(await focused.evaluate((el) => document.activeElement === el))
  if (!compact) {
    assert.equal(await action.getAttribute('aria-pressed'), 'true')
    // A hidden keyboard option's first activation is intentionally scroll-only.
    // Bring the selected control into its own visible area before the one keypress.
    await action.scrollIntoViewIfNeeded()
    await until(() =>
      action.evaluate((el) => {
        const panel = el.closest('.dialog-body, .inline-interaction')
        const inner = el.closest('.inline-interaction-body')
        const clipped = inner && inner.scrollHeight > inner.clientHeight ? inner : panel
        const bounds = clipped.getBoundingClientRect(),
          rect = el.getBoundingClientRect()
        return (
          rect.height > 0 &&
          rect.top >= Math.max(bounds.top, 0) - 1 &&
          rect.bottom <= Math.min(bounds.bottom, innerHeight) + 1 &&
          el.getAttribute('aria-pressed') === 'true'
        )
      }),
    )
  }
  return () => focused.press(key)
}
async function blocked(a, b, panel, choice, left, right, area) {
  assert.equal(mode, 'rust')
  const retained =
    family === 'writeStdin' &&
    choice === 'acceptForSession' &&
    [left, right].every(
      (r) => r.approvalKind === 'writeStdin' && !r.options.includes(choice) && r.options.includes('decline'),
    ) &&
    !(await button(area, labels[choice]).count()) &&
    (await button(area, '拒绝').isEnabled())
  const unsupported =
    family === 'mcp' &&
    [left, right].every((r) => r.contextIncomplete === true && !r.options.length) &&
    !(await area.locator('.option,.interaction-banner-buttons .primary').count()) &&
    (await area.getByText('此 MCP 请求需要在原 Codex 客户端处理。', { exact: true }).isVisible())
  check(
    'FE7-RUST-BLOCKED-' + family + '-' + panel,
    (retained || unsupported) && noExtra(a, b, ids.size),
    'BLOCKED ' +
      panels[panel] +
      (retained
        ? '不提供向终端输入的会话级允许，仅核实缺项与拒绝入口'
        : '无法核验合成工具审批，两端无合法选项，仅核实未开放决定'),
  )
  await stage('next')
}
// Allow for startup and one action below the stricter 600 reads/writes per
// device per minute. Wait only between cases. Do not change service limits or
// retry a click or response, including when the application loses a race.
function pace(peer) {
  const recent = []
  peer.page.on('request', (req) => {
    if (req.url().startsWith(api)) recent.push(performance.now())
  })
  return async () => {
    for (;;) {
      const now = performance.now()
      while (recent.length && now - recent[0] >= 60000) recent.shift()
      if (recent.length < 480) return
      await wait(60050 - (now - recent[0]))
    }
  }
}
async function verify(a, b) {
  const budgets = [a, b].map(pace)
  check(
    'FE7-approvals-' + section,
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.thread === b.thread &&
      a.target === b.target &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first) &&
      noExtra(a, b, 0),
    '独立设备先核对同一合成审批。首端为桌面观察者，第二端按报告视口操作',
  )
  cases.add(a.first.key)
  await open(a)
  await stage('ready')
  await cleared(a, b)
  let inThread = false,
    delivered = 0
  for (const [id, panel, choice, key] of rows) {
    await Promise.all(budgets.map((ready) => ready()))
    if (!inThread && panel === 'inline') {
      await switchInline(b)
      inThread = true
    }
    const { left, right, area } = await display(a, b, id, panel)
    assert.ok(noExtra(a, b, delivered))
    if (id.startsWith('blocked-')) {
      await blocked(a, b, panel, choice, left, right, area)
      await cleared(a, b)
    } else {
      const ready = [left, right].every((request) => context(request, id) && request.options.includes(choice))
      assert.ok(ready)
      const trigger = await act(b, area, panel, choice, key)
      const close = observe(b, right)
      const receipt = await submit(b, right, { choice }, trigger)
      const reads = await close()
      await cleared(a, b)
      await stage('next')
      delivered++
      check(
        id,
        ready && reads && receipt && noExtra(a, b, delivered) && b.outgoing.at(-1).data.choice === choice,
        panels[panel] +
          ' ' +
          family +
          ' ' +
          key +
          ' → ' +
          choice +
          '。逐次核对 H045、H067、H086、H091 后只发一次 H092，核对绑定回执及合成目标原始编号和决定',
      )
    }
    await inline(b).waitFor({ state: 'detached' })
  }
  await stage('final')
  check(
    'FE7-approvals-count-' + section,
    noExtra(a, b, delivered) && cases.size === rows.length + 1,
    '共 ' + delivered + ' 次明确决定，原始响应逐条匹配。无自动回答、重复写或首端代答',
  )
}
export { observe, switchInline, pace, inline, noExtra }
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
