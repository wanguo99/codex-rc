// Two separate devices share only the disposable server-side account, never browser state.
import { api, mode, narrow, password, origin, login, fixture, pair, check } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

async function device(visit) {
  const { select, permit } = readerAccess()
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const targets = page.waitForResponse(api + 'targets')
      await page.goto(origin)
      await login(page, 'admin', password, activate)
      const target = (await (await targets).json()).items[0]
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      await row.waitFor()
      const id = await row.getAttribute('data-thread-id')
      const path = select(api + 'targets/' + encodeURIComponent(target.id), id)
      const reading = path + '/reading?'
      const observed = []
      page.on('request', (r) => {
        if (r.url().startsWith(reading)) observed.push(r.method())
      })
      const response = (method) =>
        page.waitForResponse((r) => r.request().method() === method && r.url().startsWith(reading))
      const first = response('GET')
      const history = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
      await activate(row)
      const firstPage = await (await history).json()
      const read = await first
      const state = await read.json()
      const params = new URL(read.url()).searchParams
      const chat = page.locator('.chat .transcript')
      await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollHeight > 2200)
      await page.evaluate(() => document.fonts.ready)
      check(
        'W12-227.' + state.revision,
        read.ok() &&
          !read.headers()['x-rc-stub'] &&
          params.get('archived') === 'false' &&
          !!params.get('scope') &&
          firstPage.targetId === target.id &&
          firstPage.threadId === id &&
          !!firstPage.epoch &&
          params.get('epoch') === firstPage.epoch &&
          Number.isSafeInteger(state.revision) &&
          state.revision >= 0,
        '新设备按同一目标、代次、线程、账号作用域和非归档状态读取有效修订',
      )
      await visit({ page, chat, state, observed, response, writes, reading, scope: params.get('scope') })
    },
    permit,
  )
}
const markFields = ['block', 'fraction', 'item', 'offset', 'pages', 'turn', 'width']
function matches(a, b) {
  return (
    !!a &&
    !!b &&
    Object.keys(a).sort().join() === markFields.join() &&
    markFields.every((k) =>
      ['fraction', 'offset'].includes(k)
        ? Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.abs(b[k])
        : a[k] === b[k],
    )
  )
}
async function move(chat, top) {
  await chat.evaluate(
    (el, { top, touch }) => {
      el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
      el.scrollTop = top
      el.dispatchEvent(new Event('scroll'))
    },
    { top, touch: narrow },
  )
}
await pair(async () => {
  let saved, owner
  const goal = 420
  await device(async ({ page, chat, state, observed, response, scope }) => {
    owner = scope
    await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1000)
    check(
      'W12-225',
      state.revision === 0 && state.mark === null && observed.join() === 'GET',
      '初始无书签，读取一次后跟随最新',
    )
    const ack = response('PATCH')
    await move(chat, goal)
    const write = await ack
    const req = write.request().postDataJSON()
    const receipt = await write.json()
    saved = req.mark
    check(
      'W12-228',
      write.ok() &&
        req.revision === 0 &&
        saved?.item === 'answer' &&
        saved.turn === 'synthetic-turn' &&
        saved.pages === 1 &&
        saved.width > 0 &&
        saved.block >= 0 &&
        Number.isFinite(saved.offset) &&
        observed.join() === 'GET,PATCH' &&
        receipt.revision === 1 &&
        matches(receipt.mark, saved),
      '向上滚动后按原修订发出一次位置写入，校验完整位置、返回修订和写入次数',
    )
    await page.waitForFunction(() =>
      history.state?.codexRcReadingPositions?.some((b) => b.version === 1 && !b.pending),
    )
    const row = await page.evaluate(() => history.state.codexRcReadingPositions.find((b) => b.version === 1))
    check(
      'W12-222',
      row.account === scope && matches(row.mark, saved) && observed.join() === 'GET,PATCH',
      '本页的已确认位置仅含轮次、项目和定位字段，绑定当前已核验的账号',
    )
    async function advanceFirst() {
      const ack = response('PATCH')
      await move(chat, 300)
      const write = await ack
      const req = write.request().postDataJSON()
      const receipt = await write.json()
      check(
        'W12-228.next',
        write.ok() &&
          req.revision === 1 &&
          receipt.revision === 2 &&
          !matches(req.mark, saved) &&
          matches(receipt.mark, req.mark) &&
          observed.join() === 'GET,PATCH,PATCH',
        '第二台设备仍持有修订 1 时，首台明确滚动并成功写入修订 2',
      )
      return receipt.mark
    }
    await device(async ({ page, chat, state, observed, scope, response }) => {
      check(
        'W12-227.readback',
        scope === owner && state.revision === 1 && matches(state.mark, saved),
        '独立设备读回第一台设备刚写入的修订和位置',
      )
      await page.waitForFunction(
        (y) => Math.abs(document.querySelector('.chat .transcript')?.scrollTop - y) <= 3,
        goal,
      )
      const delta = await chat.evaluate(async (el, y) => {
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        return Math.abs(el.scrollTop - y)
      }, goal)
      check(
        'W12-207',
        delta <= 3 && observed.join() === 'GET',
        '同宽设备恢复锚点，漂移不超过 3 px，恢复本身不产生 PATCH',
      )
      const advanced = await advanceFirst()
      const conflict = response('PATCH')
      await move(chat, 240)
      const failed = await conflict
      const rejection = await failed.json()
      await page.waitForFunction(() =>
        history.state?.codexRcReadingPositions?.some((row) => row.version === null && !row.pending),
      )
      await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      )
      check(
        'W12-230',
        failed.request().postDataJSON().revision === 1 &&
          failed.status() === 409 &&
          !failed.headers()['x-rc-stub'] &&
          rejection.code === (mode === 'rust' ? 'STALE_SCOPE' : 'READING_POSITION_CHANGED') &&
          observed.join() === 'GET,PATCH',
        '旧修订写入得到 409，清除待发并要求刷新版本，未自动重试',
      )
      const refreshed = response('GET')
      const confirm = response('PATCH')
      await move(chat, 155)
      const current = await (await refreshed).json()
      const next = await confirm
      const intent = next.request().postDataJSON()
      const persisted = await next.json()
      await page.waitForFunction(() =>
        history.state?.codexRcReadingPositions?.some((row) => row.version === 3 && !row.pending),
      )
      const local = await page.evaluate(() =>
        history.state.codexRcReadingPositions.find((row) => row.version === 3),
      )
      check(
        'W12-230.new',
        current.revision === 2 &&
          matches(current.mark, advanced) &&
          intent.revision === 2 &&
          !matches(intent.mark, failed.request().postDataJSON().mark) &&
          next.ok() &&
          persisted.revision === 3 &&
          matches(persisted.mark, intent.mark) &&
          matches(local.mark, intent.mark) &&
          observed.join() === 'GET,PATCH,GET,PATCH',
        '新滚动先重读另一台写入的修订 2，再提交本次新位置一次，确认返回修订 3',
      )
    })
  })
})
