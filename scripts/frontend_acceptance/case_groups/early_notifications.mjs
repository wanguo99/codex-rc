import { check } from './check.mjs'

const gestures = ['click', 'tap', 'Enter', 'Space']
const item = (key, ids) => ids[gestures.indexOf(key)]
const failure = '操作未确认，请检查网络和系统通知权限后重新打开设置。'
const request = (method, data) => ({ method, data, device: 'inventory' })
const read = request('GET', null)
const update = (data) => request('PUT', data)
const test = request('POST', {})

export async function failed(retry, on, status, history) {
  const id = 'W24-217'
  check(
    id,
    [await retry.isEnabled(), await on.count(), await status.innerText(), history],
    [true, 0, failure, [read]],
  )
}
export async function retried(key, retry, on, status, history, trace) {
  const id = 'W24-226'
  const success = key === 'Space'
  const control = success ? on : retry
  await control.waitFor()
  check(
    id,
    [await control.isEnabled(), await status.isVisible(), history, trace],
    [true, !success, Array(gestures.indexOf(key) + 2).fill(read), []],
  )
}
export async function successes(t, fixture, activate) {
  // Each input gets its own initial failure and a successful explicit retry.
  const ids = ['W24-218', 'W24-219', 'W24-220', 'W24-221']
  for (const key of gestures) {
    const { on, retry, status, history, trace } = await fixture(t, { controls: { errors: ['GET'] } })
    await status.getByText(/操作未确认/).waitFor()
    await activate(retry, key)
    await on.waitFor()
    check(
      item(key, ids),
      [await retry.count(), await on.isEnabled(), await status.count(), history, await trace()],
      [0, true, 0, [read, read], []],
    )
  }
}
export async function support(stub, p, on, field, history, trace) {
  const id = stub.insecure ? 'W24-230' : stub.noWorkerAPI ? 'W24-231' : stub.noPush ? 'W24-232' : 'W24-233'
  const text = await p.getByText(/请使用 HTTPS.*iPhone/).innerText()
  check(
    id,
    [await on.isDisabled(), await field.isEnabled(), text.includes('先添加到主屏幕'), history, trace],
    [true, true, true, [read], []],
  )
}
export async function permission(page, result) {
  const denied = result === 'denied',
    id = denied ? 'W24-239' : 'W24-240'
  check(
    id,
    [
      await page.status.innerText(),
      await page.on.isDisabled(),
      await page.panel.getByText(/请先在系统设置中/).isVisible(),
      page.history,
      await page.trace(),
    ],
    ['未获得通知权限。', denied, denied, [read], ['prompt']],
  )
}
export async function unready(stub, status, history, trace) {
  const id = stub.noWorker ? 'W24-242' : 'W24-243'
  check(
    id,
    [await status.innerText(), history, trace],
    ['通知服务尚未就绪，请刷新页面后再试。', [read], ['prompt', 'registration']],
  )
}
export async function error(stub, status, on, history) {
  const id = stub.noKeys ? 'W24-251' : stub.throwAt === 'prompt' ? 'W24-249' : 'W24-250'
  const trace = await on.page().evaluate(() => window.trace)
  check(
    id,
    [await status.innerText(), await on.isEnabled(), history, trace.at(-1)],
    [failure, true, [read], stub.throwAt ?? 'subscribe'],
  )
}

const registration = update({
  subscription: {
    endpoint: 'https://fixture.invalid/notification',
    keys: { auth: 'fixture', p256dh: 'fixture' },
  },
})
const removal = update({ subscription: null })
export async function subscribed(key, stub, p, off, send, history, seen) {
  const id = item(key, ['W24-235', 'W24-236', 'W24-237', 'W24-238'])
  check(
    id,
    [await off.isEnabled(), await send.isVisible(), seen[0], history],
    [true, true, 'prompt', [read, registration]],
  )
  const replace = stub.oldKey && stub.oldKey[0] !== 251
  const existing = stub.noExisting ? 'W24-244' : !stub.oldKey ? 'W24-247' : replace ? 'W24-246' : 'W24-245'
  const remove = !stub.noExisting && (!stub.oldKey || replace)
  check(
    existing,
    [seen, await p.evaluate(() => window.received)],
    [
      ['prompt', 'registration', 'get', ...(remove ? ['unsubscribe'] : []), 'subscribe'],
      [true, 251, 255, 1],
    ],
  )
  const fields = 'W24-248'
  check(fields, history.at(-1), registration)
}
export function held(key, history, seen, trace) {
  const id = item(key, ['W24-254', 'W24-255', 'W24-256', 'W24-257'])
  check(id, [history, trace], [[read, registration, removal], seen])
}
export async function removed(key, stub, on, send, history, trace) {
  const id = item(key, ['W24-254', 'W24-255', 'W24-256', 'W24-257'])
  check(
    id,
    [await on.isEnabled(), await send.count(), trace],
    [true, 0, ['registration', 'get', ...(stub.noExisting ? [] : ['unsubscribe'])]],
  )
  if (stub.noExisting) {
    const empty = 'W24-260'
    check(empty, [history.at(-1), trace], [removal, ['registration', 'get']])
  }
}
export function retired(hold, trace, history) {
  const id = hold === 'get' ? 'W24-252' : 'W24-253'
  check(
    id,
    [history, trace],
    [[read], ['prompt', 'registration', 'get', ...(hold === 'get' ? [] : ['unsubscribe', 'subscribe'])]],
  )
}

