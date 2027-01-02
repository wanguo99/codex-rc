// Hold the original response only. The browser still performs its own request and all normal validation.
import assert from 'node:assert/strict'
import { button, check, field, fixture, narrow, pair } from './registry_fixture.mjs'
import { init, peers, permit as permitRead } from './receipt_targets_pair.mjs'
import { stage, until } from './interaction_pair.mjs'
import { firstText, lostText, turn } from './delivery_fixture.mjs'

const [action, phase] = process.env.RC_TASK_SCENARIO.split('-')
const prior = action !== 'start'
const interrupt = action === 'interrupt'
const accepted = phase === 'after'
const desired = Number(prior) + Number(accepted)
const oldDraft = 'alpha next draft'
const newDraft = 'beta next draft'
const text = prior ? lostText : firstText
const submitted = []
const input = (page) => field(page, '会话消息输入')
const stop = (page) => page.locator('.composer-stop:enabled')
const send = (page) => page.locator('button.send:enabled')
const ticks = (page) =>
  page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))

function permit(req) {
  if (req.method() !== 'POST') return permitRead(req)
  const origin = peers[0]
  if (!origin || submitted.length >= desired) return false
  const payload = req.postDataJSON()
  const first = submitted.length === 0
  const ending = interrupt && !first
  if (
    req.url() !== origin.path + (ending ? '/interrupt' : '/messages') ||
    payload.connectionEpoch !== origin.epoch ||
    payload.expectedTurnId !== (first ? null : turn) ||
    !/^[a-f0-9-]{36}$/.test(payload.operationId) ||
    submitted.some((x) => x === payload.operationId)
  )
    return false
  if (
    !ending &&
    (!payload.inputVersion ||
      payload.text !== (first ? firstText : lostText) ||
      payload.files ||
      payload.images)
  )
    return false
  submitted.push(payload.operationId)
  return true
}
async function select(page, activate, item, held = false) {
  if (narrow && (await button(page, '返回会话列表').isVisible())) await activate(button(page, '返回会话列表'))
  // commandStore defers the new H086 while the previous submission is still busy.
  const reply = held ? null : page.waitForResponse((r) => r.url() === item.path + '/control' && r.ok())
  await activate(item.row.locator('.thread-row'))
  await until(() => item.row.evaluate((el) => el.classList.contains('selected')))
  if (reply) await verifyControl(reply, item)
  await until(() => input(page).isEditable())
  await ticks(page)
}

async function verifyControl(reply, item) {
  const info = await (await reply).json()
  assert.ok(info.targetId === item.target && info.epoch === item.epoch && info.thread.id === item.thread)
}

function confirmed(value, a, op, kind) {
  return (
    value?.targetId === a.target &&
    value.threadId === a.thread &&
    value.operationId === op &&
    !!op &&
    value.state === 'confirmed' &&
    value.action === kind
  )
}
async function prime(page, activate, a) {
  if (!prior) return
  await input(page).fill(firstText)
  const received = page.waitForResponse(a.path + '/messages')
  await activate(send(page))
  const response = await received
  assert.ok(response.ok() && confirmed(await response.json(), a, submitted[0], 'message'))
  await stop(page).waitFor()
  await page.locator('.message.user[data-message-key*="submitted-1"]').waitFor()
  await until(async () => (await input(page).inputValue()) === '')
}

async function hold(buttonToClick, url) {
  await buttonToClick.evaluate(
    (el, { url, method }) => {
      const original = window.fetch
      const gate = Promise.withResolvers()
      const marker = { ready: false, released: false, armed: false, claimed: false }
      el.addEventListener('click', () => (marker.armed = true), { capture: true, once: true })
      window.switchProbe = { marker, release: gate.resolve }
      window.fetch = async function (...args) {
        const [resource, options] = args
        if (
          !marker.armed ||
          marker.claimed ||
          new URL(resource.url ?? resource, location.href).href !== url ||
          (options?.method ?? 'GET') !== method
        )
          return original.apply(this, args)
        marker.claimed = true
        const response = await original.apply(this, args)
        marker.body = await response.clone().json()
        marker.ready = response.ok
        await gate.promise
        window.fetch = original
        marker.released = true
        return response
      }
    },
    { url, method: accepted ? 'POST' : 'GET' },
  )
}

