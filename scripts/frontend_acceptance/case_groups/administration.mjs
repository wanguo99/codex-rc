import { check } from './check.mjs'

const field = (root, name) => root.getByLabel(name, { exact: true })
const button = (root, name) => root.getByRole('button', { name, exact: true })
const active = (el) => el.evaluate((node) => document.activeElement === node)
const keys = (value) => Object.keys(value).sort()

export async function panelToggled(title, panel, opener) {
  if (title !== '用户管理') return
  check('W04-002', [await panel.count(), await opener.isVisible(), await active(opener)], [0, true, true])
}
export async function panelEscaped(title, panel, escaped) {
  if (title !== '用户管理') return
  check('W04-006', [await panel.count(), escaped], [0, 0])
}
export async function mobileClose(title, panel, how, opener, page) {
  if (title !== '用户管理') return
  const id = how === 'close' ? 'W04-106' : 'W04-107'
  check(
    id,
    [
      await panel.count(),
      await active(opener),
      await page.getByRole('dialog', { name: '导航侧栏' }).count(),
      await page.locator('.sessions').evaluate((el) => el.inert),
    ],
    [0, true, 0, false],
  )
}
export async function mobileCycle(panel, control, forward) {
  const id = forward ? 'W04-008' : 'W04-009'
  check(
    id,
    [
      await active(control),
      await control.isEnabled(),
      await panel.evaluate((el) => el.contains(document.activeElement)),
      panel.page().viewportSize().width,
    ],
    [true, true, true, 390],
  )
}
export async function selectedTab(tab, key, panel) {
  const [id, label] = {
    ArrowLeft: ['W04-015', '创建用户'],
    ArrowRight: ['W04-016', '用户列表'],
    Home: ['W04-017', '用户列表'],
    End: ['W04-018', '创建用户'],
  }[key]
  const current = tab(label)
  check(
    id,
    [
      await active(current),
      await current.getAttribute('aria-selected'),
      await panel.locator('[role="tab"][aria-selected=true]').count(),
    ],
    [true, 'true', 1],
  )
}

