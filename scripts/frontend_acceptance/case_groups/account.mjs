import { check } from './check.mjs'

const field = (root, name) => root.getByLabel(name, { exact: true })
const button = (root, name) => root.getByRole('button', { name, exact: true })
const heading = (root, name) => root.getByRole('heading', { name, exact: true })
const login = (page) => heading(page, '登录工作台').isVisible()
const posts = (calls) => calls.filter((c) => c.startsWith('POST '))
const keys = (value) => Object.keys(value).sort()
const inputShape = (control) =>
  control.evaluate((el) => [
    el.type,
    el.required,
    el.minLength,
    el.maxLength,
    el.getAttribute('autocomplete'),
  ])
const fresh = ['password', true, 12, 256, 'new-password']

export async function registration(page, user, calls) {
  check(
    'W03-001',
    [
      await heading(page, '注册普通账号').isVisible(),
      await user.inputValue(),
      await user.isEditable(),
      await button(page, '创建账号').isEnabled(),
      posts(calls),
    ],
    [true, 'fixture-login', true, true, []],
  )
}
export async function passwordPair(page, password, confirmation, expected) {
  const ids = (await field(page, '当前密码').count())
    ? (await page.getByRole('dialog', { name: '修改密码', exact: true }).count())
      ? ['W03-095', 'W03-096']
      : ['W03-090', 'W03-091']
    : (await field(page, '管理员恢复码').count())
      ? ['W03-040', 'W03-041']
      : (await field(page, '恢复方式').count())
        ? ['W03-031', 'W03-032']
        : (await field(page, '一次性凭据').count())
          ? (await field(page, '用户名').isEditable())
            ? ['W03-050', 'W03-052']
            : ['W03-049', 'W03-051']
          : ['W03-013', 'W03-014']
  const [a, b] = ids
  check(a, [await inputShape(password), (await password.inputValue()) === expected], [fresh, true])
  const mismatch = page.getByRole('alert').filter({ hasText: /两次新密码输入不一致/ })
  check(
    b,
    [
      await inputShape(confirmation),
      (await confirmation.inputValue()) === expected + '-other',
      await mismatch.isVisible(),
    ],
    [fresh, true, true],
  )
}
export async function currentField(initial, current) {
  const id = initial ? 'W03-089' : 'W03-094'
  check(
    id,
    [await inputShape(current), (await current.inputValue()).length > 0],
    [['password', true, -1, 512, 'current-password'], true],
  )
}
const loginReads = new WeakMap()
const reauthenticated = new WeakMap()
export async function watchChange(page, initial, calls) {
  if (initial) return
  reauthenticated.set(
    page,
    page.waitForResponse('**/api/v2/auth/session').then(
      (r) => r.ok(),
      () => false,
    ),
  )
  loginReads.set(page, calls.filter((c) => c === 'GET auth/session').length)
  await page.evaluate(() => {
    const channel = new BroadcastChannel('codex-rc.login')
    window.sawPasswordNotice = false
    channel.onmessage = (event) => {
      window.sawPasswordNotice = event.data === 'check'
      channel.close()
    }
  })
}
export async function change(page, initial, request, calls) {
  if (initial) return
  await page.waitForFunction(() => window.sawPasswordNotice)
  const verified = await reauthenticated.get(page)
  check(
    'W03-097',
    [
      request.method(),
      keys(request.postDataJSON()),
      posts(calls),
      verified && calls.filter((c) => c === 'GET auth/session').length > loginReads.get(page),
      await page.getByRole('dialog', { name: '修改密码' }).count(),
      await page.locator('.workspace').isVisible(),
      await page.evaluate(() => window.sawPasswordNotice),
    ],
    ['POST', ['currentPassword', 'newPassword', 'remember'], ['POST auth/password'], true, 0, true, true],
  )
}
export async function recoverySelection(out) {
  check(
    'W03-018',
    await out.evaluate((el) => [
      document.activeElement === el,
      el.readOnly,
      el.value.length > 0,
      el.selectionStart === 0,
      el.selectionEnd === el.value.length,
    ]),
    [true, true, true, true, true],
  )
}
export async function challenge(question, value) {
  const id = { 'imaginary-place': 'W03-027', 'imaginary-character': 'W03-028', 'personal-phrase': 'W03-029' }[
    value
  ]
  check(
    id,
    [await question.inputValue(), await question.locator('option:checked').getAttribute('value')],
    [value, value],
  )
}
const expectedInput = { code: [true, false, false], question: [false, true, true], both: [true, true, true] }
const fields = async (page) =>
  Promise.all(['恢复码', '辅助问题', '找回答案'].map((name) => field(page, name).isVisible()))
