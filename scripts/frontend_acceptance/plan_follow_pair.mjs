import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust as rustService, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
const text = 'paired ordinary note',
  turn = 'synthetic-peer-turn'
let expected
function permit(q) {
  if (reader.permit(q)) return true
  if (!expected || q.url() !== expected.messages || q.method() !== 'POST') return false
  const {
    operationId,
    connectionEpoch,
    text: typed,
    inputVersion,
    expectedTurnId,
    followCurrent,
    ...extra
  } = q.postDataJSON()
  if (
    !operationId ||
    connectionEpoch !== expected.epoch ||
    typed !== text ||
    !inputVersion ||
    expectedTurnId !== turn ||
    followCurrent !== expected.followCurrent ||
    Object.keys(extra).length
  )
    return false
  expected = undefined
  return true
}
async function run(page, writes, activate, requireCurrent = false) {
  const rust = rustService && !requireCurrent
  const { plan, header, path, raw, base, epoch, target, deviceId, requests, control, read, transcript } =
    await selectActive(page, activate)
  const draft = page.getByLabel('会话消息输入', { exact: true }),
    send = page.locator('button.send:enabled')
  const messages = path + '/messages'
  await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  if (narrow) {
    await activate(button(plan, '缩小工作计划'))
    await plan.focus()
    for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowUp')
  }
  await signal('default')
  if (!rust) await plan.locator('button.plan-request:enabled').waitFor()
  await activate(draft)
  await draft.fill(text)
  await send.waitFor()
  const old = await (await requests.findLast((q) => q.url() === control).response()).json()
  const n = requests.length
  let armed = true
  const seen = Promise.withResolvers()
  await page.route(control, async (route) => {
    if (route.request().method() !== 'GET' || !armed) return route.fallback()
    armed = false
    await signal('peer')
    await wait(180)
    const response = await route.fetch({ maxRedirects: 0 })
    seen.resolve(await response.json())
    await route.fulfill({ response })
  })
  const ack = page.waitForResponse(messages, { timeout: 22000 })
  ack.catch(() => undefined)
  if (!rust) expected = { messages, epoch, followCurrent: true }
  await activate(send)
  const data = await Promise.race([seen.promise, wait(7000, null, { ref: false })])
  const fresh = data.thread
  const first = requests.slice(n)
  const readByDevice = (url) =>
    first.some((q) => q.url() === url && q.method() === 'GET' && q.headers()['x-rc-device'] === deviceId)
  const pre =
    readByDevice(control) &&
    readByDevice(api + 'targets') &&
    readByDevice(base + '/operations?' + new URLSearchParams({ threadId: raw })) &&
    data.targetId === target &&
    data.epoch === epoch &&
    old.thread.id === raw &&
    !old.thread.activeTurnId &&
    old.thread.collaborationMode === fresh.collaborationMode &&
    old.inputVersion &&
    fresh.id === raw &&
    fresh.activeTurnId === turn &&
    data.inputVersion &&
    data.inputVersion !== old.inputVersion
  if (rust) {
    const warning = exact(page, '该会话已有新输入或新一轮，请核对后再发送。').first()
    await warning.waitFor()
    await send.waitFor()
    check(
      'W19-345.unsupported',
      pre &&
        !data.serialMessages &&
        (await draft.inputValue()) === text &&
        (await warning.isVisible()) &&
        !writes.includes(messages),
      'Rust 未声明串行消息支持，预检遇到新轮后未跟随，显示核对提醒并保留草稿',
    )
    expected = { messages, epoch }
    await activate(send)
  }
  const r = await ack
  const receipt = await r.json()
  const body = r.request().postDataJSON()
  await exact(transcript, text).waitFor({ timeout: 16000 })
  const success =
    pre &&
    r.ok() &&
    receipt.operationId === body.operationId &&
    receipt.threadId === raw &&
    receipt.targetId === target &&
    receipt.action === 'message' &&
    receipt.state === 'confirmed' &&
    body.expectedTurnId === turn &&
    body.inputVersion === data.inputVersion &&
    r.request().headers()['x-rc-device'] === deviceId &&
    writes.filter((u) => u === messages).length === 1 &&
    (await plan.isVisible()) &&
    (await draft.inputValue()) === '' &&
    (await exact(transcript, text).count()) === 1
  if (!rust)
    check(
      'W19-345',
      success && data.serialMessages && body.followCurrent === true && fresh.collaborationMode === 'default',
      '普通消息预检遇到新轮，模式仍为默认，按串行能力对齐新轮和输入版本，只追加一次，同一会话收到真实确认',
    )
  if (narrow)
    check(
      'W19-026',
      success,
      '手机保持计划可见，操作输入框、预检和明确单次提交，回显后原输入框清空，未关闭计划' +
        (rust ? '。首次遇到新轮被阻止，核对后手动再点发送' : ''),
    )
  else check('FE8.follow.desktop', success, '桌面查看工作计划期间仍可明确发消息并收到回显，计划未关闭')
}
export { run, permit }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
