// Only the synthetic loopback fixture receives requests. Keep identifiers in memory.
import { api, narrow, password, origin, button, login, fixture, pair, check } from './registry_fixture.mjs'

const allowed = new Set()
const permit = (req) => req.method() === 'POST' && allowed.has(req.url())
async function run(page, writes, activate) {
  await page.goto(origin)
  const list = page.waitForResponse(api + 'targets')
  await login(page, 'admin', password, activate)
  const { items } = await (await list).json()
  await page.getByText('alpha current', { exact: true }).first().waitFor()
  if (items.length !== 1 || !items[0].manageable || items[0].connectionState !== 'online')
    throw new Error('scope')
  const target = items[0].id
  const base = api + 'targets/' + encodeURIComponent(target)
  const recent = base + '/directories',
    tree = base + '/directory-tree',
    create = base + '/threads',
    operations = base + '/operations/'
  allowed.add(tree)
  allowed.add(create)
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const control = (name) => button(dialog, name)
  const calls = (url) => writes.filter((q) => q === url).length
  const trees = []
  const lookup = []
  page.on('response', (r) => {
    if (r.url() === tree) trees.push(r)
    if (r.url().startsWith(operations)) lookup.push(r)
  })
  await page.evaluate(
    ({ tree, create, operations }) => {
      // A transient read error degrades identity until an authorized refresh.
      let degraded = false
      window.addEventListener('codex-rc:read-connection-lost', () => {
        degraded = true
      })
      window.addEventListener('codex-rc:read-connection-restored', () => {
        if (degraded) window.restored = true
      })
      const fetch = window.fetch
      let first = true,
        stale = true,
        hold = false
      const gate = new Promise((resolve) => {
        window.releaseReceipt = resolve
      })
      window.fetch = async (input, init) => {
        const path = new URL(input, location.href).href
        if (path === tree && init?.method === 'POST' && first) {
          first = false
          const answer = await fetch(input, init)
          if (answer.ok) {
            await answer.json()
            throw new TypeError('Synthetic read delivery loss')
          }
          return answer
        }
        if (path === create && init?.method === 'POST') {
          if (stale) {
            stale = false
            const body = JSON.parse(init.body)
            body.connectionEpoch = '00000000-0000-4000-8000-000000000000'
            return fetch(input, { ...init, body: JSON.stringify(body) })
          }
          const answer = await fetch(input, init)
          if (answer.ok) {
            await answer.json()
            hold = true
            throw new TypeError('Synthetic write delivery loss')
          }
          return answer
        }
        const answer = await fetch(input, init)
        if (hold && path.startsWith(operations.slice(0, -1))) await gate
        return answer
      }
    },
    { tree, create, operations },
  )
  await activate(button(page, '新建会话'))
  await dialog.getByLabel('新建会话连接').selectOption(target)
  const dirs = page.waitForResponse(recent)
  await activate(control('工作目录'))
  const { epoch } = await (await dirs).json()
  await activate(control('浏览目录'))
  await control('workspace').waitFor()
  const [first, second] = trees
  const home = await second.json()
  const read = first.request()
  const device = read.headers()['x-rc-device']
  check(
    'W22-143',
    trees.length === 2 &&
      calls(tree) === 2 &&
      !calls(create) &&
      device &&
      [first, second].every(
        (r) =>
          r.status() === 200 &&
          r.request().method() === 'POST' &&
          r.request().headers()['x-rc-device'] === device &&
          r.request().postData() === read.postData(),
      ) &&
      read.postDataJSON().connectionEpoch === epoch &&
      home.targetId === target &&
      home.epoch === epoch &&
      home.cwd === '/',
    '同一设备和代次读取根目录，首次真实成功仅浏览器遗失交付。相同只读 POST 再取一次并呈现目录，尚无创建',
  )
  const signed = page.waitForResponse(tree)
  await activate(control('workspace'))
  const child = await (await signed).json()
  await dialog.getByLabel('已选工作目录').filter({ hasText: '/workspace' }).waitFor()
  await activate(control('选择此目录'))
  const submit = control('创建会话')
  const send = async () => {
    const pending = page.waitForResponse((r) => r.url() === create && r.request().method() === 'POST')
    await activate(submit)
    const r = await pending
    return { status: r.status(), request: r.request().postDataJSON(), answer: await r.json() }
  }
  await page.waitForFunction(() => window.restored, null, { timeout: 18000 })
  const rejected = await send()
  const error = dialog.getByRole('alert')
  await error.waitFor()
  const visible = await error.innerText()
  const { phase, nextAction, code, requestId } = rejected.answer
  const id = rejected.request.operationId
  const inspect = control('核对新建操作')
  check(
    'W22-155',
    calls(create) === 1 &&
      rejected.status === 409 &&
      rejected.request.connectionEpoch === '00000000-0000-4000-8000-000000000000' &&
      rejected.request.connectionEpoch !== epoch &&
      phase === 'before_dispatch' &&
      nextAction === 'correct' &&
      !!code &&
      code !== 'OPERATION_ID_CONFLICT' &&
      (await submit.isEnabled()) &&
      !(await inspect.isVisible()) &&
      !lookup.length,
    '只将首次创建请求中的合成代次置旧。真实拒绝同时带明确未派发、可纠正和非冲突代码，未进入待核对，仍能主动提交',
  )
  check(
    'W22-156',
    !!id &&
      id !== requestId &&
      /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(requestId) &&
      visible.includes('（操作 ID：' + id + '）') &&
      visible.includes('（请求 ID：' + requestId + '）'),
    '以真实 409 逐字对照当前表单的操作号及服务端请求号，不写入测试回执',
  )
  const accepted = await send()
  const operation = accepted.request.operationId
  const url = operations + encodeURIComponent(operation)
  await inspect.waitFor()
  await dialog.getByText('操作结果待核对，请勿重复提交。', { exact: true }).waitFor()
  const pending =
    (await submit.isDisabled()) && (await dialog.getByText(operation, { exact: true }).isVisible())
  const confirmed = lookup.find((r) => r.url() === url) ?? (await page.waitForResponse(url))
  await page.evaluate(() => window.releaseReceipt())
  const record = await confirmed.json()
  await page.getByRole('heading', { name: 'Fixture receipt', exact: true }).waitFor()
  check(
    'W22-154',
    accepted.status === 200 &&
      accepted.request.connectionEpoch === epoch &&
      child.targetId === target &&
      child.epoch === epoch &&
      child.selectionToken &&
      accepted.request.directoryToken === child.selectionToken &&
      accepted.request.cwd === '/workspace' &&
      operation &&
      operation !== id &&
      accepted.answer.operationId === operation &&
      accepted.answer.state === 'confirmed' &&
      pending &&
      confirmed.status() === 200 &&
      confirmed.request().method() === 'GET' &&
      record.operationId === operation &&
      !!record.threadId &&
      record.threadId === accepted.answer.threadId &&
      record.state === 'confirmed' &&
      lookup.every((r) => r.url() === url) &&
      calls(create) === 2 &&
      calls(tree) === 3 &&
      writes.length === 6,
    '再次点击创建，真实成功后仅浏览器丢失回包。界面阻止重发并显示原号，按原号读取确认后打开会话。合成端仅启动一次，无任务',
  )
}
await pair(() => fixture(narrow, run, permit))
