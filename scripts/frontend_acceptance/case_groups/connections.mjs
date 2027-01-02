import { check } from './check.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const active = (el) => el.evaluate((node) => document.activeElement === node)
const ids = (nodes) => nodes.evaluateAll((items) => items.map((el) => el.dataset.environmentId))
const keys = (object) => Object.keys(object).sort()
const tick = (page) => page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => resolve())))

export async function toggled(title, panel, opener) {
  if (title !== '连接管理') return
  check('W06-002', [await panel.count(), await opener.isVisible(), await active(opener)], [0, true, true])
}
export async function escaped(title, panel, opener, escapes) {
  if (title !== '连接管理') return
  check('W06-006', [await panel.count(), await active(opener), escapes], [0, true, 0])
}
export async function mobileExit(title, panel, how, trigger) {
  if (title !== '连接管理') return
  const id = { close: 'W06-134', backdrop: 'W06-135' }[how]
  check(
    id,
    [
      await panel.count(),
      await active(trigger),
      await trigger.isEnabled(),
      await panel
        .page()
        .locator('.sessions')
        .evaluate((el) => el.inert),
    ],
    [0, true, true, false],
  )
}
export async function mobileBounds(panel, endpoint, forward) {
  const id = forward ? 'W06-008' : 'W06-009'
  check(
    id,
    [
      await active(endpoint),
      await endpoint.isEnabled(),
      await panel.evaluate((el) => el.contains(document.activeElement)),
      panel.page().viewportSize().width,
    ],
    [true, true, true, 390],
  )
}
export async function pending(panel, cards) {
  check(
    'W06-016',
    [
      await panel.locator('[data-state=pending].device-summary-tile').getAttribute('aria-pressed'),
      await ids(cards),
      await panel.locator('[data-environment-id=for-display]').isHidden(),
    ],
    ['true', ['opening', 'lab', 'disabled'], true],
  )
}
export async function cycle(confirm, name, writes) {
  const id = { 取消: 'W06-032', 断开连接: 'W06-033' }[name]
  const current = button(confirm, name)
  check(
    id,
    [
      await active(current),
      await current.isEnabled(),
      await confirm.getByRole('button').count(),
      writes.length,
    ],
    [true, true, 2, 0],
  )
}
export async function cancelDisconnect(confirm, disconnect, writes, status, how) {
  const id = { escape: 'W06-030', backdrop: 'W06-031' }[how]
  check(
    id,
    [await confirm.count(), await disconnect.isEnabled(), status.state, writes.length],
    [0, true, 'connecting', 0],
  )
}