export async function recoveryFields(page, method) {
  const id = { code: 'W03-022', question: 'W03-023', both: 'W03-024' }[method]
  check(id, [await field(page, '恢复方式').inputValue(), await fields(page)], [method, expectedInput[method]])
}
const methodKeys = {
  code: ['code', 'password', 'username'],
  question: ['answer', 'password', 'question', 'username'],
  both: ['answer', 'code', 'password', 'question', 'username'],
}
export async function recover(page, method, request, password) {
  const id = { code: 'W03-033', question: 'W03-034', both: 'W03-036' }[method]
  const body = request.postDataJSON()
  check(
    id,
    [
      request.method(),
      keys(body),
      body.username === 'fixture-user',
      body.password === password,
      method === 'question' || body.code?.trim() === body.code,
      method === 'code' || body.question === 'personal-phrase',
      await login(page),
      await fields(page),
      await field(page, '新密码').count(),
    ],
    ['POST', methodKeys[method], true, true, true, true, true, [false, false, false], 0],
  )
}
export async function combined(page, request, calls) {
  const body = request.postDataJSON()
  check('W03-021', [body.username, body.username === body.username.trim()], ['fixture', true])
  await heading(page, '登录工作台').waitFor()
  check(
    'W03-035',
    [
      keys(body),
      body.question,
      !!body.answer,
      !!body.code,
      posts(calls),
      await field(page, '新密码').count(),
    ],
    [methodKeys.both, 'imaginary-character', true, true, ['POST auth/recover'], 0],
  )
}
const resetModes = new WeakMap()
export async function recoveryStart(page, selfService) {
  resetModes.set(page, [
    await field(page, '恢复方式').isVisible(),
    await field(page, '管理员恢复码').isVisible(),
    await heading(page, selfService ? '找回密码' : '管理员恢复码').isVisible(),
  ])
}
export async function recoveryCancel(page, selfService, calls) {
  const id = selfService ? 'W03-037' : 'W03-044'
  check(
    id,
    [
      resetModes.get(page),
      await login(page),
      await button(page, '返回登录').count(),
      await field(page, '管理员恢复码').count(),
      posts(calls),
    ],
    [[selfService, !selfService, true], true, 0, 0, []],
  )
}
export async function adminEntry(page, state, calls, request) {
  const received = request.postDataJSON()
  check('W03-038', [received.username, received.purpose], ['fixture-user', 'recovery'])
  check(
    'W03-043',
    [
      request.method(),
      received.purpose,
      await login(page),
      await page.locator('.workspace').count(),
      posts(calls),
    ],
    ['POST', 'recovery', true, 0, ['POST auth/account-tickets/consume']],
  )
  // The login fixture starts with both capabilities. The last round kept only tickets.
  const before = posts(calls).length
  state.session = { accountTickets: false, accountRecovery: false }
  await page.reload()
  await heading(page, '登录工作台').waitFor()
  check(
    'W03-004',
    [
      resetModes.get(page),
      await button(page, '忘记密码').count(),
      await field(page, '管理员恢复码').count(),
      posts(calls).length,
    ],
    [[false, true, true], 0, 0, before],
  )
}
export async function adminWrite(page, request, calls) {
  await heading(page, '登录工作台').waitFor()
  const body = request.postDataJSON()
  check(
    'W03-042',
    [
      keys(body),
      body.purpose,
      body.code === body.code.trim(),
      posts(calls),
      await field(page, '新密码').count(),
    ],
    [['code', 'password', 'purpose', 'username'], 'recovery', true, ['POST auth/account-tickets/consume'], 0],
  )
}
export async function invitationStart(page, directed, user, name, code) {
  const id = directed ? 'W03-008' : 'W03-009'
  check(
    id,
    [
      new URL(page.url()).hash,
      await user.inputValue(),
      await user.isEditable(),
      await heading(page, '接受注册邀请').isVisible(),
    ],
    ['', name, !directed, true],
  )
  const ticket = field(page, '一次性凭据')
  const credential = directed ? 'W03-047' : 'W03-048'
  check(
    credential,
    [
      await ticket.isEditable(),
      (await ticket.inputValue()) === code,
      await ticket.getAttribute('autocomplete'),
    ],
    [true, true, 'one-time-code'],
  )
}
export async function invitationCancel(page, directed, calls) {
  const id = directed ? 'W03-057' : 'W03-058'
  check(
    id,
    [await login(page), await field(page, '一次性凭据').count(), new URL(page.url()).hash, posts(calls)],
    [true, 0, '', []],
  )
}
export async function acceptInvitation(page, directed, request, name, code) {
  const id = directed ? 'W03-055' : 'W03-056'
  const body = request.postDataJSON()
  check(
    id,
    [
      keys(body),
      body.purpose,
      body.username === (directed ? name : 'fixture-open'),
      body.code === code + 'X',
      await login(page),
      await field(page, '一次性凭据').count(),
      await page.locator('.workspace').count(),
    ],
    [['code', 'password', 'purpose', 'username'], 'invite', true, true, true, 0, 0],
  )
}