export async function cancelledRole(who, role, old, writes) {
  if (who !== 'alternate') return
  check('W04-025', [old, await role.inputValue(), writes.length], ['admin', 'admin', 0])
}
export async function selectedToggle(who, dialog, writes) {
  const id = who === 'guest' ? 'W04-029' : 'W04-030'
  check(
    id,
    [dialog, writes.length],
    [['confirm', who === 'guest' ? '禁用此账号并撤销其登录设备？' : '重新启用此账号？'], 0],
  )
}
export async function cancelledToggle(who, control, writes) {
  const id = who === 'guest' ? 'W04-033' : 'W04-034'
  check(
    id,
    [await control.inputValue(), await control.locator('option[value=toggle]').innerText(), writes.length],
    ['', who === 'guest' ? '禁用' : '启用', 0],
  )
}
export async function offboardPrompt(dialog, guest, writes) {
  check(
    'W04-035',
    [
      dialog[0],
      /不删除 Codex 会话历史/.test(dialog[1]),
      /输入用户名确认/.test(dialog[1]),
      await guest.locator('option[value=delete]').isEnabled(),
      writes.length,
    ],
    ['prompt', true, true, true, 0],
  )
}
export async function cancelledRemoval(guest, writes) {
  check('W04-036', [await guest.inputValue(), await guest.isEnabled(), writes.length], ['', true, 0])
}
export async function cancelledRecovery(guest, panel, writes) {
  check(
    'W04-041',
    [await guest.inputValue(), await panel.locator('input[readonly]').count(), writes.length],
    ['', 0, 0],
  )
}
export async function watchReset(temp) {
  await temp.evaluate((el) => {
    window.clickedReset = false
    el.form.addEventListener('click', (e) => {
      window.clickedReset = e.detail > 0
    })
  })
}
export async function resetPrompt(panel, dialog, writes) {
  if (!(await panel.page().evaluate(() => window.clickedReset))) return
  check(
    'W04-044',
    [dialog, await panel.getByText(/重设会撤销旧设备登录和找回凭据/).isVisible(), writes.length],
    [['confirm', '重设 guest 的密码并撤销其所有登录设备？'], true, 0],
  )
}
export async function switchReset(panel, actions, password, writes) {
  const available = await actions('guest').locator('option[value=reset]').isEnabled()
  const forbidden = await actions('disabled').locator('option[value=reset]').isDisabled()
  await password.fill('synthetic switch only')
  await actions('other').selectOption('reset')
  const empty =
    (await password.inputValue()) === '' &&
    (await panel.getByRole('heading', { name: '重设 other 的临时密码' }).isVisible())
  await actions('guest').selectOption('reset')
  check(
    'W04-042',
    [
      available,
      forbidden,
      empty,
      (await password.inputValue()) === '',
      await panel.getByRole('heading', { name: '重设 guest 的临时密码' }).isVisible(),
      writes.length,
    ],
    [true, true, true, true, true, 0],
  )
}
export async function namedConfirmation(page, row, trace) {
  const control = field(row, 'paused 的操作')
  const submitted = []
  const record = (request) => {
    if (request.method() !== 'GET') submitted.push(request.method())
  }
  page.on('request', record)
  try {
    let prompted = false
    page.once('dialog', (dialog) => {
      prompted = dialog.type() === 'prompt' && dialog.message().includes('输入用户名确认')
      return dialog.accept('paused ')
    })
    await control.selectOption('delete')
    check(
      'W04-037',
      [
        prompted,
        submitted.length,
        trace.length,
        await control.inputValue(),
        await row.getByText('已启用', { exact: true }).isVisible(),
      ],
      [true, 0, 3, '', true],
    )
    let confirmed = false
    page.once('dialog', (dialog) => {
      confirmed = dialog.type() === 'confirm' && dialog.message().includes('禁用此账号')
      return dialog.accept()
    })
    await control.selectOption('toggle')
    await row.getByText('已禁用', { exact: true }).waitFor()
    check(
      'W04-031',
      [confirmed, submitted, trace.slice(3), await control.inputValue()],
      [true, ['PATCH'], [['PATCH', { enabled: false }], 'list'], ''],
    )
  } finally {
    page.off('request', record)
  }
}
export async function selfChange(how, login, panel, writes) {
  const [id, path, fields] = {
    role: ['W04-049', 'users/fixture/role', ['platformRole']],
    toggle: ['W04-050', 'users/fixture', ['enabled']],
    delete: ['W04-051', 'users/fixture/offboard', []],
    reset: ['W04-052', 'users/fixture/temporary-password', ['password']],
  }[how]
  const { value } = writes[0]
  check(
    id,
    [
      writes.length,
      writes[0].path,
      keys(value),
      value.enabled ?? null,
      value.platformRole ?? null,
      await login.isVisible(),
      await panel.count(),
    ],
    [1, path, fields, how === 'toggle' ? false : null, how === 'role' ? 'user' : null, true, 0],
  )
}
export async function touchTab(tab, name, password, create, action) {
  const id = create ? 'W04-104' : 'W04-105'
  check(
    id,
    [
      await tab(create ? '创建用户' : '用户列表').getAttribute('aria-selected'),
      await name.isVisible(),
      await action('ready').isVisible(),
      create ? await name.inputValue() : null,
      create ? (await password.inputValue()).length : await password.count(),
    ],
    ['true', create, !create, create ? 'fixture-new' : null, 0],
  )
}
export async function created(panel, name, writes) {
  check(
    'W04-115',
    [
      writes.length,
      writes[0].username,
      await name.inputValue(),
      await panel.getByLabel('用户角色').inputValue(),
    ],
    [1, 'fixture-create', '', 'user'],
  )
}
export async function directoryRead(page) {
  check(
    'W04-117',
    [
      await page.evaluate(() => [deadlines, received]),
      await page.getByText('正在读取…', { exact: true }).isVisible(),
      await page.locator('.ticket-row').count(),
    ],
    [[[15000], ['GET admin/users', 'GET admin/account-tickets', 'GET admin/open-invitations']], true, 0],
  )
}