// The text and lifecycle are specific to the service error, independently of its two stage labels.
const messages = new WeakMap()
export async function retainDetail(box) {
  messages.set(box, (await box.getByRole('status').allTextContents()).join(' '))
}
export async function diagnosis(row, box, errorCode) {
  const detail = messages.get(box)
  messages.delete(box)

  const causes = {
    ssh_host_identity: ['W06-062', /主机指纹不匹配.*复核/],
    ssh_authentication: ['W06-063', /认证失败.*账号.*密码.*公钥/],
    ssh_connection: ['W06-064', /无法连接 SSH 服务.*设备是否在线/],
    ssh_socket_unavailable: ['W06-065', /SSH 已连接.*无法打开 Codex Socket.*路径权限/],
    ssh_daemon_start_failed: ['W06-066', /尝试启动.*默认 Socket 仍不可用.*CLI.*后台状态/],
    ssh_windows_proxy_unavailable: ['W06-067', /Windows Codex 代理不可用.*CLI.*同账号.*后台/],
    ssh_windows_codex_unavailable: ['W06-068', /无法运行 cmd.exe.*CLI 安装.*SSH 的 PATH/],
    ssh_windows_daemon_unverified: ['W06-069', /CLI 可以运行.*默认后台状态查询失败.*Windows 账号/],
    ssh_windows_daemon_start_failed: ['W06-070', /Windows.*后台未就绪.*同一账号.*非管理员 PowerShell/],
    ssh_windows_proxy_handshake: ['W06-071', /Windows.*后台可以访问.*SSH.*代理握手失败/],
    codex_handshake: ['W06-072', /Codex Socket 握手失败/],
    codex_verification: ['W06-073', /无法读取目标 Codex 会话目录/],
    codex_initialize_timeout: ['W06-074', /Codex 初始化超时/],
    codex_initialize_failed: ['W06-075', /SSH 已连接.*Codex 初始化失败/],
    codex_catalog_timeout: ['W06-076', /Codex 已初始化.*读取目录超时/],
    codex_catalog_rejected: ['W06-077', /目标 Codex 未接受会话目录查询/],
    codex_account_changed: ['W06-078', /账号已变化.*核对账号后重新连接/],
    codex_connection_lost: ['W06-079', /Codex 连接已断开.*核对设备及凭据后重新连接/],
    codex_recovery_exhausted: ['W06-080', /自动重连.*仍不稳定.*检查 Codex 后台.*重新连接/],
    authorization_changed: ['W06-081', /连接授权已变化.*刷新/],
    fixture_unknown: ['W06-082', /连接已结束.*请重新验证/],
  }
  const [id, pattern] = causes[errorCode]
  const cardPattern = errorCode === 'fixture_unknown' ? /连接失败.*请打开详情/ : pattern
  const notice = row.getByRole('alert')
  await notice.waitFor()
  check(
    id,
    [pattern.test(detail), cardPattern.test(await notice.innerText()), await box.count()],
    [true, true, 0],
  )
}

export async function legacy(policy, writes, t, connection) {
  const [write] = writes
  check(
    'W06-083',
    [
      writes.length,
      write.method,
      write.path,
      write.body,
      await policy.inputValue(),
      await policy.locator('option[value=enabled]').isDisabled(),
    ],
    [1, 'POST', 'recovery', { policy: 'legacy', expectedRevision: 7, connectionEpoch: 'e1' }, 'legacy', true],
  )
  await onlinePolicies(t, connection)
}
export async function onlinePolicies(t, connection) {
  const { box, details, writes, status } = await connection(t, { state: 'online' })
  await details()
  const policy = box.locator('.recovery-policy')
  for (const [id, choice, revision] of [
    ['W06-084', 'enabled', 7],
    ['W06-085', 'disabled', 8],
  ]) {
    const online = await box.locator('.connection-detail-state').getAttribute('data-state')
    const previous = await policy.inputValue()
    const allowed = await policy.locator('option[value=enabled]').isEnabled()
    await policy.selectOption(choice)
    await policy.locator('option[value=' + choice + ']:checked').waitFor({ state: 'attached' })
    const write = writes.at(-1)
    check(
      id,
      [
        online,
        previous,
        allowed,
        writes.length,
        write.method,
        write.path,
        write.body,
        status.recoveryRevision,
        await policy.inputValue(),
      ],
      [
        'online',
        choice === 'enabled' ? 'disabled' : 'enabled',
        true,
        revision - 6,
        'POST',
        'recovery',
        { policy: choice, expectedRevision: revision, connectionEpoch: 'e1' },
        revision + 1,
        choice,
      ],
    )
  }
}

