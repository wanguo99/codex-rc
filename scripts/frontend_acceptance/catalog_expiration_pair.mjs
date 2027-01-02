// Remove the ephemeral cookie only on the specified read. The service must
// return its own 401, and the subsequent identity check must see no session.
import { expireSession } from './expired_session_fixture.mjs'
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'

const index = api + 'targets'
const term = 'quartz frost'
async function expire(id, stage) {
  let device, scan, query
  const permit = (q) =>
    q.method() === 'POST' &&
    q.headers()['x-rc-device'] === device &&
    q.url() === scan &&
    !Object.keys(q.postDataJSON()).length
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const replies = [],
        requests = []
      page.on('request', (q) => requests.push(q))
      page.on('response', (r) => replies.push(r))
      const initial = page.waitForResponse(index)
      const directory = page.waitForResponse(
        (r) => r.url().startsWith(index + '/') && r.url().includes('/threads?'),
      )
      await page.goto(origin)
      device = (await login(page, 'admin', password, activate)).deviceId
      const t = (await (await initial).json()).items[0]
      const base = index + '/' + encodeURIComponent(t.id)
      const rows = page.locator('.thread-entry')
      await rows.first().waitFor()
      const raw = await rows.first().getAttribute('data-thread-id')
      const first = await directory
      scan = base + '/scan'
      query = base + '/threads/' + encodeURIComponent(raw) + '/history-search'
      const endpoint = {
        targets: index,
        active: base + '/active-threads',
        history: base + '/threads?',
        search: query,
      }[stage]
      const match = (u) => (stage === 'history' ? u.startsWith(endpoint) : u === endpoint)
      check(
        'FE4.expiration.' + stage,
        raw &&
          t.manageable &&
          t.connectionState === 'online' &&
          first.ok() &&
          first.url().startsWith(base + '/threads?') &&
          (await rows.count()) === 1 &&
          writes.length === 1,
        '完成登录并确认当前设备已成功读取唯一目标和会话',
      )
      if (narrow) {
        const field = page.getByRole('textbox', { name: '搜索会话', exact: true })
        const search = page.waitForResponse(
          (r) => r.url().startsWith(base + '/threads?') && !!new URL(r.url()).searchParams.get('search'),
        )
        await field.fill(term)
        await field.press('Enter')
        if (!(await search).ok()) throw Error()
        await button(page, '搜索历史消息').waitFor()
      }
      await page.waitForLoadState('networkidle')
      const start = requests.length,
        before = replies.length
      const wire = await expireSession(page, match, (q) => {
        if (q.headers()['x-rc-device'] !== device) return false
        if (!narrow) return q.method() === 'GET'
        if (q.method() !== 'POST' || q.url() !== query) return false
        const body = q.postDataJSON()
        return (
          body.query === term && body.cursor === null && body.archived === false && body.keywords === true
        )
      })
      const [denied, identity] = await Promise.all([
        page.waitForResponse((r) => match(r.url())),
        page.waitForResponse(api + 'auth/session'),
        activate(button(page, narrow ? '搜索历史消息' : '扫描会话')),
      ])
      await page.locator('#login-name').waitFor()
      await page.locator('.workspace').waitFor({ state: 'detached' })
      const auth = await identity.json()
      const received = replies.slice(before)
      check(
        id,
        wire.denied === 401 &&
          wire.session === 200 &&
          denied.status() === 401 &&
          received.find((r) => r.status() === 401) === denied &&
          received.indexOf(identity) > received.indexOf(denied) &&
          identity.ok() &&
          !auth.authenticated &&
          wire.attempts === 1 &&
          requests.slice(start).filter((q) => match(q.url())).length === 1 &&
          !(await rows.count()) &&
          (narrow ? writes.length === 1 : writes.length === 2 && writes[1] === scan),
        (narrow
          ? '手机明确查找历史消息，首个会话查询'
          : '桌面明确刷新后' + { targets: '设备清单', active: '活跃目录', history: '历史目录' }[stage]) +
          '单独去掉临时登录，服务 401 后失效，身份复核未登录，退出工作台且不重发',
      )
    },
    permit,
  )
}
await pair(async () => {
  if (narrow) await expire('W09-039', 'search')
  else {
    await expire('W08-111', 'targets')
    await expire('W08-112', 'active')
    await expire('W08-113', 'history')
  }
})
