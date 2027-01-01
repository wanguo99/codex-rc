// Exercise the same browser and SFTP flow against each isolated backend.
import { api, narrow, password, origin, button, login, fixture, pair, check } from './registry_fixture.mjs'

const allowed = /\/api\/v2\/targets\/[^/]+\/(directory-tree|directories|threads)$/
const permit = (req) => req.method() === 'POST' && allowed.test(req.url())
async function run(page, writes, activate) {
  await page.goto(origin)
  const list = page.waitForResponse(api + 'targets')
  await login(page, 'admin', password, activate)
  const targets = (await (await list).json()).items
  await page.getByText('alpha current', { exact: true }).first().waitFor()
  const target = targets[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const recent = base + '/directories',
    tree = base + '/directory-tree',
    create = base + '/threads'
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const control = (name) => button(dialog, name)
  const read = async (url, action, method = 'POST') => {
    const response = page.waitForResponse((r) => r.url() === url && r.request().method() === method)
    await activate(action)
    const res = await response
    return {
      status: res.status(),
      request: method === 'POST' ? res.request().postDataJSON() : null,
      data: await res.json(),
    }
  }
  const mkdir = control('新建目录'),
    choose = control('选择此目录')
  const selected = dialog.getByLabel('已选工作目录')
  const name = dialog.getByLabel('目录名称')
  const path = dialog.getByLabel('当前目录')
  const calls = (url) => writes.filter((q) => q === url).length
  await activate(button(page, '新建会话'))
  const picker = dialog.getByLabel('新建会话连接')
  await picker.selectOption(target.id)
  check(
    narrow ? 'W10-002' : 'W10-001',
    targets.length === 1 &&
      target.manageable &&
      target.connectionState === 'online' &&
      (await picker.inputValue()) === target.id &&
      !calls(create),
    '目录就绪后打开新建表单，目标可管理且在线，未创建会话',
  )
  const dirs = await read(recent, control('工作目录'), 'GET')
  await dialog.getByRole('radio', { name: /workspace/ }).waitFor()
  check(
    narrow ? 'W11-003' : 'W11-002',
    dirs.status === 200 &&
      dirs.data.targetId === target.id &&
      dirs.data.paths.includes('/workspace') &&
      !calls(tree) &&
      !calls(create),
    '打开选择器只读当前目标的常用目录',
  )
  const epoch = dirs.data.epoch
  const home = await read(tree, control('浏览目录'))
  await control('workspace').waitFor()
  check(
    'W11-017',
    home.status === 200 && calls(tree) === 1 && !calls(create),
    '从常用目录切到浏览后首次请求目录树',
  )
  check(
    'W11-051',
    home.request.connectionEpoch === epoch &&
      !home.request.directory &&
      !home.request.cursor &&
      home.data.cwd === '/' &&
      (await path.innerText()) === '/',
    '从隔离 SSH 账号的 SFTP 起点打开，初次没有路径或游标',
  )
  check(
    'W11-069',
    !home.data.selectionToken && (await mkdir.isDisabled()) && (await choose.isDisabled()),
    '根目录没有选择签名，不能确认或新建',
  )
  const parent = await read(tree, control('workspace'))
  await selected.filter({ hasText: '/workspace' }).waitFor()
  check(
    narrow ? 'W11-059' : 'W11-058',
    parent.status === 200 &&
      parent.request.directory === home.data.items.find((x) => x.name === 'workspace')?.token &&
      parent.data.cwd === '/workspace' &&
      (await path.innerText()) === '/workspace',
    '进入一级目录，仅发送上页返回的目录标识',
  )
  check(
    'W11-022',
    parent.request.connectionEpoch === epoch &&
      parent.data.targetId === target.id &&
      parent.data.epoch === epoch &&
      !parent.request.cursor,
    '浏览响应属于当前目标和同一代次',
  )
  check(
    'W11-068',
    !!parent.data.selectionToken &&
      (await selected.innerText()) === '/workspace' &&
      (await choose.isEnabled()) &&
      !calls(create),
    '进入即选中，尚未提交',
  )
  await activate(mkdir)
  await name.waitFor()
  check(
    'W11-083',
    (await name.inputValue()) === '' &&
      !(await selected.count()) &&
      (await choose.isDisabled()) &&
      calls(recent) === 0,
    '打开新建目录表单时没有写请求',
  )
  await name.fill('  ')
  check('W11-085', (await control('创建').isDisabled()) && calls(recent) === 0, '空白目录名禁止创建')
  await name.fill('session-dir')
  const gate = Promise.withResolvers()
  let submitted = 0
  await page.route(recent, async (route) => {
    if (route.request().method() === 'POST') {
      submitted++
      await gate.promise
    }
    await route.fallback()
  })
  const response = page.waitForResponse((r) => r.url() === recent && r.request().method() === 'POST')
  const sending = page.waitForRequest((r) => r.url() === recent && r.method() === 'POST')
  try {
    await activate(control('创建'))
    await sending
    const waiting = dialog.getByText('正在创建目录…', { exact: true })
    await waiting.waitFor()
    await name.evaluate((el) => el.form.requestSubmit())
    check(
      'W11-091',
      (await name.isDisabled()) &&
        (await control('创建').isDisabled()) &&
        (await control('取消选择目录').isDisabled()) &&
        (await control('返回常用目录').isDisabled()) &&
        (await choose.isDisabled()) &&
        !calls(create),
      '创建期间禁止切换、关闭、编辑及确认，重复提交不派发第二次请求',
    )
  } finally {
    gate.resolve()
  }
  const res = await response
  const child = { status: res.status(), request: res.request().postDataJSON(), data: await res.json() }
  const cwd = '/workspace/session-dir'
  await selected.filter({ hasText: cwd }).waitFor()
  check(
    'W11-023',
    child.status === 201 &&
      child.request.connectionEpoch === epoch &&
      child.request.parent === parent.data.breadcrumbs.at(-1)?.token &&
      child.request.name === 'session-dir' &&
      child.data.epoch === epoch &&
      child.data.targetId === target.id,
    '只在当前非根父目录提交单级目录名，同一目标和代次',
  )
  check(
    'W11-092',
    child.data.cwd === cwd &&
      child.data.selectionToken &&
      (await path.innerText()) === cwd &&
      (await selected.innerText()) === cwd &&
      calls(recent) === 1 &&
      !calls(create),
    '新目录已进入并选中，尚未新建会话',
  )
  await activate(choose)
  await control('创建会话').waitFor()
  check(
    'W11-081',
    (await control('工作目录').innerText()).includes(cwd) && !calls(create),
    '确认路径返回新建表单，只填入目录',
  )
  const started = await read(create, control('创建会话'))
  check(
    narrow ? 'W10-191' : 'W10-027',
    started.status === 200 &&
      started.request.cwd === cwd &&
      started.request.directoryToken === child.data.selectionToken &&
      started.request.connectionEpoch === epoch &&
      started.data.state === 'confirmed' &&
      !!started.data.threadId &&
      calls(create) === 1,
    '显式确认后发送当前目录的签名和代次，服务返回单个原生会话号',
  )
  await page.getByRole('heading', { name: 'Created in session-dir', exact: true }).waitFor()
  check(
    'FE4.directory',
    submitted === 1 && writes.length === 5 && calls(tree) === 2 && calls(recent) === 1 && calls(create) === 1,
    '登录、两次目录树读取、一次建目录和一次创建，无其他写入',
  )
}
await pair(() => fixture(narrow, run, permit))