export async function mobileFilter(panel, cards, kind) {
  const [id, expected, match, overlap] = {
    online: ['W06-129', ['lab'], 'OFF', []],
    pending: ['W06-130', ['offline'], 'FFL', ['offline']],
    failed: ['W06-131', ['error'], 'LAB', []],
    all: ['W06-132', ['lab', 'offline', 'error'], 'RRO', ['error']],
  }[kind]
  const search = panel.getByLabel('搜索连接')
  const before = await ids(cards)
  await search.fill(match)
  const selected = panel.locator('.device-summary-tile[aria-pressed=true]')
  const actual = [
    before,
    await ids(cards),
    await selected.getAttribute('data-state'),
    await panel.locator('[data-environment-id]').count(),
  ]
  await search.clear()
  check(id, [...actual, await ids(cards)], [expected, overlap, kind, 3, expected])
}
export async function mobileDiagnostics(box, rows) {
  const controls = box.locator('.environment-controls button,.connection-dialog-header .dialog-close')
  const sizes = await controls.evaluateAll((list) =>
    list.map((el) => el.getBoundingClientRect().width >= 44 && el.getBoundingClientRect().height >= 44),
  )
  const layout = await rows.evaluateAll((items) => items.map((el) => el.getBoundingClientRect().x))
  const content = box.locator('.connection-diagnostics[open]')
  check(
    'W06-142',
    [
      box.page().viewportSize().width,
      new Set(layout).size,
      sizes.length >= 3,
      sizes.every(Boolean),
      await box.locator('.dialog-body').evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
    ],
    [390, 1, true, true, true],
  )
  check(
    'W06-143',
    [
      await content.locator('dt').allTextContents(),
      await content.locator('dd:visible').count(),
      await content.getByText(/保留草稿.*无需重复发送/).isVisible(),
    ],
    [['SSH', 'Codex 后台', '实时消息', '历史读取'], 4, true],
  )
}
export async function mobileReset(mobile, open, password, posts) {
  if (!mobile) return
  const aborted = await open.page().evaluate(() =>
    Object.entries(window.holds)
      .filter(([, s]) => s.aborted)
      .map(([path]) => path)
      .sort(),
  )
  check(
    'W06-145',
    [aborted, (await password.inputValue()).length, posts.length],
    [['credentials', 'status'], 0, 0],
  )
}
export async function mobileBackdrop(panel, row, box) {
  check(
    'W06-146',
    [
      await box.count(),
      await panel.isVisible(),
      await panel.evaluate((el) => el.inert),
      await button(row, '详情').isEnabled(),
    ],
    [0, true, false, true],
  )
}

const mobileNetwork = new WeakMap()
export function watchDisconnect(p) {
  const calls = []
  mobileNetwork.set(p, calls)
  p.on('request', (req) => {
    const path = new URL(req.url()).pathname
    if (!/^\/api\/v2\/targets\/lab\/(status|disconnect|reconnect)$/.test(path)) return
    const action = path.split('/').at(-1)
    const body = req.method() === 'POST' ? req.postDataJSON() : {}
    calls.push([
      req.method(),
      action,
      keys(body),
      action === 'disconnect'
        ? body.connectionEpoch === 'fixture-epoch'
        : typeof body.operationId === 'string' && body.operationId.length > 0,
    ])
  })
}
export async function mobilePrompt(p, confirm, how) {
  const reads = mobileNetwork.get(p)
  const seen = { cancel: 1, backdrop: 2, accept: 3 }[how]
  check(
    'W06-136',
    [
      await confirm.getByText(/断开所有页面.*任务继续运行/).isVisible(),
      reads.length,
      reads.at(-1),
      await button(confirm, '断开连接').isEnabled(),
    ],
    [true, seen, ['GET', 'status', [], false], true],
  )
}
export async function afterConfirmation(p, row, confirm, how, writes) {
  const calls = mobileNetwork.get(p)
  if (how === 'accept') {
    await row.locator('.device-state[data-state=offline]').waitFor()
    check(
      'W06-139',
      [await confirm.count(), writes, calls.at(-1), await button(row, '连接').isEnabled()],
      [0, ['disconnect'], ['POST', 'disconnect', ['connectionEpoch'], true], true],
    )
    return
  }
  const id = { cancel: 'W06-137', backdrop: 'W06-138' }[how]
  check(
    id,
    [
      await confirm.count(),
      writes,
      calls.some(([method]) => method === 'POST'),
      await row.locator('.device-state').getAttribute('data-state'),
      await button(row, '断开').isEnabled(),
    ],
    [0, [], false, 'online', true],
  )
}
export async function mobileReconnect(p, row, writes) {
  await row.locator('.device-state[data-state=online]').waitFor()
  check(
    'W06-140',
    [
      writes,
      mobileNetwork.get(p).at(-1),
      await button(row, '查看会话').isVisible(),
      await button(row, '连接').isDisabled(),
    ],
    [['disconnect', 'reconnect'], ['POST', 'reconnect', ['operationId'], true], true, true],
  )
}