const active = (el) => el.evaluate((node) => document.activeElement === node)
const avatar = (page) => page.getByRole('button', { name: /用户账户菜单$/ })
export async function move(menu, key) {
  const [id, label] = {
    ArrowDown: ['W03-066', '用户资料'],
    ArrowUp: ['W03-067', '退出登录'],
    Home: ['W03-068', '用户资料'],
    End: ['W03-069', '退出登录'],
  }[key]
  const expected = menu.getByRole('menuitem', { name: label, exact: true })
  check(id, [await menu.isVisible(), await expected.isEnabled(), await active(expected)], [true, true, true])
}
export async function returnToAvatar(trigger, menu, how) {
  const id = { trigger: 'W03-063', Tab: 'W03-071', 'Shift+Tab': 'W03-072' }[how]
  if (!id) return
  check(id, [await menu.count(), await trigger.isVisible(), await active(trigger)], [0, true, true])
}
export async function touchMenu(trigger, menu) {
  check(
    'W03-140',
    [
      await active(trigger),
      await trigger.isVisible(),
      await menu.count(),
      await trigger.locator('xpath=ancestor::*[contains(@class,"rail-drawer")]').isVisible(),
    ],
    [true, true, 0, true],
  )
}
export async function touchProfile(page, box) {
  check(
    'W03-076',
    [
      page.viewportSize(),
      await box.isVisible(),
      await page.locator('.rail-drawer:visible').count(),
      await page.getByRole('menu').count(),
    ],
    [{ width: 390, height: 844 }, true, 0, 0],
  )
}
export async function changePanel(page, name, box) {
  if (name !== '修改密码') return
  check(
    'W03-084',
    [
      await box.isVisible(),
      await active(field(box, '当前密码')),
      await page.getByRole('dialog', { name: '用户资料' }).count(),
    ],
    [true, true, 0],
  )
}
export async function cycle(name, forward, control) {
  const id = {
    用户资料: ['W03-083', 'W03-082'],
    修改密码: ['W03-106', 'W03-105'],
    找回设置: ['W03-127', 'W03-126'],
  }[name][Number(forward)]
  check(id, [await active(control), await control.isVisible(), await control.isEnabled()], [true, true, true])
}
export async function observeEscape(page) {
  await page.evaluate(() => {
    window.seenEscape = false
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') window.seenEscape = true
    })
  })
}
export async function escapePanel(page, name, box) {
  if (name === '用户资料') return
  const id = name === '修改密码' ? 'W03-103' : 'W03-124'
  check(
    id,
    [
      await box.count(),
      await page.evaluate(() => window.seenEscape),
      await page.locator('.workspace').isVisible(),
    ],
    [0, false, true],
  )
}
export async function closeProfile(page, name, box) {
  if (name !== '用户资料') return
  check(
    'W03-079',
    [await box.count(), await active(avatar(page)), await page.getByRole('menu').count()],
    [0, true, 0],
  )
}
const retained = new WeakMap()
export async function draggedOutside(box) {
  retained.set(box, await box.isVisible())
}
export async function backdrop(name, box) {
  const id = { 用户资料: 'W03-081', 修改密码: 'W03-104', 找回设置: 'W03-125' }[name]
  check(id, [retained.get(box), await box.count()], [true, 0])
}
export async function mandatoryChange(page, request) {
  const body = request.postDataJSON()
  check(
    'W03-093',
    [
      request.method(),
      keys(body),
      body.remember,
      await page.locator('.workspace').isVisible(),
      await field(page, '当前密码').count(),
    ],
    ['POST', ['currentPassword', 'newPassword', 'remember'], true, true, 0],
  )
}
export async function preferencesMode(mode, box) {
  if (mode !== 'code') return
  check(
    'W03-108',
    [
      await field(box, '找回方式').inputValue(),
      await field(box, '辅助问题').count(),
      await field(box, '找回答案').count(),
    ],
    ['code', 0, 0],
  )
}
export async function preferencesQuestion(value, question, save) {
  const id = { 'imaginary-place': 'W03-112', 'imaginary-character': 'W03-113', 'personal-phrase': 'W03-114' }[
    value
  ]
  check(
    id,
    [
      await question.inputValue(),
      await question.locator('option:checked').getAttribute('value'),
      await save.isEnabled(),
    ],
    [value, value, true],
  )
}
export async function preferencesSaved(box, body, mode, state) {
  if (mode === 'both') return
  const id = mode === 'question' ? 'W03-117' : 'W03-116'
  const code = field(box, '恢复码')
  const hasCode = (await code.count()) === 1
  const question = mode === 'question'
  check(
    id,
    [
      keys(body),
      state.method,
      await box
        .getByText(question ? '当前方式 仅辅助问题' : '当前方式 仅恢复码', { exact: true })
        .isVisible(),
      hasCode,
      hasCode
        ? await code.evaluate((el) => el.readOnly && el.value.length > 0)
        : (await field(box, '找回答案').inputValue()) === '',
    ],
    [question ? ['answer', 'method', 'question'] : ['method'], mode, true, !question, true],
  )
}
export async function modified(page, key, href, calls) {
  const id = { ctrlKey: 'W03-131', metaKey: 'W03-132', shiftKey: 'W03-133', altKey: 'W03-134' }[key]
  check(
    id,
    [
      href,
      await login(page),
      await field(page, '用户名').inputValue(),
      await field(page, '新密码').count(),
      posts(calls),
    ],
    ['/?register=1', true, 'fixture-existing', 0, []],
  )
}
const hiddenByMode = new WeakMap()
export async function hiddenInput(page, field) {
  const previous = hiddenByMode.get(page) ?? []
  previous.push(await field.count())
  hiddenByMode.set(page, previous)
}
export async function restoredInput(page, method, code, question, answer) {
  check(
    'W03-136',
    [hiddenByMode.get(page)?.[0], await method.inputValue(), (await code.inputValue()) === 'fixture-code'],
    [0, 'both', true],
  )
  check(
    'W03-137',
    [
      hiddenByMode.get(page)?.[1],
      await method.inputValue(),
      await question.inputValue(),
      (await answer.inputValue()) === 'fixture long recovery answer',
    ],
    [0, 'both', 'personal-phrase', true],
  )
}
export async function failedPreferences(box) {
  const input = field(box, '找回方式')
  check(
    'W03-143',
    [
      await input.inputValue(),
      await input.isEnabled(),
      await button(box, '保存找回设置').isEnabled(),
      await box.getByText('当前方式 未核验', { exact: true }).isVisible(),
      await box.getByRole('alert').isVisible(),
    ],
    ['code', true, true, true, true],
  )
}
export async function watchCopy(page) {
  await page.evaluate(() => {
    const original = document.execCommand
    window.copyProbes = []
    document.execCommand = function (command) {
      const control = document.activeElement
      window.copyProbes.push([
        command,
        control.tagName,
        control.readOnly,
        control.value.length > 0,
        control.selectionStart === 0,
        control.selectionEnd === control.value.length,
      ])
      return original.call(document, command)
    }
  })
}
const declinedCopy = new WeakMap()
export async function failedCopy(page, copy) {
  declinedCopy.set(page, [
    await copy.isVisible(),
    await field(page, '恢复码').isVisible(),
    await page.locator('body > textarea').count(),
  ])
}
export async function retriedCopy(page, personal) {
  const id = personal ? 'W03-147' : 'W03-146'
  const attempt = ['copy', 'TEXTAREA', true, true, true, true]
  check(
    id,
    [
      declinedCopy.get(page),
      await page.evaluate(() => window.copyProbes),
      await page.locator('body > textarea').count(),
      await button(page, '已复制').isVisible(),
    ],
    [[true, true, 0], [attempt, attempt], 0, true],
  )
}

