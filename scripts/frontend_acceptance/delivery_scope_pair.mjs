// Real temporary targets. Each synthetic user submits exactly one text per
// target before any boundary is varied. Never retry an unknown operation.
import assert from 'node:assert/strict'
import { api, button, check, field, fixture, narrow, pair } from './registry_fixture.mjs'
import { init, send, pending, permit, peers } from './receipt_targets_pair.mjs'
import { stage, until } from './interaction_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const pendingOrigin = (page, p) => pending(page, { ...p, epoch: p.oldEpoch ?? p.epoch })
const view = (page) => page.locator('.message.user')
const editor = (page) => field(page, '会话消息输入')
const recovery = (page) => button(page, '恢复上次草稿')
const absent = async (page, a) =>
  !(await view(page).filter({ hasText: a.text }).count()) &&
  !(await recovery(page).count()) &&
  (await editor(page).isEditable()) &&
  (await editor(page).inputValue()) === ''
const ticks = (page) =>
  page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
async function back(page, activate) {
  const menu = button(page, '返回会话列表')
  if (narrow && (await menu.isVisible())) await activate(menu)
}
async function select(page, activate, p, row = p.row, epoch = p.epoch) {
  await back(page, activate)
  let control
  const response = page.waitForResponse(async (r) => {
    if (r.url() !== p.path + '/control' || !r.ok()) return false
    const data = await r.json().catch(() => null)
    if (!data) return false
    control = data
    return true
  })
  await Promise.all([response, activate(row.locator('.thread-row'))])
  assert.ok(control.thread.id === p.thread && control.targetId === p.target && control.epoch === epoch)
  await until(() => editor(page).isEditable())
  await ticks(page)
}
async function isolate(page, a) {
  // Only the control's own H045 is released until the workspace has observed
  // the mismatch. A scheduled catalogue read cannot substitute for that signal.
  await page.evaluate(
    ({ path, targets, id, recent, thread, op }) => {
      const native = window.fetch
      const mask = Promise.withResolvers(),
        delayed = Promise.withResolvers()
      const control = Promise.withResolvers()
      const info = (window.scopedRevision = { release: mask.resolve, verify: delayed.resolve, blocked: 0 })
      window.fetch = async function (input, options) {
        if (!window.bindingActive || options?.method !== 'GET') return native.apply(this, arguments)
        const url = new URL(input, location.href).href
        // The command's H067 and H045 are adjacent direct reads. H086 can
        // be deferred if a busy SSH account is being revalidated.
        if (url === recent) {
          info.armed = true
          const result = await Reflect.apply(native, this, arguments)
          const body = await result.clone().json()
          info.recent =
            result.ok &&
            body.items.some(
              (r) =>
                r.threadId === thread &&
                r.targetId === id &&
                r.operationId === op &&
                r.state === 'unknown' &&
                r.action === 'message',
            )
          return result
        }
        if (url === path) {
          try {
            const result = await Reflect.apply(native, this, arguments)
            const response = await result.clone().json()
            info.control = result.ok && response.targetId === id
            return result
          } finally {
            control.resolve()
          }
        }
        if (url !== targets) return Reflect.apply(native, this, arguments)
        const direct = info.armed
        info.armed = false
        if (!direct) {
          info.blocked++
          await mask.promise
          return Reflect.apply(native, this, arguments)
        }
        info.captured = true
        await delayed.promise
        const reply = await Reflect.apply(native, this, arguments)
        // Keep the control body observable even when the adjacent binding
        // result immediately retires that reader.
        await control.promise
        if (reply.ok) {
          const body = await reply.clone().json()
          const target = body.items.find((t) => t.id === id)
          info.current = target?.label === 'alpha revised' && target.configRevision === 2
        }
        return reply
      }
    },
    {
      path: a.path + '/control',
      targets: api + 'targets',
      id: a.target,
      thread: a.thread,
      op: a.op,
      recent: a.base + '/operations?' + new URLSearchParams({ threadId: a.thread }),
    },
  )
}
async function renamed(page, activate, a, versions) {
  if (variant === 'binding') {
    // Begin with the old input really displayed. Hold just the H045 leg
    // of a user-initiated control check across a real configuration edit.
    await select(page, activate, a)
    const original = async () =>
      (await view(page).filter({ hasText: a.text }).isVisible()) &&
      (await editor(page).inputValue()) === a.text + ' draft'
    await until(original)
    await isolate(page, a)
    try {
      await verifyBinding(page, activate)
      await page.waitForFunction(
        () => window.scopedRevision.control && window.scopedRevision.recent && window.scopedRevision.captured,
      )
      await stage('rename')
      assert.ok(await original())
      await page.evaluate(() => window.scopedRevision.verify())
      await page.waitForFunction(() => window.scopedRevision.current && window.scopedRevision.blocked)
      await until(
        async () =>
          !(await view(page).filter({ hasText: a.text }).count()) &&
          !(await recovery(page).count()) &&
          (await editor(page).inputValue()) === '',
      )
      assert.ok((await pendingOrigin(page, a)) && versions()[a.target].epoch === a.epoch)
    } finally {
      await page.evaluate(() => {
        window.scopedRevision.verify()
        window.scopedRevision.release()
      })
    }
    // Binding mismatch intentionally suspends editing. Verify the same
    // thread is usable again after catalogue reconciliation.
    await select(page, activate, peers[1])
    await select(page, activate, a)
    check(
      'W15-110',
      (await absent(page, a)) && (await pendingOrigin(page, a)) && versions()[a.target].epoch === a.epoch,
      '核对操作取得原 H086 和 H067，临时所有者真实更新标签。仅该次 H045 已见新修订、目录仍在等待时旧输入和回显均已撤下。重新选中同号会话后可编辑，未决操作仍在',
    )
    return
  }
  const changed = page.waitForResponse(
    async (r) =>
      r.ok() &&
      r.url() === api + 'targets' &&
      (await r.json().catch(() => null))?.items?.some(
        (t) => t.id === a.target && t.label === 'alpha revised' && t.configRevision === 2,
      ),
  )
  await stage('rename')
  await changed
  await ticks(page)
  await select(page, activate, a)
  check(
    'W15-109',
    (await absent(page, a)) && versions()[a.target].epoch === a.epoch,
    '另一设备真实修改临时目标名称并递增配置修订。已核实的同代次会话从目录重选后输入为空，无跨代恢复入口',
  )
  check(
    'W17-121',
    !(await view(page).filter({ hasText: a.text }).count()) &&
      (await pendingOrigin(page, a)) &&
      (await button(page, '核对上次操作').isVisible()),
    'H045 真实修订更新后 H086 仍为同目标、会话和代次。旧未知回显已移除，原操作仍待核对，没有重发或触发重试确认',
  )
}
async function rotate(page, activate, a, versions) {
  await back(page, activate)
  await stage('offline')
  await a.row.waitFor({ state: 'detached' })
  const row = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('renewed current', { exact: true }) })
  const original = a.epoch
  const next = (test, ready = () => true) =>
    page.waitForResponse(
      async (r) => {
        if (!r.ok() || r.request().method() !== 'GET' || !test(r.url())) return false
        const view = await r.json().catch(() => null)
        return !!view?.epoch && view.targetId === a.target && view.epoch !== original && ready(view)
      },
      { timeout: 18000 },
    )
  // Immediately after reconnection a Python active projection may still
  // be awaiting verification of the loaded ID. Await a verified projection,
  // prompting the next catalogue round only after the first history response.
  const historyPage = next((url) => url.startsWith(a.base + '/threads?'))
  const now = await Promise.all([
    next(
      (url) => url === a.base + '/active-threads',
      (body) => body.loadedIds.includes(a.thread),
    ),
    historyPage,
    next((url) => url === a.base + '/preferences'),
    stage('rotate'),
    historyPage.then(() => stage('scan')),
  ])
  const [live, history, preferences] = await Promise.all(now.slice(0, 3).map((r) => r.json()))
  const fresh = await until(() => versions()?.[a.target]?.epoch !== original && versions()?.[a.target]?.epoch)
  await row.waitFor()
  assert.equal(live.epoch, fresh)
  assert.ok(live.loadedIds.includes(a.thread))
  assert.equal(history.epoch, fresh)
  assert.equal(preferences.epoch, fresh)
  assert.ok(preferences.scope)
  // Seen and reading PATCHes now use only the newly verified epoch. The
  // unsettled journal locator must still be the one from the old connection.
  a.oldEpoch = original
  a.epoch = fresh
  await select(page, activate, a, row, fresh)
  if (variant === 'permission') {
    check(
      'W15-111',
      (await absent(page, a)) && (await pendingOrigin(page, a)),
      '仅 H045 曾受控撤去 alpha，恢复真实目录后再换代。恢复同账号同目标仍无旧输入或找回按钮，未清理独立回执日志',
    )
    return
  }
  const restore = recovery(page)
  await restore.waitFor()
  check(
    'W17-123',
    !(await view(page).filter({ hasText: a.text }).count()) &&
      (await pendingOrigin(page, a)) &&
      (await restore.isEnabled()) &&
      (await editor(page).inputValue()) === '',
    '真实手动断开后轮换临时目标凭据，WSS 和两种目录均指向新代次。原未知消息预览不延续，原操作日志仍待查，同账号文字仅可手动恢复',
  )
  const url = a.base + '/preferences'
  const retry = page.waitForResponse((r) => r.url() === url && r.request().method() === 'GET' && r.ok())
  await activate(restore)
  const actual = await (await retry).json()
  await until(async () => (await editor(page).inputValue()) === a.text + ' draft')
  assert.ok(actual.epoch === fresh && actual.scope === preferences.scope && !(await restore.count()))
}
async function mask(page, activate, a, b, versions) {
  await page.evaluate(
    ({ url, target, other }) => {
      const original = window.fetch
      const gate = (window.controlledAccess = { enabled: true, masked: 0 })
      window.fetch = async function (input, options) {
        const result = await Reflect.apply(original, this, arguments)
        if (
          !gate.enabled ||
          options?.method !== 'GET' ||
          new URL(input, location.href).href !== url ||
          !result.ok
        )
          return result
        const data = await result.clone().json()
        if (
          !gate.enabled ||
          data.items.length !== 2 ||
          ![target, other].every((id) =>
            data.items.some((t) => t.id === id && t.manageable && t.connectionState === 'online'),
          )
        )
          return result
        gate.masked++
        return new Response(JSON.stringify({ ...data, items: data.items.filter((t) => t.id === other) }), {
          headers: { 'Content-Type': 'application/json' },
        })
      }
    },
    { url: api + 'targets', target: a.target, other: b.target },
  )
  await back(page, activate)
  await stage('hide')
  await a.row.waitFor({ state: 'detached' })
  const masked = await page.evaluate(() => {
    window.controlledAccess.enabled = false
    return window.controlledAccess.masked
  })
  assert.ok(masked && (await b.row.isVisible()) && versions()[a.target].epoch === a.epoch)
  const [active, history, index] = await Promise.all([
    page.waitForResponse((r) => r.ok() && r.url() === a.base + '/active-threads'),
    page.waitForResponse((r) => r.ok() && r.url().startsWith(a.base + '/threads?')),
    page.waitForResponse((r) => r.ok() && r.url() === a.base + '/pending'),
    stage('show'),
  ])
  await a.row.waitFor()
  await select(page, activate, a)
  const actual = await Promise.all([active, history, index].map((r) => r.json()))
  check(
    'W17-122',
    actual.every((t) => t.epoch === a.epoch && t.targetId === a.target) &&
      (await absent(page, a)) &&
      (await pendingOrigin(page, a)),
    '暂时在实读 H045 中受控移除 alpha，随后同代次真实 H052、H080、H070 重建。原未知输入预览和文本未恢复，回执号仍待查',
  )
  // Verify the sibling draft before rotating the now inactive alpha. A
  // newly loaded epoch must not be marked read before its scope is known.
  await select(page, activate, b)
  assert.equal(await editor(page).inputValue(), b.text + ' draft')
  await rotate(page, activate, a, versions)
}
async function denial(page, activate, a) {
  await back(page, activate)
  await page.evaluate(
    ({ prefix, id, thread, epoch }) => {
      const original = window.fetch
      const info = (window.transcriptRefusal = {})
      window.fetch = async function (input, options) {
        if (
          info.started ||
          options?.method !== 'GET' ||
          !new URL(input, location.href).href.startsWith(prefix)
        )
          return Reflect.apply(original, this, arguments)
        info.started = true
        const reply = await Reflect.apply(original, this, arguments)
        const data = await reply.clone().json()
        info.verified = reply.ok && data.threadId === thread && data.epoch === epoch && data.targetId === id
        if (!info.verified) return reply
        return new Response(JSON.stringify({ detail: 'Synthetic transcript denied.' }), {
          status: 403,
          headers: { 'Content-Type': 'application/json' },
        })
      }
    },
    { prefix: a.path + '/transcript?', id: a.target, thread: a.thread, epoch: a.epoch },
  )
  const row = await a.row.elementHandle()
  await activate(a.row.locator('.thread-row'))
  await page.waitForFunction(() => window.transcriptRefusal.verified)
  const attempted = await page.evaluate(() => window.transcriptRefusal.verified)
  await row.waitForElementState('hidden')
  await a.row.waitFor()
  await select(page, activate, a)
  check(
    'W15-112',
    attempted && (await absent(page, a)),
    '切回 alpha，首个真实 H108 临交付时受控拒绝，旧行退场并从真实目录恢复后同号文字为空。未模拟实际授权绕过',
  )
  check(
    'W17-125',
    (await pendingOrigin(page, a)) &&
      !(await view(page).filter({ hasText: a.text }).count()) &&
      (await button(page, '核对上次操作').isVisible()),
    '受控 H108 403 后同目标同代次重新选择，原始回显移除，同操作号仍待核对。未测试永久删除或队列',
  )
}
async function run(page, writes, activate, requireSerial = false) {
  const versions = await init(page, activate)
  const [a, b] = peers
  await send(page, activate, a, requireSerial)
  await back(page, activate)
  await send(page, activate, b, requireSerial)
  if (variant === 'epoch') await rotate(page, activate, a, versions)
  else if (variant === 'permission') await mask(page, activate, a, b, versions)
  else if (variant === 'session') await denial(page, activate, a)
  else await renamed(page, activate, a, versions)
  await select(page, activate, b)
  await view(page).filter({ hasText: b.text }).waitFor()
  assert.ok(
    (await pending(page, b)) &&
      (await pendingOrigin(page, a)) &&
      (await editor(page).inputValue()) === b.text + ' draft' &&
      !(await view(page).filter({ hasText: a.text }).count()) &&
      (await button(page, '核对上次操作').isVisible()),
  )
  assert.equal(writes.filter((url) => url.endsWith('/messages')).length, 2)
  assert.equal(
    writes.filter(
      (url) =>
        !url.endsWith('/messages') &&
        !url.endsWith('/login') &&
        !url.endsWith('/preferences') &&
        !url.includes('/reading?'),
    ).length,
    0,
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit as authorize }

// Mobile selection can still be finishing an automatic control check.
// Activate the barrier only from the explicit verification click.
async function verifyBinding(page, activate) {
  const refresh = button(page, '核对操作')
  await page.evaluate(() => {
    document.addEventListener(
      'click',
      (event) => {
        if (event.target.closest('button')?.textContent.trim() === '核对操作') window.bindingActive = true
      },
      { capture: true },
    )
  })
  await until(() => refresh.isEnabled())
  await activate(refresh)
}
