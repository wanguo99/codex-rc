// Every edit uses an actual workspace control. Readbacks carry only this login's device ID.
// A reply blocked at an earlier step cannot validate a later action.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
import { isDeepStrictEqual as same } from 'node:util'

const appearance = api + 'appearance'
let preference, target, data, device
const ids = new Set()
function permit(request) {
  if (!preference || request.headers()['x-rc-device'] !== device) return false
  if (request.method() === 'PUT' && request.url() === appearance) {
    const { settings, revision } = request.postDataJSON()
    return (
      Number.isInteger(revision) &&
      settings.mutedSessions.every(({ target: t, threadId }) => t === target.id && ids.has(threadId))
    )
  }
  if (request.method() !== 'PATCH' || request.url() !== preference) return false
  const { data: d, connectionEpoch, scope, revision } = request.postDataJSON()
  return (
    connectionEpoch === data.epoch &&
    scope === data.scope &&
    Number.isInteger(revision) &&
    Object.keys(d).sort().join() === 'manualOrder,pins,seen' &&
    [...d.pins, ...d.manualOrder, ...Object.keys(d.seen)].every((id) => ids.has(id))
  )
}

async function run(page, writes, activate, requireArchive = false) {
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const saved = row('history'),
    current = row('current'),
    archived = row('archived')
  const initial = page.waitForResponse(api + 'targets')
  const first = page.waitForResponse(
    (r) => r.url().includes('/threads?') && new URL(r.url()).searchParams.get('archived') === 'false',
  )
  const preferences = page.waitForResponse((r) => r.url().endsWith('/preferences'))
  const settings = page.waitForResponse(appearance)
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  device = deviceId
  target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  preference = base + '/preferences'
  data = await (await preferences).json()
  let config = await (await settings).json()
  await saved.waitFor()
  const saveId = await saved.getAttribute('data-thread-id')
  const liveId = await current.getAttribute('data-thread-id')
  ids.add(saveId)
  ids.add(liveId)
  check(
    'FE4.preferences.open',
    !!saveId &&
      !!liveId &&
      saveId !== liveId &&
      !!deviceId &&
      data.targetId === target.id &&
      !!data.epoch &&
      !!data.scope &&
      data.writable &&
      data.revision === 0 &&
      config.revision === 0 &&
      writes.length === 1,
    '当前目标和两条独立会话读取到可写偏好，账户与设备标识有效',
  )
  const observe = (url, method) =>
    page.waitForResponse((r) => r.url() === url && r.request().method() === method)
  async function read(url) {
    return page.evaluate(
      async ({ url, deviceId }) => {
        const r = await fetch(url, { headers: { 'x-rc-device': deviceId } })
        if (!r.ok) throw Error()
        return r.json()
      },
      { url, deviceId },
    )
  }
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const rust = mode === 'rust'
  const more = button(page, '当前会话更多操作')
  const action = (type) => menu.getByRole('region', { name: type, exact: true })
  async function trigger(el, key) {
    if (!key) return activate(el)
    await el.focus()
    if (!(await el.evaluate((n) => n === document.activeElement))) throw Error()
    await page.keyboard.press(key)
  }
  async function pin(id, entry, thread, enabled, section, key) {
    let el
    if (section) {
      await activate(more)
      el = button(action(section), enabled ? '置顶会话' : '取消置顶')
    } else {
      await activate(entry.locator('.row-more'))
      el = button(entry, enabled ? '置顶' : '取消置顶')
    }
    await el.waitFor()
    if (section === '常用操作' && !config.settings.sessionMenuActions.includes('pin')) throw Error()
    const before = writes.length
    const delayed = id === 'W09-075' || id === 'W09-130'
    const held = Promise.withResolvers(),
      release = Promise.withResolvers()
    if (delayed)
      await page.route(preference, async (route) => {
        if (route.request().method() === 'PATCH') {
          held.resolve()
          await release.promise
        }
        await route.fallback()
      })
    const pending = observe(preference, 'PATCH')
    await trigger(el, key)
    if (delayed) {
      try {
        await held.promise
        await entry.locator('.row-quick-actions').waitFor({ state: 'detached' })
        const old = await read(preference)
        check(
          'W09-224',
          same(old, data) &&
            !(await entry.getByTitle('已置顶').count()) &&
            !(await more.count()) &&
            (await entry.locator('.row-more').evaluate((n) => document.activeElement === n)),
          'H074 在途，原行未提前跨组，焦点回到更多按钮，服务器仍为旧修订',
        )
        await activate(current.locator('.row-more'))
        const other = button(current, '置顶')
        await other.waitFor()
        check(
          'W09-101.busy',
          (await other.isDisabled()) && writes.length === before,
          '保存期间同账户第二行不能提交置顶',
        )
        await activate(current.locator('.row-more'))
      } finally {
        release.resolve()
      }
    }
    const response = await pending
    if (delayed) await page.unroute(preference)
    const body = response.request().postDataJSON()
    const result = await response.json()
    await menu.waitFor({ state: 'detached' })
    const indicator = entry.getByTitle('已置顶', { exact: true })
    await indicator.waitFor({ state: enabled ? 'attached' : 'detached' })
    const live = await read(preference)
    const expected = { ...data.data, pins: enabled ? [thread] : [] }
    const archive = entry === archived
    if (archive && (await sessionFilter(page, 'status').inputValue()) !== 'archived') throw Error()
    check(
      id,
      response.ok() &&
        writes.length === before + 1 &&
        body.revision === data.revision &&
        same(body.data, expected) &&
        same(result, live) &&
        same(result.data, expected) &&
        result.revision === data.revision + 1 &&
        result.epoch === data.epoch &&
        result.targetId === target.id &&
        result.scope === data.scope &&
        result.writable &&
        !(await entry.locator('.row-quick-actions').count()) &&
        (section ? await more.isVisible() : !(await more.count())),
      (archive ? '归档' : '普通') +
        (section || '行内') +
        (key || pointer) +
        (enabled ? '置顶' : '取消置顶') +
        '，同一原始编号、作用域及修订，回读与指示一致',
    )
    if (delayed)
      check(
        'W09-101.receipt',
        live.revision === data.revision + 1 &&
          live.scope === data.scope &&
          live.epoch === data.epoch &&
          live.targetId === target.id,
        '有效回执与重新读取匹配，只增长一次修订',
      )
    data = live
  }
  const pointer = narrow ? '轻触' : '点击'
  async function batch(id, kind) {
    const action = page.getByRole('combobox', { name: '批量操作', exact: true })
    await action.selectOption(kind)
    const entries = page.locator('.thread-entry')
    const order = await entries.evaluateAll((nodes) => nodes.map((n) => n.dataset.threadId))
    if (order.length !== 2 || !order.every((id) => ids.has(id))) throw Error()
    for (const entry of [entries.last(), entries.first()]) await activate(entry.locator('.thread-row'))
    if ((await entries.locator('input:checked').count()) !== 2) throw Error()
    const confirm = button(page, '确认（2）')
    await confirm.waitFor()
    const before = writes.length
    const pending = observe(preference, 'PATCH')
    await activate(confirm)
    const response = await pending
    const body = response.request().postDataJSON()
    const result = await response.json()
    await button(page, '确认（0）').waitFor()
    const live = await read(preference)
    const expected = { ...data.data, pins: kind === 'pin' ? order : [] }
    if (kind === 'seen') {
      const rows = (await (await first).json()).threads
      expected.seen = Object.fromEntries(
        rows.filter((r) => ids.has(r.id)).map((r) => [r.id, r.lastAgentVersion ?? null]),
      )
    }
    check(
      id,
      response.ok() &&
        writes.length === before + 1 &&
        body.revision === data.revision &&
        same(body.data, expected) &&
        same(result, live) &&
        same(result.data, expected) &&
        result.revision === data.revision + 1 &&
        result.epoch === data.epoch &&
        result.targetId === target.id &&
        result.scope === data.scope &&
        result.writable &&
        !(await entries.locator('input:checked').count()) &&
        !(await page.getByRole('region', { name: '批量操作结果' }).count()) &&
        (await entries.locator('[title="已置顶"]').count()) === (kind === 'pin' ? 2 : 0),
      pointer +
        '逆序选择两行，' +
        { pin: '按目录顺序置顶', unpin: '清除所选置顶', seen: '按对应回复版本或空值标记已读' }[kind] +
        '，H074 同修订提交一次、确认后清空选择，不生成管理回执',
    )
    data = live
  }
  const unsaved = '个人设置未确认保存，请重新打开设置核对。'
  async function mute(id, enabled, section, key) {
    if (section) {
      if (!(await menu.count())) await activate(more)
    } else await activate(saved.locator('.row-more'))
    const control = section
      ? button(action(section), '会话勿扰')
      : button(saved, enabled ? '勿扰' : '取消勿扰')
    await control.waitFor()
    if (section && (await control.getAttribute('aria-pressed')) !== String(!enabled)) throw Error()
    const before = writes.length
    const pending = observe(appearance, 'PUT')
    await trigger(control, key)
    const response = await pending
    const body = response.request().postDataJSON()
    const expected = enabled ? [{ target: target.id, threadId: saveId }] : []
    const state = rust ? !enabled : enabled
    const bell = saved.locator('[aria-label="已勿扰"]')
    if (rust) {
      await (section ? menu : page.locator('.thread-list'))
        .getByRole('alert')
        .filter({ hasText: unsaved })
        .waitFor()
    } else {
      await bell.waitFor({ state: state ? 'attached' : 'detached' })
    }
    const snapshot = await read(appearance)
    const menuUpdated = async () => {
      const toggles = menu.locator('[data-action="mute"]')
      await menu
        .locator('[data-action="mute"][aria-pressed="' + String(state) + '"]:enabled')
        .first()
        .waitFor()
      return (
        (await menu.isVisible()) &&
        (await toggles.evaluateAll(
          (nodes, expected) =>
            nodes.length > 0 && nodes.every((n) => n.getAttribute('aria-pressed') === expected),
          String(state),
        ))
      )
    }
    const requestOk =
      (section !== '常用操作' || config.settings.sessionMenuActions.includes('mute')) &&
      body.revision === config.revision &&
      same(body.settings.mutedSessions, expected) &&
      Array.isArray(body.settings.sessionMenuActions) &&
      Array.isArray(body.settings.sessionMenuOrder)
    const readOk = rust
      ? response.status() === 422 && same(snapshot, config)
      : response.ok() &&
        same(await response.json(), snapshot) &&
        snapshot.revision === config.revision + 1 &&
        same(snapshot.settings.mutedSessions, expected)
    const inlineOk = async () =>
      !(await saved.locator('.row-quick-actions').count()) &&
      !(await more.count()) &&
      (await saved.locator('.row-more').evaluate((n) => n === document.activeElement))
    check(
      id + (rust ? '.blocked' : ''),
      requestOk &&
        readOk &&
        writes.length === before + 1 &&
        !!(await bell.count()) === state &&
        !(await current.locator('.bell').count()) &&
        (section ? await menuUpdated() : await inlineOk()) &&
        same(await read(preference), data),
      (section || '行内') +
        (key || pointer) +
        (enabled ? '开启' : '关闭') +
        '勿扰，按目标与编号一次提交，' +
        (rust
          ? 'Rust 422 后读回原设置，提示未确认，保留原标记'
          : '回读新修订，更新铃铛' + (section ? '与菜单开关' : '并收起快捷区')) +
        '，其他行和排序偏好不变',
    )
    config = snapshot
  }
  async function mutes(section, cases) {
    for (const [on, off, key] of cases) {
      await mute(on, true, section, key)
      if (!rust) await mute(off, false, section, key)
    }
    if (section) await activate(button(menu, '关闭会话管理'))
  }
  async function shortcuts() {
    await activate(more)
    await activate(button(menu, '编辑常用操作'))
    const editor = menu.locator('.session-menu-editor')
    await activate(button(editor, '添加置顶会话'))
    await activate(button(editor, '添加会话勿扰'))
    const before = writes.length
    const pending = observe(appearance, 'PUT')
    await activate(button(editor, '保存'))
    const response = await pending
    const body = response.request().postDataJSON()
    const requested =
      body.revision === config.revision &&
      same(body.settings.sessionMenuActions, ['plan', 'goal', 'children', 'copyResume', 'pin', 'mute'])
    const stored = await read(appearance)
    if (rust) {
      await editor.getByRole('alert').waitFor()
      await activate(button(editor, '取消'))
      await editor.waitFor({ state: 'detached' })
      check(
        'FE4.shortcuts.blocked',
        requested &&
          writes.length === before + 1 &&
          response.status() === 422 &&
          same(stored, config) &&
          !(await action('常用操作').locator('[data-action="pin"],[data-action="mute"]').count()),
        'Rust H016 422，回读旧值且取消编辑后未虚构常用置顶或勿扰入口',
      )
    } else {
      await editor.waitFor({ state: 'detached' })
      check(
        'FE4.shortcuts.saved',
        requested &&
          writes.length === before + 1 &&
          response.ok() &&
          same(await response.json(), stored) &&
          stored.revision === config.revision + 1 &&
          same(stored.settings.sessionMenuActions, body.settings.sessionMenuActions) &&
          (await button(action('常用操作'), '置顶会话').isVisible()) &&
          (await button(action('常用操作'), '会话勿扰').isVisible()),
        '在实际菜单保存两项常用操作，回读新修订并展示两个入口',
      )
      config = stored
    }
    await activate(button(menu, '关闭会话管理'))
  }
  async function series(entry, thread, section, pairing) {
    for (const [enable, disable, key] of pairing) {
      await pin(enable, entry, thread, true, section, key)
      await pin(disable, entry, thread, false, section, key)
    }
  }
  await series(
    saved,
    saveId,
    null,
    narrow
      ? [['W09-130', 'W09-131']]
      : [
          ['W09-075', 'W09-076'],
          ['W09-260', 'W09-262', 'Enter'],
          ['W09-261', 'W09-263', 'Space'],
        ],
  )
  await mutes(
    null,
    narrow
      ? [['W09-086', 'W09-087']]
      : [
          ['W09-084', 'W09-085'],
          ['W09-264', 'W09-266', 'Enter'],
          ['W09-265', 'W09-267', 'Space'],
        ],
  )
  await activate(button(page, '批量管理'))
  await batch(narrow ? 'W10-220' : 'W10-145', 'pin')
  await batch(narrow ? 'W10-221' : 'W10-146', 'unpin')
  await batch(narrow ? 'W10-222' : 'W10-147', 'seen')
  await activate(button(page, '关闭批量管理'))
  await activate(saved.locator('.thread-row'))
  await more.waitFor()
  await series(
    saved,
    saveId,
    '全部操作',
    narrow
      ? [['W09-079', 'W09-080']]
      : [
          ['W09-077', 'W09-078'],
          ['W09-163', 'W09-168', 'Enter'],
          ['W09-164', 'W09-169', 'Space'],
        ],
  )
  await mutes(
    '全部操作',
    narrow
      ? [['W09-090', 'W09-091']]
      : [
          ['W09-088', 'W09-089'],
          ['W09-187', 'W09-192', 'Enter'],
          ['W09-188', 'W09-193', 'Space'],
        ],
  )
  await shortcuts()
  if (!rust) {
    await series(
      saved,
      saveId,
      '常用操作',
      narrow
        ? [['W09-173', 'W09-174']]
        : [
            ['W09-165', 'W09-170'],
            ['W09-166', 'W09-171', 'Enter'],
            ['W09-167', 'W09-172', 'Space'],
          ],
    )
    await mutes(
      '常用操作',
      narrow
        ? [['W09-197', 'W09-198']]
        : [
            ['W09-189', 'W09-194'],
            ['W09-190', 'W09-195', 'Enter'],
            ['W09-191', 'W09-196', 'Space'],
          ],
    )
  }
  if (narrow) await activate(button(page, '返回会话列表'))
  const prior = writes.length
  const directory = observe(api + 'targets', 'GET'),
    queue = observe(base + '/pending', 'GET')
  let projections = 0
  page.on('request', (req) => {
    if (req.url() === base + '/active-threads') projections++
  })
  const archives = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
  )
  await sessionFilter(page, 'status').selectOption('archived')
  const reply = await archives
  const snapshot = await reply.json()
  await saved.waitFor({ state: 'detached' })
  const peers = await (await directory).json(),
    waiting = await (await queue).json()
  const query = new URL(reply.url()).searchParams
  check(
    'W09-013.scope',
    peers.items.some((t) => t.id === target.id && t.connectionState === 'online') &&
      waiting.targetId === target.id &&
      waiting.epoch === data.epoch &&
      waiting.complete &&
      !waiting.items.length &&
      query.get('limit') === '30' &&
      !query.get('search') &&
      !query.has('cursor') &&
      !projections &&
      (await page.locator('.list-heading h2').innerText()) === '归档会话' &&
      (await sessionFilter(page, 'status').inputValue()) === 'archived' &&
      !(await button(page, '扫描会话').count()) &&
      (narrow || (await button(page, '刷新历史').isVisible())) &&
      writes.length === prior,
    '切换归档后按原目标重读 H045 目标及 H070 待办，H080 携带归档标志，跳过普通活跃页，标题切换且不再提供普通扫描',
  )
  if (rust && !requireArchive) {
    await page.locator('.thread-list').getByText('alpha · 会话暂不可用', { exact: true }).waitFor()
    check(
      'W09-013.blocked',
      reply.status() === 422 &&
        snapshot.code === 'NOT_IMPLEMENTED' &&
        snapshot.phase === 'before_dispatch' &&
        !(await page.locator('.thread-entry').count()) &&
        !(await more.count()) &&
        writes.length === prior,
      'Rust 拒绝归档页，未将原目录投影为归档，未提交归档偏好',
    )
    return
  }
  await archived.waitFor()
  const archiveId = await archived.getAttribute('data-thread-id')
  ids.add(archiveId)
  check(
    'W09-013.list',
    reply.ok() &&
      archiveId &&
      ![saveId, liveId].includes(archiveId) &&
      snapshot.targetId === target.id &&
      snapshot.epoch === data.epoch &&
      snapshot.threads.length === 1 &&
      snapshot.threads[0].id === archiveId &&
      writes.length === prior,
    '独立归档目录返回原始编号，普通目录行撤下',
  )
  await activate(archived.locator('.thread-row'))
  await more.waitFor()
  await activate(more)
  check(
    'W09-013.readOnly',
    !(await menu.locator('[data-action="mute"]').count()) &&
      !(await page.locator('.composer textarea').count()) &&
      (await button(action('全部操作'), '置顶会话').isEnabled()),
    '归档阅读区没有消息输入或会话勿扰，保留置顶入口',
  )
  await activate(button(menu, '关闭会话管理'))
  await series(
    archived,
    archiveId,
    '全部操作',
    narrow
      ? [['W09-132', 'W09-133']]
      : [
          ['W09-081', 'W09-082'],
          ['W09-175', 'W09-180', 'Enter'],
          ['W09-176', 'W09-181', 'Space'],
        ],
  )
  if (requireArchive && rust) {
    if (!(await menu.count())) await activate(more)
    check(
      'FE11.archives.pins.blocked',
      same(await read(appearance), config) &&
        !(await action('常用操作').locator('[data-action="pin"],[data-action="mute"]').count()) &&
        (await button(action('全部操作'), '置顶会话').isEnabled()),
      '归档置顶和取消置顶回读成功。H016 拒绝设置后，常用区仍未增加置顶和勿扰入口',
    )
    return
  }
  await series(
    archived,
    archiveId,
    '常用操作',
    narrow
      ? [['W09-185', 'W09-186']]
      : [
          ['W09-177', 'W09-182'],
          ['W09-178', 'W09-183', 'Enter'],
          ['W09-179', 'W09-184', 'Space'],
        ],
  )
}
export { run, permit }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