export async function timedOutList(p, row, reload) {
  const state = await p.evaluate(() => [
    window.deadlines.at(-1),
    window.closedReads,
    window.received.filter((path) => path === 'GET targets').length,
    window.calls.map(([name]) => name),
  ])
  check(
    'W06-158',
    [
      state,
      await row.isVisible(),
      await reload.isEnabled(),
      await p.getByText('正在读取…', { exact: true }).count(),
      await p.getByRole('alert').count(),
    ],
    [[15000, ['GET targets'], 2, []], true, true, 0, 0],
  )
}
export async function clearedList(p, status, alert, reload) {
  const id = { 403: 'W06-162', 404: 'W06-163' }[status]
  check(
    id,
    [
      await p.locator('[data-environment-id]').count(),
      await p.getByText('还没有 SSH 连接').isVisible(),
      await alert.isVisible(),
      await reload.isEnabled(),
      await p.evaluate(() => window.calls.map(([name]) => name)),
    ],
    [0, true, true, true, []],
  )
}
export async function missingTarget(p, path, row) {
  const id = { status: 'W06-164', credentials: 'W06-165' }[path]
  const outcome = await p.evaluate((path) => {
    const list = 'GET targets'
    const read = list + '/demo/' + path
    return [
      window.received.filter((k) => k === list).length,
      window.received.indexOf(read) > window.received.indexOf(list),
      window.received.indexOf(read) < window.received.lastIndexOf(list),
      window.rejectOnce === null,
      window.calls.filter(([name]) => name !== 'locked'),
    ]
  }, path)
  check(id, [...outcome, await row.isVisible()], [2, true, true, true, [['changed']], true])
}

const polling = (p) =>
  p.evaluate(() => [
    window.snapshot.state,
    window.snapshot.operationId,
    window.snapshot.lastVerifiedAt,
    window.steps.filter((k) => k === 'status').length,
    window.steps.filter((k) => k === 'credentials').length,
    window.events,
    window.delays.map((x) => x.delay),
  ])
export async function timeOnly(p) {
  check('W06-166', await polling(p), ['offline', 'first', 100, 2, 1, [], [10000]])
}
export async function whileConnecting(p) {
  check('W06-167', await polling(p), ['connecting', 'second', 100, 3, 1, [], [750]])
}
export async function replaced(p, change) {
  const [id, count] = { state: ['W06-168', 4], operation: ['W06-169', 3] }[change]
  check(
    id,
    [
      await polling(p),
      await p.locator('.connection-auth-form select').inputValue(),
      await p.getByText(/SSH 凭据状态暂不可用/).count(),
    ],
    [['offline', 'second', 100, count, 2, ['credentials'], [10000]], 'saved_password', 0],
  )
}

// Assert only the submitted shape and boolean comparisons. Never put a secret or operation ID in a failure.
function submission(writes) {
  const { method, path, body } = writes.at(-1)
  const id = body.operationId
  const fresh =
    typeof id === 'string' &&
    id.length > 0 &&
    !writes.slice(0, -1).some((write) => write.body.operationId === id)
  return [method, path, body.method, keys(body), fresh]
}
const sensitive = (box) =>
  box.locator('.connection-auth-form input[type=password],.connection-auth-form textarea:not([readonly])')
