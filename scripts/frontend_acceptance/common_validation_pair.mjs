// Inspect all seven genuine H060 replies. Only the current browser's copies
// of one continuation and two initial pages are altered. No directory writes.
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'

async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const root = api + 'targets/' + encodeURIComponent(target.id)
  const url = root + '/directories'
  await page.getByText('alpha current', { exact: true }).waitFor()
  const ready = page.waitForResponse((r) => r.url().startsWith(root + '/models?'))
  await activate(button(page, '新建会话'))
  const epoch = new URL((await ready).url()).searchParams.get('epoch')
  const panel = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const control = (name) => button(panel, name)
  const refresh = control('刷新目录')
  const more = control('加载更多目录')
  const choose = control('选择此目录')
  const radio = (v) => panel.locator('input[type=radio][value="' + v + '"]')
  const common = radio('/workspace')
  const extra = radio('/workspace/next')
  const rows = () => panel.locator('.workspace-choice small').allTextContents()
  const repeat = panel.getByText('目录分页未推进。', { exact: true })
  const rejected = panel.getByText('连接已变化。', { exact: true })
  const requests = []
  page.on('request', (q) => {
    if (q.url().startsWith(url)) requests.push(q)
  })
  await page.evaluate((url) => {
    const transport = window.fetch.bind(window)
    let count = 0
    window.fetch = async (path, opts) => {
      const request = new URL(path, location.href)
      const response = await transport(path, opts)
      if (!request.href.startsWith(url)) return response
      count++
      if (![2, 4, 6].includes(count)) return response
      const value = await response.clone().json()
      if (count === 2) value.nextCursor = request.searchParams.get('cursor')
      if (count === 4) value.targetId = 'other-fixture'
      if (count === 6) value.epoch = 'previous-fixture'
      return new Response(JSON.stringify(value), {
        status: response.status,
        headers: { 'Content-Type': 'application/json' },
      })
    }
  }, url)
  async function read(action, cursor = null) {
    const [r] = await Promise.all([page.waitForResponse((r) => r.url().startsWith(url)), activate(action)])
    const v = await r.json()
    const q = r.request()
    if (
      !r.ok() ||
      q.method() !== 'GET' ||
      q.headers()['x-rc-device'] !== deviceId ||
      new URL(r.url()).searchParams.get('cursor') !== cursor ||
      !epoch ||
      v.epoch !== epoch ||
      v.targetId !== target.id ||
      !v.nextCursor ||
      v.nextCursor === cursor
    )
      throw Error()
    await panel.locator('button:not([disabled])').filter({ hasText: '刷新目录' }).waitFor()
    return v
  }
  const first = await read(control('工作目录'))
  await activate(common)
  const selection = async () => (await common.isChecked()) && (await choose.isEnabled())
  check(
    'FE4.common.current',
    (await selection()) && (await rows()).join() === first.paths.join() && !(await extra.count()),
    '当前目标和代次收到合法常用目录首页，已选前页目录且能确认',
  )
  const later = await read(more, first.nextCursor)
  await repeat.waitFor()
  check(
    'W11-043',
    later.paths.includes('/workspace/next') &&
      (await selection()) &&
      (await more.isEnabled()) &&
      !(await extra.count()) &&
      (await rows()).join() === first.paths.join() &&
      requests.length === 2,
    'H060 续页真实推进，仅交付副本重复原游标。提示分页未推进，保留前页和已验证选择，未合并异常页',
  )
  const retry = await read(more, first.nextCursor)
  await extra.waitFor()
  check(
    'FE4.common.retry',
    retry.paths.join() === later.paths.join() &&
      (await selection()) &&
      !(await repeat.count()) &&
      requests.length === 3,
    '明确点击使用同一服务游标，重读成功后追加新路径且只保留一次',
  )
  for (const [n, id] of [
    [4, 'W11-045'],
    [6, 'W11-046'],
  ]) {
    const old = await rows()
    const original = await read(refresh)
    await rejected.waitFor()
    check(
      id,
      original.paths.join() === first.paths.join() &&
        (await rows()).join() === old.join() &&
        (await choose.isDisabled()) &&
        (await refresh.isEnabled()) &&
        requests.length === n,
      '刷新 H060 首页实收合法，只将本页交付副本的' +
        (n === 4 ? '设备编号' : '代次') +
        '改为无效值。页面提示连接变化，旧列表留作参考，旧选择不可提交',
    )
    const verified = await read(refresh)
    await rejected.waitFor({ state: 'detached' })
    check(
      'FE4.common.refresh.' + n,
      (await rows()).join() === verified.paths.join() &&
        (await selection()) &&
        requests.length === n + 1 &&
        writes.length === 1,
      '显式刷新获得原设备当前代次的合法首页，可重新确认同一选择，未创建目录或会话',
    )
  }
}
await pair(() => fixture(narrow, run))
