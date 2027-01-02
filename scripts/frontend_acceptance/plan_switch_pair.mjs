// Delay one authentic E05 frame within the browser process. Never create
// a network connection or write from the replay path.
import { button, check, pair, fixture, narrow } from './registry_fixture.mjs'
import { reader, exact, rust, signal, selectActive } from './plan_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
const second = readerAccess()
let expected
function permit(q) {
  if (reader.permit(q) || second.permit(q)) return true
  if (rust || !expected || q.method() !== 'PATCH' || q.url() !== expected.patch) return false
  const { operationId, connectionEpoch, collaborationMode, expectedModeRevision, ...extra } = q.postDataJSON()
  if (
    !operationId ||
    connectionEpoch !== expected.epoch ||
    collaborationMode !== 'plan' ||
    expectedModeRevision !== expected.revision ||
    Object.keys(extra).length
  )
    return false
  expected = undefined
  return true
}
async function run(page, writes, activate) {
  await page.addInitScript(() => {
    const Native = WebSocket
    let held, source, current
    window.WebSocket = new Proxy(Native, {
      construct(target, args) {
        const ws = Reflect.construct(target, args)
        ws.addEventListener('message', (e) => {
          const m = JSON.parse(e.data)
          if (m.type !== 'transcript.live') return
          if (m.reset) current = m
          if (!held && m.collaboration?.mode === 'plan' && e.isTrusted) {
            source = ws
            held = e.data
            e.stopImmediatePropagation()
          }
        })
        return ws
      },
    })
    window.hasPlanHint = () => !!held
    window.playPlanHint = ({ target, epoch, raw, selected }) => {
      if (!held || !current || !source || source.readyState !== Native.OPEN) return false
      const m = JSON.parse(held)
      if (
        m.threadId !== raw ||
        m.targetId !== target ||
        m.epoch !== epoch ||
        m.subscription === current.subscription ||
        current.threadId !== selected ||
        current.targetId !== target ||
        current.epoch !== epoch
      )
        return false
      return source.dispatchEvent(new MessageEvent('message', { data: held }))
    }
  })
  const { plan, header, read, control, base, path, epoch, raw, requests, target } = await selectActive(
    page,
    activate,
  )
  const box = page.getByRole('checkbox', { name: 'Plan 模式' })
  const oldButton = button(plan, '开启 Plan')
  const row = (title) => page.locator('.thread-entry').filter({ has: exact(page, title) })
  const alternate = await row('alpha history').getAttribute('data-thread-id')
  const peer = second.select(base, alternate)
  const peerControl = peer + '/control'
  const patch = peer + '/settings'
  const writesToSettings = () => writes.filter((u) => u === patch || u === path + '/settings').length
  const checks = () => requests.filter((q) => [control, peerControl].includes(q.url())).length
  await signal('first')
  await read('plan', () => activate(header))
  await oldButton.waitFor()
  if (!rust) await plan.locator('button.plan-mode:enabled').waitFor()
  const retired = await oldButton.elementHandle()
  const wasEnabled = await oldButton.isEnabled()
  await signal('hold')
  if (!rust) await page.waitForFunction(() => window.hasPlanHint())
  const switchTo = async (title, url) => {
    if (narrow) await activate(button(page, '返回会话列表'))
    const [r] = await Promise.all([page.waitForResponse(url), activate(row(title).locator('.thread-row'))])
    await exact(page.locator('.chat-heading'), title).waitFor()
    return r.json()
  }
  const next = await switchTo('alpha history', peerControl)
  await plan.waitFor({ state: 'detached' })
  await signal('second')
  if (!rust) await page.locator('.plan-mode input:enabled').waitFor()
  await wait(330)
  const pre = checks()
  const detached = await retired.evaluate((el) => {
    if (el.isConnected) return false
    el.click()
    return true
  })
  await wait(320)
  const preserved =
    detached &&
    raw !== alternate &&
    next.thread.id === alternate &&
    next.thread.attached &&
    checks() === pre &&
    writesToSettings() === 0
  const deliver = async (selected) => {
    await wait(250)
    const n = checks()
    const fired = await page.evaluate((args) => window.playPlanHint(args), { target, epoch, raw, selected })
    await wait(240)
    return fired && n === checks() && !(await box.isChecked()) && (await box.isEnabled())
  }
  if (rust) {
    check(
      'W19-533.unavailable',
      preserved && !wasEnabled && (await box.isDisabled()),
      'Rust 缺模式修订，旧控件及新会话均未开放切换，调用退役按钮没有设置请求',
    )
  } else {
    const ignored = await deliver(alternate)
    check(
      'W19-341.other',
      ignored && writesToSettings() === 0,
      '旧会话真实 Plan 提示迟到。新会话不同订阅保留默认模式，未触发控制读取或写入',
    )
    const ready = await (await requests.findLast((q) => q.url() === peerControl).response()).json()
    expected = { epoch, patch, revision: ready.thread.modeRevision }
    const [r] = await Promise.all([page.waitForResponse(patch), activate(box)])
    const receipt = await r.json()
    await page.locator('.plan-mode input:checked:enabled').waitFor()
    check(
      'W19-533',
      wasEnabled &&
        preserved &&
        ready.thread.id === alternate &&
        ready.thread.collaborationMode === 'default' &&
        !!ready.thread.modeRevision &&
        r.ok() &&
        receipt.state === 'confirmed' &&
        receipt.threadId === alternate &&
        receipt.operationId === r.request().postDataJSON().operationId &&
        writesToSettings() === 1,
      '旧计划按钮仍由测试持有，切换后点击未发起控制预检或设置。新会话输入区开关独立启用，明确操作仅变更新会话',
    )
  }
  await signal('reset')
  await wait(220)
  const original = await switchTo('alpha current', control)
  if (!rust) {
    await page.locator('.plan-mode input:enabled').waitFor()
    check(
      'W19-341.resubscribe',
      original.thread.id === raw &&
        original.thread.collaborationMode === 'default' &&
        (await deliver(raw)) &&
        writesToSettings() === 1,
      '重新选择同一目标、代次与会话，原订阅带有不同模式的真实迟到提示被忽略，未引起额外控制读取',
    )
  } else
    check(
      'FE8.stale.rust',
      !original.thread.modeRevision &&
        !(await page.evaluate(() => window.hasPlanHint())) &&
        (await box.isDisabled()) &&
        !writesToSettings(),
      'Rust 对原生变化未发 Plan 模式提示，回到原会话仍无法切换',
    )
}
await pair(() => fixture(narrow, run, permit))