export async function password(writes, pass, via) {
  const [id, rememberId, remember] = {
    click: ['W06-099', 'W06-091', true],
    enter: ['W06-103', 'W06-092', false],
  }[via]
  const { body } = writes.at(-1)
  check(
    rememberId,
    [body.method, body.remember, typeof body.password === 'string' && body.password.length > 0],
    ['password', remember, true],
  )
  check(
    id,
    [...submission(writes), body.remember, (await pass.inputValue()).length],
    ['POST', 'connect', 'password', ['method', 'operationId', 'password', 'remember'], true, remember, 0],
  )
}
export async function privateKey(writes, key, phrase, via) {
  const [id, encrypted] = { click: ['W06-100', false], enter: ['W06-104', true] }[via]
  const { body } = writes.at(-1)
  check(
    id,
    [
      ...submission(writes),
      body.privateKey === 'synthetic-file-text',
      encrypted
        ? typeof body.passphrase === 'string' && body.passphrase.length > 0
        : body.passphrase === null,
      (await key.inputValue()).length,
      (await phrase.inputValue()).length,
    ],
    [
      'POST',
      'connect',
      'private_key',
      ['method', 'operationId', 'passphrase', 'privateKey'],
      true,
      true,
      true,
      0,
      0,
    ],
  )
}
export async function stored(writes, box, method, via, revision) {
  const body = writes.at(-1).body
  const id = {
    saved_password: { click: 'W06-101', enter: 'W06-105' },
    dedicated: { click: 'W06-102', enter: 'W06-106' },
  }[method][via]
  const shape = submission(writes)
  check(
    id,
    [...shape, body.revision === revision, await sensitive(box).count()],
    ['POST', 'connect', method, ['method', 'operationId', 'revision'], true, true, 0],
  )
  if (method === 'saved_password') {
    check(
      'W06-088',
      [
        await box.getByLabel('SSH 认证方式').inputValue(),
        await box.getByText(/已加密保存.*无需重新输入/).isVisible(),
        keys(body),
      ],
      ['saved_password', true, ['method', 'operationId', 'revision']],
    )
  }
}
export async function keyLimit(key, writes) {
  await key.fill('x'.repeat(16385))
  const actual = await key.evaluate((el) => [
    el.maxLength,
    el.value.length,
    el.spellcheck,
    el.autocomplete,
    el.required,
  ])
  await key.clear()
  check('W06-095', [actual, writes.length], [[16384, 16384, false, 'off', true], 0])
}
export async function register(box, writes, save) {
  const input = box.getByLabel('Ed25519 公钥')
  check(
    'W06-108',
    [await input.isVisible(), (await input.inputValue()).length, await save.isDisabled(), writes.length],
    [true, 0, true, 0],
  )
}
export async function publicOnly(box, writes) {
  const { method, path, body } = writes[0]
  check(
    'W06-110',
    [
      writes.length,
      method,
      path,
      keys(body),
      body.method,
      body.publicKey === 'example-public',
      await box.getByText(/公钥仅登记身份/).isVisible(),
      await button(box, '验证并连接').isDisabled(),
    ],
    [1, 'POST', 'credentials', ['method', 'publicKey'], 'public_only', true, true, true],
  )
}
export async function generated(box, writes) {
  const { method, path, body } = writes[0]
  const publicKey = box.getByLabel('在目标 Linux 用户中授权此公钥')
  check(
    'W06-107',
    [
      writes.length,
      method,
      path,
      keys(body),
      (await publicKey.inputValue()) === 'example-generated',
      await sensitive(box).count(),
    ],
    [1, 'POST', 'credentials', [], true, 0],
  )
  await publicKey.click()
  await publicKey.press('Control+a')
  check(
    'W06-112',
    await publicKey.evaluate((el) => [
      el.readOnly,
      el.selectionStart,
      el.selectionEnd === el.value.length,
      el.selectionEnd > 0,
    ]),
    [true, 0, true, true],
  )
}

