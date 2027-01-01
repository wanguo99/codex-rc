// Exercise real 15s model timeout and 60s directory refresh. Only reads and login.
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
const query = (r) => new URL(r.url()).searchParams
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const targetList = (await (await targets).json()).items,
    target = targetList[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const recent = base + '/directories',
    models = base + '/models?'
  const calls = []
  page.on('request', (req) => {
    if (req.url().startsWith(base)) calls.push({ req, time: performance.now() })
  })
  const hits = (url) => calls.filter((x) => x.req.url().startsWith(url))
  const row = page.getByText('alpha current', { exact: true }).first()
  await row.waitFor()
  function hold(filter) {
    const arrived = Promise.withResolvers(),
      release = Promise.withResolvers(),
      done = Promise.withResolvers()
    return page
      .route(
        filter,
        async (route) => {
          if (route.request().method() !== 'GET') return route.fallback()
          const response = await route.fetch({ maxRedirects: 0 })
          arrived.resolve({ response, req: route.request() })
          await release.promise
          try {
            await route.fulfill({ response })
          } finally {
            done.resolve()
          }
        },
        { times: 1 },
      )
      .then(() => ({
        arrived: arrived.promise,
        release: async () => {
          release.resolve()
          await done.promise
        },
      }))
  }
  const probing = await hold((url) => url.href.startsWith(models))
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const control = (name) => button(dialog, name)
  const started = performance.now()
  await activate(button(page, '新建会话'))
  const picker = dialog.getByLabel('新建会话连接')
  await picker.waitFor()
  const waiting = dialog.getByText('正在读取可用模型…', { exact: true })
  const fallback = dialog.getByText(/模型列表不可用，将沿用设备默认设置/)
  const creation = control('创建会话')
  const choice = control('工作目录')
  const { response: held, req: asked } = await probing.arrived
  const epoch = query(asked).get('epoch')
  const identified = (req) => req.method() === 'GET' && req.headers()['x-rc-device'] === deviceId
  check(
    'W10-011',
    targetList.length === 1 &&
      target.manageable &&
      target.connectionState === 'online' &&
      (await picker.inputValue()) === target.id &&
      !!epoch &&
      identified(asked) &&
      (await waiting.isVisible()) &&
      (await choice.isEnabled()) &&
      (await creation.isDisabled()),
    '无预设设备和已选会话，仅一台就绪设备，自动预选并只读当前代次模型，目录可用且未提交',
  )
  await fallback.waitFor({ timeout: 21000 })
  const elapsed = performance.now() - hits(models)[0].time
  await probing.release()
  await wait(100)
  const retry = control('重试')
  check(
    'W10-020',
    held.ok() &&
      elapsed >= 14500 &&
      elapsed < 20500 &&
      (await fallback.isVisible()) &&
      (await retry.isEnabled()) &&
      (await choice.isEnabled()) &&
      hits(models).length === 1 &&
      !(await waiting.count()),
    '首次真实模型回包延迟超过 15 秒，提示可沿用默认，保留手动重试且没有自动连发',
  )
  const retried = page.waitForResponse((r) => r.url() === asked.url())
  retried.catch(() => undefined)
  await activate(retry)
  const actual = await retried,
    catalog = await actual.json()
  const model = dialog.getByLabel('初始模型', { exact: true })
  const renewed =
    actual.ok() &&
    identified(actual.request()) &&
    hits(models).length === 2 &&
    query(actual).get('epoch') === epoch
  if (rust) {
    await fallback.waitFor()
    check(
      'W10-021',
      renewed &&
        actual.headers()['x-rc-stub'] === 'true' &&
        !catalog.available &&
        !catalog.items.length &&
        (await choice.isEnabled()) &&
        (await retry.isEnabled()) &&
        !(await model.count()),
      'Rust H065 返回不可用占位，显示设备默认提示和重试，仍可选择目录',
    )
    check(
      'W10-022.blocked',
      renewed &&
        actual.request().url() === asked.url() &&
        !(await model.count()) &&
        (await fallback.isVisible()),
      'Rust 用户明确重试同一设备和代次，仍无模型列表，不生成虚构选项',
    )
  } else {
    await model.waitFor()
    check(
      'W10-019',
      renewed &&
        catalog.available &&
        catalog.items.length === 1 &&
        catalog.items[0].model === 'valid-choice' &&
        catalog.items[0].displayName === 'Fixture choice' &&
        !actual.headers()['x-rc-stub'] &&
        (await model.locator('option').allTextContents()).join() === '沿用设备默认,Fixture choice' &&
        !(await waiting.count()),
      '同代次模型读取结束，跳过空标识，隐藏项未返回，界面仅保留设备默认和一个有效选项',
    )
    check(
      'W10-022',
      renewed &&
        (await model.inputValue()) === '' &&
        !(await fallback.count()) &&
        (await model.isEnabled()) &&
        !(await retry.count()),
      '点击重试后得到了当前设备的模型选择器，旧提示清除且选中设备默认',
    )
  }
  const selected = dialog.getByLabel('已选工作目录')
  const choose = control('选择此目录'),
    refresh = control('刷新目录'),
    more = control('加载更多目录')
  const radio = (value) => dialog.locator('input[type=radio][value="' + value + '"]')
  const paths = () => dialog.locator('.workspace-choice small').allTextContents()
  const common = '/workspace',
    extra = '/workspace/next'
  const onScope = async (r, cursor = null) => {
    const data = await r.json()
    return (
      r.ok() &&
      identified(r.request()) &&
      query(r).get('cursor') === cursor &&
      data.targetId === target.id &&
      data.epoch === epoch
    )
  }
  async function read(action, cursor = null) {
    const result = page.waitForResponse((r) => r.url().startsWith(recent))
    result.catch(() => undefined)
    await activate(action)
    const r = await result
    await dialog.locator('button:not([disabled])').filter({ hasText: '刷新目录' }).waitFor()
    return { r, valid: await onScope(r, cursor), data: await r.json() }
  }
  const first = await read(choice)
  const initial = first.data.paths
  const expected = rust ? ['/workspace/example', common] : [common, '/workspace/example']
  check(
    'W11-021',
    first.valid &&
      hits(recent).length === 1 &&
      !!first.data.nextCursor &&
      (await picker.count()) === 0 &&
      !(await selected.count()),
    '常用目录只读本次创建设备和代次，展示首页，未默认确认任何项目',
  )
  check(
    rust ? 'W11-024.different' : 'W11-024',
    initial.join() === expected.join() &&
      (await paths()).join() === expected.join() &&
      (await more.isEnabled()),
    rust
      ? 'Rust 当前账号非归档页内去重，仍按返回顺序，未达到按路径排序'
      : (mode === 'rust' ? 'Rust' : 'Python') + ' 当前账号非归档页内去重并按路径排序，真实原生请求限制 100',
  )
  await activate(radio(common))
  const picked = async (p) =>
    (await radio(p).isChecked()) && (await selected.innerText()) === p && (await choose.isEnabled())
  const second = await read(more, first.data.nextCursor)
  check(
    narrow ? 'W11-040' : 'W11-039',
    second.valid &&
      second.data.paths.includes(extra) &&
      (await radio(extra).isEnabled()) &&
      (await picked(common)) &&
      !!second.data.nextCursor,
    (narrow ? '手机点按' : '桌面点击') + '后以原作用域游标追加第二页，保留已验证选择',
  )
  check(
    'W11-042',
    second.data.paths.includes(common) &&
      (await radio(common).count()) === 1 &&
      (await paths()).join() === [...initial, extra].join(),
    '第二页同路径只保留一个原位置，新增路径追加到末尾',
  )
  const final = await read(more, second.data.nextCursor)
  const limit = dialog.getByText('目录超过读取预算，仅显示当前已获取的可用目录。', { exact: true })
  if (requireCurrent && final.data.nextCursor && final.data.nextCursor !== first.data.nextCursor)
    check(
      'FE11.creation.cursorMismatch',
      final.valid &&
        (await picked(common)) &&
        (await paths()).at(-1) === '/workspace/final' &&
        (await more.isEnabled()) &&
        !(await limit.count()),
      '合成原生第 3 页再次返回第 1 页后继。浏览器收到不同的公开游标，仍可续取，预算提示未出现。保留下方完整断言',
    )
  if (!rust) await limit.waitFor()
  check(
    rust ? 'W11-044.different' : 'W11-044',
    final.valid &&
      (await picked(common)) &&
      (await paths()).at(-1) === '/workspace/final' &&
      (rust
        ? !!final.data.nextCursor &&
          final.data.nextCursor !== first.data.nextCursor &&
          (await more.isEnabled()) &&
          !(await limit.count())
        : final.data.nextCursor === first.data.nextCursor &&
          !(await more.count()) &&
          (await limit.isVisible())),
    rust
      ? 'Rust 原生游标回环时公开游标不同，保留续取入口，没有检测到旧游标'
      : '原生回环对应同一公开游标，保留现有内容与选择，停用续取并显示读取预算提示',
  )
  const delayed = await hold(recent)
  const resumed = page.waitForResponse(recent)
  resumed.catch(() => undefined)
  await activate(refresh)
  const current = await delayed.arrived
  check(
    'W11-035',
    current.response.ok() &&
      identified(current.req) &&
      !query(current.req).has('cursor') &&
      (await radio(common).isDisabled()) &&
      (await choose.isDisabled()) &&
      !(await more.count()) &&
      !(await selected.count()),
    '刷新重新从首页读取，真实响应在途期间禁用旧选择和确认并清除续页入口',
  )
  await delayed.release()
  const updated = await resumed
  await more.waitFor()
  check(
    'W11-037',
    (await onScope(updated)) &&
      (await picked(common)) &&
      (await paths()).join() === initial.join() &&
      !(await limit.count()),
    '刷新后同一目录仍在首页且可见，恢复选择并清除旧的续页和提醒',
  )
  await read(more, (await updated.json()).nextCursor)
  await activate(radio(extra))
  const old = await picked(extra)
  const changed = await read(refresh)
  check(
    'W11-038',
    changed.valid &&
      old &&
      !(await radio(extra).count()) &&
      !(await selected.count()) &&
      (await choose.isDisabled()),
    '仅在续页的选择在刷新首页后失效，无法沿用旧选项',
  )
  const failed = []
  page.on('requestfailed', (q) => {
    if (q.url() === recent) failed.push(q)
  })
  let lost, loss
  await page.route(
    recent,
    async (route) => {
      if (route.request().method() !== 'GET') return route.fallback()
      lost = await route.fetch({ maxRedirects: 0 })
      loss = performance.now()
      await route.abort('failed')
    },
    { times: 1 },
  )
  const n = hits(recent).length
  const delivered = await read(refresh)
  const reads = hits(recent).slice(n)
  check(
    'W11-078',
    delivered.valid &&
      lost.ok() &&
      reads.length === 2 &&
      failed.includes(reads[0].req) &&
      reads[1].time - loss >= 300 &&
      reads[0].req.url() === reads[1].req.url() &&
      reads.every((x) => identified(x.req)) &&
      (await more.isEnabled()),
    '丢失一次真实 GET 回包后自动退避，同设备重读一次恢复目录',
  )
  const mark = hits(recent).length
  const periodic = await page.waitForResponse(recent, { timeout: 65000 })
  const clock = hits(recent)[mark].time - started
  await more.waitFor()
  check(
    'W11-036',
    (await onScope(periodic)) &&
      clock >= 59000 &&
      clock < 67000 &&
      hits(recent).length === mark + 1 &&
      hits(models).length === 2 &&
      !(await selected.count()),
    '工作目录选择器空闲，按真实挂载约一分钟的定时点复查首页，未额外刷新模型或确认选择',
  )
  const last = await hold(recent)
  await activate(refresh)
  const pending = await last.arrived
  await activate(control('取消选择目录'))
  await choice.waitFor()
  await last.release()
  await wait(140)
  check(
    'W11-047',
    pending.response.ok() &&
      failed.includes(pending.req) &&
      !(await refresh.count()) &&
      (await choice.innerText()) === '请选择目录' &&
      (await creation.isDisabled()) &&
      writes.length === 1,
    '取消选择时中止旧目录请求，释放迟到的真实成功响应后仍在创建表单，未选择路径或创建会话',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run))
export { run }
