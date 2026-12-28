// Three separate devices on a temporary account, using only service-issued cursors.
// Hold real preference delivery for the latter devices until the first page has painted.
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const rust = mode === 'rust'
const query = (r) => new URL(r.url()).searchParams
const watched = (p) => {
  p.catch(() => {})
  return p
}
const bounded = (p) =>
  Promise.race([p, new Promise((_, reject) => setTimeout(() => reject(Error()), 10000).unref())])
const same = (a, b) =>
  a &&
  b &&
  ['turn', 'item', 'width', 'pages', 'block'].every((k) => a[k] === b[k]) &&
  ['offset', 'fraction'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(b[k])),
  )
const devices = new Set()
let address, mark, revision
const geometry = (chat) =>
  chat.evaluate((el) => ({
    top: el.scrollTop,
    height: el.scrollHeight,
    follow: el.classList.contains('follow-latest'),
  }))
const move = (chat, top) =>
  chat.evaluate(
    (el, { top, touch }) => {
      el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
      el.scrollTop = top
      el.dispatchEvent(new Event('scroll'))
    },
    { top, touch: narrow },
  )
async function open(test) {
  const { select, permit } = readerAccess()
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const release = Promise.withResolvers()
      const hold = Promise.withResolvers(),
        proceed = Promise.withResolvers(),
        finished = Promise.withResolvers()
      const delayed = test !== 'save'
      let held = false
      if (delayed) {
        await page.route('**/targets/*/preferences', async (route) => {
          const q = route.request()
          if (q.method() !== 'GET' || new URL(q.url()).origin !== origin) return route.fallback()
          const response = await route.fetch({ maxRedirects: 0 })
          await release.promise
          await route.fulfill({ response })
        })
      }
      const init = watched(page.waitForResponse(api + 'targets'))
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      devices.add(deviceId)
      const target = (await (await init).json()).items[0]
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      const id = await row.getAttribute('data-thread-id')
      const path = select(api + 'targets/' + encodeURIComponent(target.id), id)
      const url = path + '/transcript?',
        reading = path + '/reading?'
      const entries = [],
        records = [],
        positions = []
      const chat = page.locator('.chat .transcript')
      const more = button(chat, '加载更早消息')
      const enabled = page.locator('.transcript-content > button:enabled').first()
      const bubble = (n) => chat.getByText('Page ' + n + ' paragraph 0', { exact: true })
      const head = rust ? 0 : 2
      page.on('request', (q) => {
        if (q.url().startsWith(url)) entries.push(q)
        if (q.url().startsWith(reading)) positions.push(q)
      })
      page.on('response', (r) => {
        if (r.url().startsWith(url)) records.push(r)
      })
      if (delayed)
        await page.route(
          (r) => r.href.startsWith(url),
          async (route) => {
            const q = route.request()
            if (held || q.method() !== 'GET' || !query(q).has('cursor') || !positions.length)
              return route.fallback()
            held = true
            const response = await route.fetch({ maxRedirects: 0 })
            const body = await response.json()
            hold.resolve({ q, response, body })
            await proceed.promise
            if (test === 'lost') await route.abort('failed')
            else await route.fulfill({ response })
            finished.resolve()
          },
        )
      const state = watched(
        page.waitForResponse((r) => r.url().startsWith(reading) && r.request().method() === 'GET'),
      )
      const save = () =>
        watched(page.waitForResponse((r) => r.url().startsWith(reading) && r.request().method() === 'PATCH'))
      await activate(row.locator('.thread-row'))
      await bubble(head).waitFor()
      await more.waitFor()
      if (delayed) {
        await enabled.waitFor()
        if (positions.length) throw Error()
        release.resolve()
      }
      const read = await state
      const old = await read.json()
      if (!delayed) {
        await enabled.waitFor()
        let index = head
        while (index < 3) {
          const before = await records.at(-1).json()
          const reply = watched(
            page.waitForResponse(
              (r) => r.url().startsWith(url) && query(r).get('cursor') === before.nextCursor,
            ),
          )
          await activate(more)
          const prior = await reply
          const pageData = await prior.json()
          index += pageData.turns.length
          await bubble(index).waitFor()
          await enabled.waitFor()
        }
        const ack = save()
        await move(chat, 380)
        const reply = await ack
        const data = await reply.json()
        mark = data.mark
        revision = data.revision
        address = read.url()
        check(
          'FE5.restore.saved',
          old.revision === 0 &&
            read.ok() &&
            reply.ok() &&
            revision > 0 &&
            mark.item === 'paragraph-' + index &&
            mark.turn === 'earlier-' + index &&
            mark.pages > 1 &&
            same(mark, reply.request().postDataJSON().mark) &&
            positions.length === 2,
          '首台设备手动前翻、滚动后，通过实际 H103 保存跨页书签',
        )
      } else {
        const { q, response, body } = await bounded(hold.promise)
        const prior = await records.at(-1).json()
        const count = entries.length
        const before = await geometry(chat)
        const current = await read.json()
        let ack
        try {
          check(
            'FE5.restore.start.' + test,
            read.ok() &&
              address === read.url() &&
              same(current.mark, mark) &&
              current.revision === revision &&
              devices.size === (test === 'lost' ? 2 : 3) &&
              response.ok() &&
              body.threadId === id &&
              body.targetId === target.id &&
              body.epoch === prior.epoch &&
              query(q).get('cursor') === prior.nextCursor &&
              !!prior.nextCursor &&
              count === (rust ? 2 : 3) &&
              !prior.turns.some((t) => t.id === mark.turn) &&
              before.top > 1000 &&
              before.follow &&
              (await more.isDisabled()),
            '新设备先展示当前首屏，以真实偏好和书签沿首屏游标补读，目标、代次、会话一致',
          )
          if (test === 'moved') {
            ack = save()
            await move(chat, 680)
          }
        } finally {
          proceed.resolve()
        }
        await bounded(finished.promise)
        await enabled.waitFor()
        await page.waitForLoadState('networkidle')
        const after = await geometry(chat)
        const retained =
          entries.length === count &&
          !(await bubble(head + 1).count()) &&
          (await bubble(head).count()) === 1 &&
          after.height === before.height &&
          (await more.isEnabled())
        if (test === 'lost') {
          const fail = page.getByText(/更早记录暂未加载|历史暂时无法读取|正在恢复历史消息|历史读取繁忙/)
          check(
            'W12-220',
            retained &&
              positions.length === 1 &&
              after.follow &&
              Math.abs(before.top - after.top) <= 3 &&
              !(await fail.count()) &&
              !(await button(page, '重试').count()),
            '书签补读实际回包丢失，保留授权首屏及跟随位置，未追加错误条、重试按钮或新的写入',
          )
        } else {
          const reply = await ack
          const data = await reply.json()
          check(
            'W12-251',
            retained &&
              reply.ok() &&
              data.revision > revision &&
              positions.length === 2 &&
              data.mark.item === 'paragraph-' + head &&
              same(data.mark, reply.request().postDataJSON().mark) &&
              !after.follow &&
              Math.abs(after.top - 680) <= 3,
            '旧锚点补读在途时人工滚动，迟到页未覆盖新位置，后续仅将用户最后所见写回',
          )
        }
      }
      check(
        'FE5.restore.scope.' + test,
        entries.every(
          (q) =>
            q.method() === 'GET' &&
            q.headers()['x-rc-device'] === deviceId &&
            query(q).get('archived') === 'false',
        ) &&
          positions.every((q) => q.url() === address && q.headers()['x-rc-device'] === deviceId) &&
          writes.every(
            (url) => url === api + 'auth/login' || url === address || url.endsWith('/preferences'),
          ),
        '同一作用域和独立设备，仅有登录、阅读位置和已读标记写入',
      )
    },
    permit,
  )
}
await pair(async () => {
  for (const test of ['save', 'lost', 'moved']) await open(test)
})