export async function forget(messages, writes) {
  check(
    'W06-117',
    [messages.length, messages[0], writes.map((write) => write.path)],
    [1, '删除此连接保存的加密 SSH 密码？当前连接不受影响。', ['credentials']],
  )
}
export async function keepPassword(box, writes) {
  check(
    'W06-118',
    [
      await box.getByLabel('SSH 认证方式').inputValue(),
      await button(box, '忘记密码').isEnabled(),
      await button(box, '验证并连接').isEnabled(),
      writes.some((write) => write.method === 'DELETE'),
    ],
    ['saved_password', true, true, false],
  )
}
export async function remove(messages, writes) {
  check(
    'W06-124',
    [messages.length, messages[1], writes.map((write) => write.path)],
    [2, '从工作台移除“lab”并删除为它保存的 SSH 凭据？', ['credentials']],
  )
}
export async function keepDevice(box, row, writes) {
  check(
    'W06-125',
    [
      await box.isVisible(),
      await row.isVisible(),
      await row.getAttribute('data-environment-id'),
      await button(box, '移除连接').isEnabled(),
      writes.some((write) => write.path === '' && write.method === 'DELETE'),
    ],
    [true, true, 'lab', true, false],
  )
}

// Exercise the same controls as the workspace scenarios in an independent isolated target.
// Drive only this component's ten-second poll callback. No wall-clock waits or real SSH.
async function takePolls(page) {
  await page.evaluate(() => {
    const timeout = window.setTimeout.bind(window)
    window.polls = []
    window.setTimeout = (f, ms, ...args) => {
      if (ms !== 10000) return timeout(f, ms, ...args)
      window.polls.push(f)
      return -window.polls.length
    }
  })
}
async function advancePoll(page) {
  await page.waitForFunction(() => window.polls.length > 0)
  await page.evaluate(() => window.polls.pop()())
}
export async function detailLifecycle(t, connection, getTarget) {
  const others = Array.from({ length: 8 }, (_, n) => getTarget('neighbor-' + n, 'online'))
  const { page, panel, row, box, details } = await connection(t, { others })
  await takePolls(page)
  const trigger = button(row, '详情')
  const close = button(box, '关闭连接详情')
  await details()
  await close.press('Shift+Tab')
  const remove = button(box, '移除连接')
  check(
    'W06-041',
    [await active(remove), await remove.isEnabled(), await panel.evaluate((el) => el.inert)],
    [true, true, true],
  )
  await page.keyboard.press('Tab')
  check(
    'W06-040',
    [
      await active(close),
      await close.isEnabled(),
      await box.evaluate((el) => el.contains(document.activeElement)),
    ],
    [true, true, true],
  )

  await page.evaluate(() => {
    const fetch = window.fetch.bind(window)
    const records = (window.renameProbe = { steps: [], statusReads: 0 })
    window.fetch = (url, init) => {
      if (url === '/api/v2/targets/lab/status' && ++records.statusReads === 1) {
        return new Promise((resolve, reject) =>
          init.signal.addEventListener(
            'abort',
            () => {
              records.steps.push('cancel')
              reject(init.signal.reason)
            },
            { once: true },
          ),
        )
      }
      if (url === '/api/v2/targets/lab' && init.method === 'PATCH') {
        records.steps.push('write')
        return new Promise((resolve) => {
          records.release = () => resolve(Response.json({ detail: 'fixture refused' }, { status: 403 }))
        })
      }
      return fetch(url, init)
    }
  })
  await advancePoll(page)
  await page.waitForFunction(() => window.renameProbe.statusReads === 1)
  await button(box, '改名').click()
  const input = box.getByLabel('连接显示名')
  await input.fill('unsaved')
  await button(box, '保存名称').click()
  await page.waitForFunction(() => !!window.renameProbe.release)
  await page.keyboard.press('Escape')
  const locked = (await close.isDisabled()) && (await box.isVisible())
  await page.evaluate(() => {
    document.activeElement.blur()
    window.renameProbe.release()
  })
  await box.getByRole('alert').filter({ hasText: 'fixture refused' }).waitFor()
  const restored = await active(close)
  const draft = await input.inputValue()
  await Promise.all([page.waitForResponse('**/targets/lab/status'), advancePoll(page)])
  check(
    'W06-050',
    [
      await page.evaluate(() => [window.renameProbe.steps, window.renameProbe.statusReads]),
      locked,
      restored,
      draft,
    ],
    [[['cancel', 'write'], 2], true, true, 'unsaved'],
  )
  await page.keyboard.press('Escape')
  await box.waitFor({ state: 'detached' })
  await tick(page)
  check(
    'W06-038',
    [await box.count(), await active(trigger), await panel.evaluate((el) => el.inert)],
    [0, true, false],
  )
  await page.setViewportSize({ width: 320, height: 420 })
  await trigger.scrollIntoViewIfNeeded()
  const position = () =>
    row.evaluate((el) => [el.closest('.workspace-panel-body').scrollTop, el.getBoundingClientRect().top])
  const before = await position()
  await details()
  await remove.scrollIntoViewIfNeeded()
  await page.mouse.click(3, 3)
  await box.waitFor({ state: 'detached' })
  await tick(page)
  check(
    'W06-039',
    [before[0] > 0, await position(), await panel.isVisible(), await active(trigger)],
    [true, before, true, true],
  )
}

