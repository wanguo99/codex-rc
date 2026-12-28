// Select two scoped rows without starting or resuming the cold one.
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const readers = [readerAccess(), readerAccess()]
const permit = (req) => readers.some((reader) => reader.permit(req))
async function run(page, writes, activate, space = false) {
  const subscriptions = []
  page.on('websocket', (socket) =>
    socket.on('framesent', ({ payload }) => {
      const f = JSON.parse(payload)
      if (f.type === 'transcript.subscribe') subscriptions.push(f)
    }),
  )
  const first = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await first).json()).items[0].id
  const base = api + 'targets/' + encodeURIComponent(target)
  const row = (title) => page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
  const chat = page.locator('.chat')
  const answer = chat.getByText('alpha paired message', { exact: true })
  const restore = button(page, '恢复会话')
  const back = button(page, '返回会话列表')
  async function open(title, index, key = null) {
    const active = index === 0
    const entry = row(title)
    const control = entry.locator('.thread-row')
    const id = await entry.getAttribute('data-thread-id')
    const path = readers[index].select(base, id)
    const before = subscriptions.length
    const snapshot = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
    const position = page.waitForResponse(
      (r) => r.request().method() === 'GET' && r.url().startsWith(path + '/reading?'),
    )
    if (key) await control.focus()
    const focused =
      !key || (await control.evaluate((el) => el === document.activeElement && el.tagName === 'BUTTON'))
    if (key) await page.keyboard.press(key)
    else await activate(control)
    const [history, read] = await Promise.all([snapshot, position])
    const body = await history.json()
    const mark = await read.json()
    const params = new URL(read.url()).searchParams
    const heading = chat.getByRole('heading', { name: title, exact: true })
    await heading.waitFor()
    await (active ? answer : restore).waitFor()
    const current = subscriptions.at(-1)
    const scoped =
      history.ok() &&
      history.request().method() === 'GET' &&
      history.request().headers()['x-rc-device'] === deviceId &&
      body.targetId === target &&
      body.threadId === id &&
      !!body.epoch &&
      read.ok() &&
      Number.isSafeInteger(mark.revision) &&
      !!params.get('scope') &&
      params.get('archived') === 'false' &&
      params.get('epoch') === body.epoch &&
      subscriptions.length === before + 1 &&
      current.scope.target === target &&
      current.scope.threadId === id &&
      current.scope.epoch === body.epoch &&
      (before === 0 || current.subscription > subscriptions[before - 1].subscription)
    const action =
      key === 'Enter'
        ? 'W08-073'
        : key === 'Space'
          ? 'W08-074'
          : !active
            ? 'FE4.history.activate'
            : narrow
              ? 'W08-072'
              : 'W08-071'
    check(
      action,
      focused &&
        scoped &&
        (await heading.isVisible()) &&
        (!narrow || (await back.isVisible())) &&
        (active
          ? (await answer.isVisible()) && !(await restore.count())
          : !(await answer.count()) && (await restore.isEnabled())),
      (key || (narrow ? '触摸' : '点击')) +
        ' 以原生会话号、目标与代次打开当前行，核对 H108、H102 与唯一新订阅，标题和消息状态一致',
    )
    if (!active)
      check(
        'W10-042',
        body.turns.length === 0 &&
          (await restore.isEnabled()) &&
          !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?')),
        '未接入历史显示原会话标题和恢复入口，未自动恢复或新建轮次',
      )
  }
  if (space) return open('alpha current', 0, 'Space')
  await open('alpha current', 0)
  if (narrow) await activate(back)
  await open('alpha history', 1, narrow ? null : 'Enter')
}
await pair(async () => {
  await fixture(narrow, run, permit)
  // H102 is cached on reselect. Use a new isolated client for the other keyboard route.
  if (!narrow) await fixture(false, (...args) => run(...args, true), permit)
})
