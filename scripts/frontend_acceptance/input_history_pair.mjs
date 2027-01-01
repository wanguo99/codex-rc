import assert from 'node:assert/strict'
import { button, check, fixture, narrow, pair, mode } from './registry_fixture.mjs'
import { open, epoch, selected, permit } from './delivery_fixture.mjs'

const variant = process.env.RC_TASK_SCENARIO
const allow = (r) => r.method() === 'PATCH' && permit(r)
const draft = 'Keep recall draft'
const value = (input, text) => input.evaluate((el, t) => el.value === t, text)
const notice = (p, text) => p.getByText(text, { exact: true })
async function run(page, _writes, activate) {
  const records = []
  page.on('response', (r) => {
    if (r.url().includes('/transcript?')) records.push(r)
  })
  const { input, session, control } = await open(page, activate)
  const thread = control.thread.id,
    target = control.targetId
  const chat = page.locator('.chat .transcript')
  await chat.getByText('Current synthetic page', { exact: true }).waitFor()
  // The live frame can paint the same text before Playwright receives
  // the HTTP event. Await the application's own response in either order.
  async function visiblePage(url) {
    const r = records.findLast((r) => r.url() === url) ?? (await page.waitForResponse(url))
    return [r, await r.json()]
  }
  const [first, head] = await visiblePage(selected + '/transcript?archived=false')
  let current = head
  const valid = (r) =>
    r.ok() && r.request().method() === 'GET' && r.request().headers()['x-rc-device'] === session.deviceId
  const scoped = (row) => row.threadId === thread && row.targetId === target && row.epoch === epoch
  assert.ok(
    valid(first) &&
      scoped(current) &&
      current.nextCursor &&
      current.turns.every((t) => t.items.every((i) => i.type !== 'userMessage')),
  )
  const url = (c) => selected + '/transcript?' + new URLSearchParams({ archived: 'false', cursor: c })
  const prefetched = current.prefetchOlder === true
  if (prefetched) {
    await chat.getByText('Older reply 2.', { exact: true }).waitFor()
    const [pre, loaded] = await visiblePage(url(current.nextCursor))
    assert.ok(
      valid(pre) &&
        scoped(loaded) &&
        loaded.nextCursor &&
        loaded.turns.every((t) => t.items.every((i) => i.type !== 'userMessage')),
    )
    current = loaded
  }
  const earlier = records.filter((r) => new URL(r.url()).searchParams.has('cursor'))
  assert.equal(earlier.length, Number(prefetched))
  const up = button(page, '上一条历史输入')
  const down = button(page, '下一条历史输入')
  const prev = () => (narrow ? activate(up) : input.press('ArrowUp'))
  const next = () => (narrow ? activate(down) : input.press('ArrowDown'))
  const mark = async () => chat.evaluate((el) => [el.scrollTop, el.scrollHeight, el.innerText])
  const render = () =>
    page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  await input.fill(draft)
  await chat.evaluate((el) => (el.scrollTop = Math.round((el.scrollHeight - el.clientHeight) * 0.54)))
  await render()
  const before = await mark()
  assert.ok(before[0] > 0)
  const asked = []
  page.on('request', (r) => {
    if (r.url().startsWith(selected + '/transcript?') && new URL(r.url()).searchParams.has('cursor'))
      asked.push(r)
  })
  const path = url(current.nextCursor)
  if (variant === 'cursor') {
    // Hold one original reply after the browser received it, so aborting
    // the read cannot prevent testing that a late result is ignored.
    const loading = notice(page, '正在读取历史输入…')
    const firstOnly = async () => {
      const r = await asked.at(-1).response()
      const data = await r.json()
      return (
        valid(r) &&
        r.url() === path &&
        scoped(data) &&
        data.nextCursor &&
        data.nextCursor !== current.nextCursor
      )
    }
    for (const action of ['cancel', 'back', 'edit']) {
      await input.fill(draft)
      await page.evaluate((path) => {
        const native = window.fetch,
          gate = Promise.withResolvers()
        window.inputHeld = { release: gate.resolve, ready: false }
        window.fetch = async function (url, options) {
          if (new URL(url, location.href).href !== path || options.method !== 'GET')
            return Reflect.apply(native, this, arguments)
          window.fetch = native
          const reply = await Reflect.apply(native, this, arguments)
          const data = await reply.clone().json()
          window.inputHeld.signal = options.signal
          window.inputHeld.ready = true
          await gate.promise
          return new Response(JSON.stringify(data), {
            status: reply.status,
            headers: { 'Content-Type': 'application/json' },
          })
        }
      }, path)
      const n = asked.length
      await prev()
      await loading.waitFor()
      await page.waitForFunction(() => window.inputHeld.ready)
      await input.press('ArrowUp')
      assert.ok(asked.length === n + 1 && (await firstOnly()))
      if (action === 'cancel') {
        if (narrow)
          check(
            'W15-083',
            (await up.isDisabled()) &&
              (await down.isEnabled()) &&
              (await loading.isVisible()) &&
              asked.length === 1,
            '读取中单次在途，重复方向键合并。上一条锁定，下一条可取消',
          )
        await input.press('Escape')
      } else if (action === 'back') await next()
      else await input.fill('Edited instead')
      await loading.waitFor({ state: 'detached' })
      const stopped = await page.evaluate(() => {
        const { signal, release } = window.inputHeld
        release()
        return signal?.aborted
      })
      await render()
      const text = action === 'edit' ? 'Edited instead' : draft
      const retained = stopped && (await value(input, text)) && asked.length === n + 1
      check(
        action === 'cancel' ? 'W15-088' : action === 'edit' ? 'W15-091' : narrow ? 'W15-090' : 'W15-089',
        retained,
        action === 'cancel'
          ? 'Escape 中止真实读取，延后交付原响应仍保留草稿'
          : action === 'edit'
            ? '键入新文本中止真实读取，延后交付原响应不覆盖编辑'
            : narrow
              ? '轻触下一条中止读取，延后交付原响应不覆盖草稿'
              : '↓ 中止读取，延后交付原响应不覆盖草稿',
      )
    }
    assert.equal(asked.length, 3)
    await input.fill(draft)
    let repeat = false
    await page.route(
      path,
      async (route) => {
        const real = await route.fetch({ maxRedirects: 0, maxRetries: 0 }),
          data = await real.json()
        repeat = real.ok() && scoped(data) && !!data.nextCursor && data.nextCursor !== current.nextCursor
        await route.fulfill({ json: { ...data, nextCursor: current.nextCursor } })
      },
      { times: 1 },
    )
    await prev()
    if (prefetched) await notice(page, '历史 1/2').waitFor({ state: 'attached' })
    else await notice(page, '没有更早的可用输入').waitFor()
    await render()
    const after = await mark()
    check(
      'W15-084',
      repeat &&
        asked.length === 4 &&
        before[2] === after[2] &&
        Math.abs(before[0] - after[0]) < 2 &&
        (await value(input, prefetched ? 'Recall 3-3' : draft)),
      '三次用户中止均未跟进下一页，真实响应受控替换成重复游标后单次即停，聊天内容和阅读位置不变',
    )
    return
  }
  if (variant === 'pages') {
    const hold = Promise.withResolvers(),
      sent = Promise.withResolvers()
    await page.route(
      path,
      async (route) => {
        const r = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
        sent.resolve(r.ok() && scoped(await r.json()))
        await hold.promise
        await route.fulfill({ status: 422, json: { detail: 'fixture transcript failed' } })
      },
      { times: 1 },
    )
    try {
      await prev()
      await notice(page, '正在读取历史输入…').waitFor()
      await input.press('ArrowUp')
      await input.press('ArrowUp')
      assert.ok((await sent.promise) && asked.length === 1 && (await value(input, draft)))
      if (narrow) assert.ok((await up.isDisabled()) && (await down.isEnabled()))
    } finally {
      hold.resolve()
    }
    await notice(page, '历史输入读取失败，可再次尝试').waitFor()
    await render()
    check(
      'W15-086',
      (await value(input, draft)) && asked.length === 1 && (!narrow || (await up.isEnabled())),
      '首个原游标读真实返回后仅受控改成 422，提示可再次尝试，保留原稿，无即时自动重试',
    )
  }
  const skip = asked.length
  await prev()
  if (variant === 'empty') {
    await notice(page, '没有更早的可用输入').waitFor()
    await input.fill('Second draft')
    await input.press('Escape')
    check(
      'W15-085',
      asked.length === (prefetched ? 1 : 3) && (await value(input, 'Second draft')),
      '更早页只有助手消息，提示无可用输入，退出后未恢复上一份草稿。仅覆盖本轮无任何输入',
    )
    return
  }
  const expected = variant === 'ten' ? 10 : mode === 'python' ? 8 : 2
  // The narrow layout hides the count. Inspect the retained cursor in the DOM
  // and independently check each actual value shown in the textarea.
  const cursorReady = (n) => notice(page, '历史 ' + n + '/' + expected).waitFor({ state: 'attached' })
  await cursorReady(1)
  const loaded = asked.slice(skip)
  const count = variant === 'ten' ? (prefetched ? 1 : 3) : 4
  assert.equal(loaded.length, count)
  let cursor = current.nextCursor
  const seen = []
  for (const req of loaded) {
    const response = await req.response()
    const result = await response.json()
    assert.ok(
      req.url() === url(cursor) &&
        valid(response) &&
        scoped(result) &&
        result.nextCursor &&
        result.nextCursor !== cursor,
    )
    cursor = result.nextCursor
    const raw = result.turns
      .toReversed()
      .flatMap((t) => t.items.toReversed())
      .filter((i) => i.type === 'userMessage')
      .map((i) => i.text)
    for (const text of raw) if (!seen.includes(text)) seen.push(text)
  }
  assert.ok(seen.length >= expected && (await value(input, seen[0])))
  if (variant === 'pages') {
    check(
      narrow ? 'W15-082' : 'W15-081',
      asked[0].url() === path && loaded[0].url() === path && seen[0] === 'Recall 3-3',
      narrow
        ? '当前页无用户输入，轻触上一条，以相同设备和会话的游标读取更早文本'
        : '当前页无用户输入，键盘 ↑ 以相同设备和会话的游标读取更早文本',
    )
    if (narrow)
      check(
        'W15-087',
        asked.length === 5 && asked[0].url() === asked[1].url() && (await value(input, seen[0])),
        '受控失败后手动轻触上一条，复用原游标实际读取四页，显示第一条',
      )
  }
  for (let i = 1; i < expected; i++) {
    await prev()
    await cursorReady(i + 1)
    assert.ok(await value(input, seen[i]))
  }
  await input.press('ArrowUp')
  await render()
  const after = await mark()
  check(
    'W15-084',
    asked.length === skip + count &&
      (await value(input, seen[expected - 1])) &&
      (!narrow || (await up.isDisabled())) &&
      before[2] === after[2] &&
      before[1] === after[1] &&
      Math.abs(before[0] - after[0]) < 2,
    variant === 'ten'
      ? '真实较早页有重复文本，去重十条即停，仍有后续游标且聊天正文和滚动位置不动'
      : '真实有后续游标时最多四页，按去重顺序召回，聊天正文和滚动位置不动',
  )
  for (let i = expected; i > 0; i--) await next()
  assert.ok(await value(input, draft))
}
await pair(() => fixture(narrow, run, allow))