// Keep a second card so a response for a different target cannot appear as a successful redraw.
export async function updates(t, connection, getTarget) {
  const { page, panel, row, box, status, target, details, writes } = await connection(t, {
    others: [getTarget('peer')],
    keys: { savedPassword: { revision: 'synthetic-revision' } },
  })
  await takePolls(page)
  const reconnect = button(row, '连接')
  const close = button(box, '关闭连接详情')
  const peer = panel.locator('[data-environment-id=peer] .device-state')
  let lists = 0
  const requested = []
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (path === '/api/v2/targets' && request.method() === 'GET') lists++
    if (path === '/api/v2/targets/lab/reconnect' && request.method() === 'POST')
      requested.push(request.postDataJSON())
  })
  const redraw = async (action, next, verified) => {
    const before = lists
    target.connectionState = status.state = next
    if (verified) target.lastVerifiedAt = status.lastVerifiedAt = verified
    await Promise.all([page.waitForResponse('**/api/v2/targets'), action()])
    await row.locator('.device-state[data-state=' + next + ']').waitFor()
    if (verified) await row.getByText(/上次验证/).waitFor()
    check(
      'W06-044',
      [lists > before, await row.getAttribute('data-environment-id'), await peer.getAttribute('data-state')],
      [true, 'lab', 'offline'],
    )
  }
  await page.route(
    '**/targets/lab/reconnect',
    (route) => route.fulfill({ json: { ...status, state: 'online', targetId: 'peer' } }),
    { times: 1 },
  )
  await reconnect.click()
  await row.getByRole('alert').waitFor()
  check(
    'W06-044',
    [
      lists,
      await row.locator('.device-state').getAttribute('data-state'),
      await peer.getAttribute('data-state'),
    ],
    [0, 'offline', 'offline'],
  )
  await redraw(() => reconnect.click(), 'online')
  check(
    'W06-025',
    [
      requested.map((body) => keys(body)),
      requested.every(({ operationId: id }) => typeof id === 'string' && id.length > 0),
      new Set(requested.map((body) => body.operationId)).size,
      await reconnect.isDisabled(),
    ],
    [[['operationId'], ['operationId']], true, 2, true],
  )

  await details()
  await box.locator('.recovery-policy:enabled').waitFor()
  const before = lists
  status.operationId = 'operation-only'
  await Promise.all([page.waitForResponse('**/targets/lab/credentials'), advancePoll(page)])
  await tick(page)
  check(
    'W06-044',
    [lists - before, await box.locator('.connection-detail-state').getAttribute('data-state')],
    [0, 'online'],
  )
  await redraw(() => advancePoll(page), 'online', 100)
  await redraw(() => box.locator('.recovery-policy').selectOption('enabled'), 'online', 200)
  await close.click()
  await button(row, '断开').click()
  const confirm = page.getByRole('dialog', { name: '断开连接' })
  await confirm.waitFor()
  await redraw(() => button(confirm, '断开连接').click(), 'offline')
  await details()
  await box.getByText(/无需重新输入/).waitFor()
  await redraw(() => button(box, '验证并连接').click(), 'online', 300)
  check(
    'W06-044',
    writes.map(({ path }) => path),
    ['reconnect', 'recovery', 'disconnect', 'connect'],
  )
}

