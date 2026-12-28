// The service must return advancing, correctly scoped pages on all three
// explicit reads. Mutate only two delivered copies, then replay no request.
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

const reader = readerAccess()
const params = (r) => new URL(r.url()).searchParams
async function run(page, writes, activate) {
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const active = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha current', { exact: true }) })
  const id = await active.getAttribute('data-thread-id')
  const url = reader.select(api + 'targets/' + encodeURIComponent(target.id), id) + '/transcript?'
  const panel = page.locator('.chat .transcript')
  const older = button(panel, '加载更早消息')
  const alert = panel.getByRole('alert')
  const retry = button(panel, '重试读取')
  const chapter = (n) => panel.getByText('Chapter ' + n, { exact: true })
  const replies = []
  page.on('response', (r) => {
    if (r.url().startsWith(url)) replies.push(r)
  })
  await activate(active.locator('.thread-row'))
  await chapter(0).waitFor()
  if (mode === 'python') await chapter(2).waitFor()
  await page.locator('.transcript-content > button:enabled').first().waitFor()
  const head = await replies[0].json()
  const cursor = (await replies.at(-1).json()).nextCursor
  const before = replies.length
  const next = mode === 'python' ? 3 : 1
  check(
    'FE5.validation.ready',
    !!cursor &&
      before === (mode === 'python' ? 2 : 1) &&
      !!head.epoch &&
      head.targetId === target.id &&
      head.threadId === id &&
      (await older.isEnabled()) &&
      !(await chapter(next).count()),
    '首屏和可选预取已成功，下一次读取必须使用服务刚刚确认的游标',
  )
  await page.evaluate(
    ({ url, cursor }) => {
      const request = window.fetch.bind(window)
      const state = (window.pageCopies = { count: 0 })
      window.fetch = async (path, options) => {
        const dest = new URL(path, location.href)
        const response = await request(path, options)
        if (!dest.href.startsWith(url) || dest.searchParams.get('cursor') !== cursor) return response
        const n = ++state.count
        if (n > 2) return response
        const copy = await response.clone().json()
        if (n === 1) copy.turns = null
        if (n === 2) copy.nextCursor = cursor
        return new Response(JSON.stringify(copy), {
          status: response.status,
          headers: { 'Content-Type': 'application/json' },
        })
      }
    },
    { url, cursor },
  )
  for (let n = 1; n <= 3; n++) {
    const [r] = await Promise.all([
      page.waitForResponse((r) => r.url().startsWith(url) && params(r).get('cursor') === cursor),
      activate(older),
    ])
    const v = await r.json()
    const wire =
      r.ok() &&
      r.request().method() === 'GET' &&
      r.request().headers()['x-rc-device'] === deviceId &&
      params(r).get('archived') === 'false' &&
      v.targetId === target.id &&
      v.threadId === id &&
      v.epoch === head.epoch &&
      v.turns.some((t) => t.items.some((i) => i.id === 'paragraph-' + next)) &&
      !!v.nextCursor &&
      v.nextCursor !== cursor
    if (n < 3)
      await alert.filter({ hasText: n === 1 ? '会话消息格式不兼容。' : '历史分页游标未推进。' }).waitFor()
    else await chapter(next).waitFor()
    const valid =
      wire &&
      (await page.evaluate(() => window.pageCopies.count)) === n &&
      replies.length === before + n &&
      !(await retry.count()) &&
      (await chapter(0).count()) === 1
    if (n < 3)
      check(
        n === 1 ? 'W12-069' : 'W12-079',
        valid && (await older.isEnabled()) && !(await chapter(next).count()),
        n === 1
          ? '实收有效 H108，仅交付副本缺失轮次，报格式不兼容。原页仍在，无暂时故障重试，也未自动取页'
          : '实收推进的 H108，仅交付副本沿用同一游标，提示未推进，仍保留原页而未错误拼接',
      )
    else
      check(
        'FE5.validation.recovered',
        valid &&
          (await chapter(next).count()) === 1 &&
          !(await alert.count()) &&
          !writes.some((u) => u.endsWith('/messages')),
        '第三次明确点击，原页和未改写的后续页各出现一次，清除错误，无自动重发',
      )
  }
}
await pair(() => fixture(narrow, run, reader.permit))