async function run(page, writes, activate) {
  await init(page, activate)
  const [a, b] = peers
  await select(page, activate, a)
  await prime(page, activate, a)
  check(
    'INT.switch.setup',
    submitted.length === Number(prior) && a.target !== b.target && a.thread === b.thread,
    '两目标同号会话，准备轮次及首发次数正确',
  )
  await input(page).fill(interrupt ? oldDraft : text)
  let trigger = send(page)
  if (interrupt) {
    await activate(stop(page))
    trigger = button(page.getByRole('dialog', { name: '停止当前任务？' }), '确认停止')
    await trigger.waitFor()
  }
  await hold(trigger, a.path + (!accepted ? '/control' : interrupt ? '/interrupt' : '/messages'))
  await activate(trigger)
  let control
  try {
    await page.waitForFunction(() => window.switchProbe.marker.ready)
    const marker = await page.evaluate(() => window.switchProbe.marker)
    const match = accepted
      ? confirmed(marker.body, a, submitted.at(-1), interrupt ? 'interrupt' : 'message')
      : marker.body.targetId === a.target &&
        marker.body.thread.id === a.thread &&
        marker.body.epoch === a.epoch
    check(
      'INT.switch.held',
      !marker.released && match && submitted.length === desired,
      '原服务控制读取或写入回执已到，保持原样等待交付',
    )
    await stage('held')
    if (!interrupt) {
      await until(async () => (await input(page).isEditable()) && (await input(page).inputValue()) === '')
      await input(page).fill(oldDraft)
    }
    await select(page, activate, b, true)
    check(
      'INT.switch.peer',
      (await input(page).inputValue()) === '' &&
        (await page.locator('.message.user').count()) === 0 &&
        (await stop(page).count()) === 0,
      '另一同号会话没有原消息、停止入口和草稿',
    )
    await input(page).fill(newDraft)
    await stage('switched')
    control = page.waitForResponse((r) => r.url() === b.path + '/control' && r.ok())
  } finally {
    await page.evaluate(() => window.switchProbe.release())
  }
  await page.waitForFunction(() => window.switchProbe.marker.released)
  await verifyControl(control, b)
  await ticks(page)
  check(
    'INT.switch.released',
    (await input(page).inputValue()) === newDraft &&
      (await page.locator('.message.user').count()) === 0 &&
      !(await button(page, '发送失败').count()) &&
      !(await stop(page).count()) &&
      submitted.length === desired,
    '旧响应没有覆盖新稿或显示在新会话',
  )
  await select(page, activate, a)
  const original = page.locator('.message.user').filter({ hasText: text })
  if (interrupt) {
    if (accepted) await page.locator('.composer-stop').waitFor({ state: 'hidden' })
    else await stop(page).waitFor()
  } else {
    await original.waitFor()
    if (!accepted) await button(page, '发送失败').waitFor()
  }
  const expectedFailure = Number(!interrupt && !accepted)
  check(
    'INT.switch.return',
    (interrupt || (await original.count()) === 1) &&
      (await button(page, '发送失败').count()) === expectedFailure &&
      (await input(page).inputValue()) === oldDraft &&
      submitted.length === desired,
    '返回原目标后确认发送或失败状态、停止入口及后写的原稿',
  )
  await select(page, activate, b)
  await stage('returned')
  check(
    'INT.switch.draft',
    (await input(page).inputValue()) === newDraft &&
      submitted.length === desired &&
      !(await page.locator('.message.user').count()) &&
      !(await stop(page).count()),
    '再次切入另一目标仍保留手动输入，没有自动重放',
  )
}

await pair(() => fixture(narrow, run, permit))