// These five browser cases cover the trigger and the absence of client-side reconnect or write replay.
// SSH eligibility, revocation, and actual recovery are separate service-level checks.
const authenticating = new WeakMap()
export function watchIdentity(page) {
  const requests = []
  authenticating.set(page, requests)
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (!path.startsWith('/api/v2/')) return
    if (request.method() === 'GET') {
      if (path === '/api/v2/auth/session') requests.push('read')
    } else {
      requests.push(
        path === '/api/v2/auth/login'
          ? 'login'
          : path === '/api/v2/auth/password'
            ? 'password'
            : 'unexpected',
      )
    }
  })
}
export async function loggedIn(page, workspace, state) {
  await tick(page)
  const trail = authenticating.get(page)
  check(
    'W06-174',
    [
      state.user === 'fixture-user',
      state.remember,
      await workspace.isVisible(),
      trail.filter((item) => item !== 'read'),
      trail.at(-1),
      await page.locator('[data-environment-id] .device-state[data-state=online]').count(),
    ],
    [true, false, true, ['login'], 'read', 0],
  )
}
export async function mustChange(page, workspace) {
  const trail = authenticating.get(page)
  check(
    'W06-175',
    [await workspace.count(), trail.filter((item) => item !== 'read'), trail.at(-1)],
    [0, ['login'], 'read'],
  )
}
export async function changed(page, workspace, initial) {
  await tick(page)
  const trail = authenticating.get(page)
  const id = initial ? 'W06-175' : 'W06-176'
  check(
    id,
    [
      trail.filter((item) => item !== 'read'),
      trail.at(-1),
      await page.getByLabel('当前密码', { exact: true }).count(),
      await workspace.isVisible(),
    ],
    [initial ? ['login', 'password'] : ['password'], 'read', 0, true],
  )
  trail.length = 0
}

async function channels(page) {
  return page.evaluate(() =>
    window.sockets.map((s) => [
      s.url === 'ws://' + location.host + '/api/v2/events',
      s.protocols.length === 2 && s.protocols[0] === 'codex-rc-v2' && s.protocols[1] === 'device.page',
      s.sent.map((frame) => frame.type),
    ]),
  )
}
export async function bound(page, seen) {
  check(
    'W06-177',
    [await channels(page), seen.during[0].visible, seen.during[1].scope],
    [
      [
        [
          true,
          true,
          ['workbench.visibility', 'transcript.subscribe', 'transcript.subscribe', 'transcript.subscribe'],
        ],
      ],
      true,
      { target: 'a', epoch: 'e', threadId: 't' },
    ],
  )
}
export async function rebound(page, seen) {
  const subscribed = ['workbench.visibility', 'transcript.subscribe']
  check(
    'W06-178',
    [await channels(page), seen.issues, seen.selected.map((s) => s.scope), seen.versions],
    [
      [
        [true, true, []],
        [true, true, subscribed],
        [true, true, [...subscribed, 'workbench.ping']],
      ],
      ['network', 'restart'],
      Array(2).fill({ target: 'a', epoch: 'e', threadId: 't' }),
      2,
    ],
  )
}