export async function expiredPassword(page, initial, panel, count, reads) {
  const id = initial ? 'W03-169' : 'W03-100'
  check(
    id,
    [count, reads > 0, await login(page), await panel.count(), await page.locator('.workspace').count()],
    [1, true, true, 0, 0],
  )
}
export async function refusal(page, panel, initial, status, detail, sent, reads) {
  const [id, expected] = {
    '请在直连可信局域网完成初始密码设置。': ['W03-174', 403],
    '当前密码不正确。': [initial ? 'W03-175' : 'W03-178', 403],
    '新密码不能与当前密码或用户名相同。': [initial ? 'W03-176' : 'W03-179', 422],
    '登录尝试过多，请稍候。': [initial ? 'W03-177' : 'W03-180', 429],
  }[detail]
  check(
    id,
    [
      status,
      await panel.getByRole('alert').innerText(),
      await button(panel, '修改密码').isEnabled(),
      await page.locator('.workspace').count(),
      await login(page),
      sent,
      reads,
    ],
    [expected, detail, true, initial ? 0 : 1, false, 1, 0],
  )
}
const sessionAfterUpdate = new WeakMap()
export async function watchUnissued(page) {
  const reads = []
  sessionAfterUpdate.set(page, reads)
  page.on('request', (request) => {
    if (request.method() !== 'GET') return
    const path = new URL(request.url()).pathname
    if (path === '/api/v2/deployment' || path === '/api/v2/auth/session') reads.push(path)
  })
}
export async function unissued(page, initial, panel, count) {
  if (!initial) return
  check(
    'W03-170',
    [
      await panel.getByRole('alert').innerText(),
      await panel.isVisible(),
      await login(page),
      count,
      sessionAfterUpdate.get(page),
    ],
    ['密码已更新，请使用新密码重新登录。', true, false, 1, []],
  )
}
export async function afterReload(page, initial, panel, count) {
  const id = initial ? 'W03-172' : 'W03-173'
  const requests = sessionAfterUpdate.get(page)
  check(
    id,
    [
      await login(page),
      await panel.count(),
      (await field(page, '密码').inputValue()).length,
      count,
      requests.includes('/api/v2/deployment'),
      requests.includes('/api/v2/auth/session'),
    ],
    [true, 0, 0, 1, true, true],
  )
}
export async function ticketTimeout(page, flow, method, submit, name, pass, confirm, username) {
  const id = {
    register: 'W03-148',
    recover: { code: 'W03-149', question: 'W03-150', both: 'W03-151' }[method],
    'admin-recovery': 'W03-152',
    invite: username ? 'W03-153' : 'W03-154',
  }[flow]
  const endpoint =
    'POST auth/' + (['invite', 'admin-recovery'].includes(flow) ? 'account-tickets/consume' : flow)
  const hasCode = flow !== 'register' && method !== 'question'
  const code = field(page, flow === 'recover' ? '恢复码' : flow === 'invite' ? '一次性凭据' : '管理员恢复码')
  const hasAnswer = method === 'question' || method === 'both'
  const answer = field(page, '找回答案')
  check(
    id,
    {
      calls: await page.evaluate(() => [received, closedReads, deadlines, calls.length]),
      username: await name.inputValue(),
      editable: await name.isEditable(),
      method: flow === 'recover' ? await field(page, '恢复方式').inputValue() : null,
      code: hasCode ? (await code.inputValue()) === 'example-only' : await code.count(),
      answer: hasAnswer ? (await answer.inputValue()).length : await answer.count(),
      question: hasAnswer ? await field(page, '辅助问题').inputValue() : null,
      empty: (await pass.inputValue()).length + (await confirm.inputValue()).length,
      alert: /核对操作结果/.test(await page.getByRole('alert').innerText()),
      enabled: await submit.isEnabled(),
    },
    {
      calls: [[endpoint], [endpoint], [15000], 0],
      username: 'sample',
      editable: flow !== 'invite' || !username,
      method: method ?? null,
      code: hasCode ? true : 0,
      answer: 0,
      question: hasAnswer ? 'personal-phrase' : null,
      empty: 0,
      alert: true,
      enabled: true,
    },
  )
}
export async function replaced(page) {
  const endpoint = 'POST auth/account-tickets/consume'
  check(
    'W03-155',
    [
      await page.evaluate(() => [received, closedReads, calls.length]),
      await field(page, '用户名').inputValue(),
      await page.getByRole('alert').count(),
      await button(page, '设置密码').isEnabled(),
      (await field(page, '新密码').inputValue()).length,
    ],
    [[[endpoint], [endpoint], 0], 'bravo', 0, true, 0],
  )
}
export async function preferencesTimeout(page, mode, save, alert) {
  check(
    'W03-156',
    [
      await page.evaluate(() => [deadlines, closedReads, received]),
      await mode.inputValue(),
      await mode.isEnabled(),
      await save.isEnabled(),
      /fixture deadline/.test(await alert.innerText()),
    ],
    [[[20000], ['GET auth/recovery-settings'], ['GET auth/recovery-settings']], 'code', true, true, true],
  )
}
const position = new WeakMap()
export async function accountPosition(menu, delta) {
  position.set(menu, [await menu.evaluate((el) => el.style.left), delta])
}
export async function closedPosition(menu, delta) {
  check('W03-158', [position.get(menu), await menu.count(), delta], [['134px', 1], 0, 0])
}
export async function authenticated(page, initial, calls, workspace, first) {
  if (initial) return
  const id = first ? 'W03-166' : 'W03-168'
  const url = new URL(page.url())
  check(
    id,
    [
      url.hash,
      url.search,
      await workspace.isVisible(),
      await heading(page, '接受注册邀请').count(),
      await heading(page, '注册普通账号').count(),
      await field(page, '一次性凭据').count(),
      posts(calls).filter((c) => c.startsWith('POST auth/')),
    ],
    ['', '?view=source&register=1', true, 0, 0, 0, []],
  )
}
export async function identityRetry(page, invited, how, response, calls) {
  const id = invited ? (how === 'click' ? 'W03-181' : 'W03-182') : how === 'click' ? 'W03-184' : 'W03-185'
  const url = new URL(page.url())
  check(
    id,
    [
      url.pathname,
      url.hash,
      url.search,
      response.ok(),
      response.request().method(),
      await login(page),
      await heading(page, '接受注册邀请').count(),
      await heading(page, '注册普通账号').count(),
      posts(calls),
    ],
    ['/login', '', invited ? '?keep=1' : '?keep=1&register=1', true, 'GET', true, 0, 0, []],
  )
}
export async function retryReload(page, invited, calls) {
  const id = invited ? 'W03-183' : 'W03-186'
  const url = new URL(page.url())
  check(
    id,
    [
      url.hash,
      url.search,
      await login(page),
      await heading(page, '接受注册邀请').count(),
      await heading(page, '注册普通账号').isVisible(),
      await field(page, '一次性凭据').count(),
      posts(calls),
    ],
    ['', '?keep=1', invited, 0, !invited, 0, []],
  )
}
export async function earlyInvite(page, calls, fragment, reloaded) {
  const id = reloaded ? 'W03-188' : 'W03-187'
  check(
    id,
    [
      await login(page),
      await heading(page, '接受注册邀请').isVisible(),
      new URL(page.url()).hash === (reloaded ? '' : fragment),
      reloaded
        ? (await field(page, '用户名').inputValue()) === 'example'
        : (await field(page, '一次性凭据').count()) === 0,
      posts(calls),
    ],
    [!reloaded, reloaded, true, true, []],
  )
}