export async function about(panel, field) {
  const immediate = 'W24-228'
  check(immediate, await panel.getByText('本机设置即时生效，退出登录后清除。').isVisible(), true)
  const disclosure = 'W24-268'
  const text = await panel.getByText(/api.day.app/).innerText()
  check(
    disclosure,
    ['系统推送未开启或发送失败', '设备密钥', '事件类型', '临时跳转链接', '不含会话正文'].every((x) =>
      text.includes(x),
    ),
    true,
  )
  const masked = 'W24-264'
  check(masked, await field.evaluate((el) => [el.type, el.maxLength, el.autocomplete, el.value]), [
    'password',
    128,
    'off',
    '',
  ])
}
export async function validate(text, field, add) {
  const raw = await field.inputValue()
  const id = text.trim() !== text ? 'W24-265' : /[^A-Za-z0-9]/.test(text) ? 'W24-267' : 'W24-266'
  check(id, [raw, await add.isEnabled()], [text, /^[A-Za-z0-9_-]{8,128}$/.test(text.trim())])
}
export async function editing(key, history, field) {
  const id = 'W24-264'
  check(id, [history.length, await field.inputValue()], [1 + 2 * gestures.indexOf(key), '  demo-only_1 '])
}
export async function added(key, remove, send, field, history) {
  const id = item(key, ['W24-269', 'W24-270', 'W24-271', 'W24-272'])
  check(
    id,
    [history.at(-1), history.length, await field.count(), await remove.isEnabled(), await send.isEnabled()],
    [update({ barkKey: 'demo-only_1' }), 2 + 2 * gestures.indexOf(key), 0, true, true],
  )
  const trimmed = 'W24-265'
  check(trimmed, history.at(-1).data, { barkKey: 'demo-only_1' })
}
export async function cleared(key, field, send, add, history) {
  const id = item(key, ['W24-273', 'W24-274', 'W24-275', 'W24-276'])
  check(
    id,
    [history.at(-1), history.length, await field.inputValue(), await add.isDisabled(), await send.count()],
    [update({ barkKey: null }), 3 + 2 * gestures.indexOf(key), '', true, 0],
  )
}

export async function receipt(key, channel, history, status, on, send) {
  const id = item(key, ['W24-280', 'W24-281', 'W24-282', 'W24-283'])
  check(
    id,
    [history.length, history.slice(-2), await send.isEnabled()],
    [3 + 2 * gestures.indexOf(key), [test, read], true],
  )
  const [result, text] = {
    web: ['W24-284', '系统推送服务已接收，请查看本机通知。'],
    bark: ['W24-285', 'Bark 已接收，请查看手机通知。'],
    failed: ['W24-286', '发送失败，请检查通知权限或 Bark 密钥。'],
  }[channel]
  check(result, [await status.innerText(), history.at(-1)], [text, read])
  if (channel === 'bark') {
    const expired = 'W24-287'
    check(
      expired,
      [await on.isVisible(), await send.isEnabled(), history.slice(-2)],
      [true, true, [test, read]],
    )
  }
}
export async function busy(send, off, history) {
  const id = 'W24-288'
  check(id, [await send.isDisabled(), await off.isDisabled(), history], [true, true, [read, test]])
}
export async function left(history, send) {
  const id = 'W24-289'
  check(id, [await send.count(), history], [0, [read, test]])
}
export async function unknown(method, requests, status, off, send) {
  const id = { POST: 'W24-290', GET: 'W24-291', PUT: 'W24-227' }[method]
  check(
    id,
    [await status.innerText(), await off.isEnabled(), await send.isEnabled(), requests],
    [failure, true, true, method === 'GET' ? ['POST', 'GET'] : [method]],
  )
}