const deliveries = new WeakMap()
export async function watchIssue(panel) {
  const page = panel.page()
  const events = []
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (request.method() === 'POST' && path.startsWith('/api/v2/admin/'))
      events.push(path.slice('/api/v2/admin/'.length))
    if (request.method() === 'GET' && path === '/api/v2/auth/session') events.push('identity')
  })
  deliveries.set(page, events)
  await page.evaluate(() => {
    window.exposedCredential = false
    new MutationObserver(() => {
      if (document.querySelector('.user-form input[readonly]')) window.exposedCredential = true
    }).observe(document.body, { childList: true, subtree: true })
  })
}
const rechecked = (panel) => {
  const events = deliveries.get(panel.page())
  return events.at(-1) === 'identity' && events.length >= 2
}
export async function recoveryIssued(panel, writes, tickets) {
  const issued = writes[0]
  check(
    'W04-040',
    [
      issued.path,
      issued.value,
      tickets.length,
      rechecked(panel),
      await panel.locator('input[readonly]').isVisible(),
    ],
    ['account-tickets', { username: 'guest', purpose: 'recovery' }, 1, true, true],
  )
}
export async function lostRole(panel, trigger, secret) {
  const page = panel.page()
  check(
    'W04-084',
    [
      rechecked(panel),
      await trigger.count(),
      await panel.count(),
      await secret.count(),
      await page.evaluate(() => window.exposedCredential),
    ],
    [true, 0, 0, 0, false],
  )
}
export async function generated(panel, role, target, via, writes, secret) {
  const id = target === 'admin' ? 'W04-078' : via === 'click' ? 'W04-072' : 'W04-076'
  check(
    id,
    [
      writes.at(-1),
      await role.inputValue(),
      rechecked(panel),
      await secret.isVisible(),
      await secret.evaluate((el) => el.readOnly && el.value.length > 0),
    ],
    [
      { path: 'users/generated', value: { username: 'synthetic-generated', platformRole: target } },
      'user',
      true,
      true,
      true,
    ],
  )
}
const kindOf = (fx) => {
  const last = fx.writes.at(-1)
  if (last.path === 'users/generated') return 'generated'
  if (last.value.purpose === 'recovery') return 'recovery'
  return 'invite'
}
export async function selectedSecret(fx) {
  const id = { generated: 'W04-085', recovery: 'W04-086', invite: 'W04-087' }[kindOf(fx)]
  check(
    id,
    await fx.secret.evaluate((el) => [
      document.activeElement === el,
      el.readOnly,
      el.value.length > 0,
      el.selectionStart,
      el.selectionEnd === el.value.length,
    ]),
    [true, true, true, 0, true],
  )
}
export async function copiedSecret(fx, value) {
  const id = { generated: 'W04-088', recovery: 'W04-089', invite: 'W04-090' }[kindOf(fx)]
  check(
    id,
    [
      (await fx.page.evaluate(() => navigator.clipboard.readText())) === value,
      await button(fx.panel, '已复制').isVisible(),
      (await fx.secret.inputValue()) === value,
    ],
    [true, true, true],
  )
}
export async function adminRequest(selected, prompt, writes, prior, role) {
  const id = selected === 'manual' ? 'W04-073' : 'W04-074'
  check(
    id,
    [
      /创建新的平台管理员/.test(prompt),
      /不会获得他人的连接权限/.test(prompt),
      await role.inputValue(),
      writes.length - prior,
    ],
    [true, true, 'admin', 0],
  )
}
export async function submittedName(selected, name, writes) {
  const [id, path] = {
    manual: ['W04-066', 'users'],
    random: ['W04-067', 'users/generated'],
    invite: ['W04-068', 'account-tickets'],
  }[selected]
  const [resource, body] = writes.at(-1)
  check(id, [resource, await name.getAttribute('maxlength'), body.username], [path, '40', 'fixture-name'])
}

const durations = new WeakMap()
export async function initialDuration(control) {
  durations.set(control, await control.inputValue())
}
export async function issued(control, duration, directed, writes, secret) {
  const id = {
    300: 'W04-058',
    900: 'W04-059',
    3600: 'W04-060',
    21600: 'W04-061',
    86400: 'W04-062',
    259200: 'W04-063',
    604800: 'W04-064',
    2592000: 'W04-065',
  }[duration]
  const { path, value } = writes.at(-1)
  check(
    id,
    [durations.get(control), await control.inputValue(), value.expiresInSeconds],
    ['86400', String(duration), duration],
  )
  const submit = directed ? 'W04-082' : 'W04-083'
  const link = new URL(await secret.inputValue())
  const fragment = new URLSearchParams(link.hash.slice(1))
  check(
    submit,
    [
      path,
      keys(value),
      value.expiresInSeconds,
      value.username ?? null,
      value.purpose ?? null,
      fragment.get('account'),
      fragment.get('username'),
      !!fragment.get('code'),
      link.search,
    ],
    [
      directed ? 'account-tickets' : 'open-invitations',
      directed ? ['expiresInSeconds', 'purpose', 'username'] : ['expiresInSeconds'],
      duration,
      directed ? 'guest-new' : null,
      directed ? 'invite' : null,
      'invite',
      directed ? 'guest-new' : null,
      true,
      '',
    ],
  )
}
export async function shared(kind, directed, result, original, panel) {
  if (kind === 'ok') {
    const id = directed ? 'W04-094' : 'W04-095'
    const fragment = new URLSearchParams(new URL(original).hash.slice(1))
    check(
      id,
      [
        keys(result.shared),
        result.shared.title,
        result.shared.url === original,
        fragment.has('username'),
        result.text === 'fixture-unchanged',
      ],
      [['title', 'url'], 'Codex RC 注册邀请', true, directed, true],
    )
  } else if (kind === 'cancel') {
    check(
      'W04-097',
      [
        result.shared.url === original,
        result.text === 'fixture-unchanged',
        await button(panel, '已复制').count(),
      ],
      [true, true, 0],
    )
  } else if (kind === 'reject' || kind === 'absent') {
    check(
      'W04-096',
      [!!result.shared, result.text === original, await button(panel, '已复制').isVisible()],
      [kind === 'reject', true, true],
    )
  }
}
export async function revoked(ticket, rows, reads, writes) {
  const id = ticket === 'named' ? 'W04-100' : 'W04-101'
  check(
    id,
    [
      writes.at(-1),
      await rows.count(),
      reads.slice(-3),
      await rows.filter({ hasText: ticket === 'named' ? 'guest' : '由受邀者设置用户名' }).count(),
    ],
    [
      ['account-tickets/' + ticket, null],
      ticket === 'named' ? 0 : 1,
      ['users', 'account-tickets', 'open-invitations'],
      0,
    ],
  )
}
