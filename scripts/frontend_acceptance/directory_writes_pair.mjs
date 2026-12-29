// The only create calls target an empty directory and a blank thread in a
// private synthetic SSH account. A dropped 201 must never replay mkdir.
import {
  api,
  mode,
  narrow,
  origin,
  password,
  button,
  login,
  check,
  fixture,
  pair,
} from './registry_fixture.mjs'
let tree, recent, create
const permit = (req) => req.method() === 'POST' && [tree, recent, create].includes(req.url())
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  tree = base + '/directory-tree'
  recent = base + '/directories'
  create = base + '/threads'
  const row = page.getByText('alpha current', { exact: true }).first()
  await row.waitFor()
  const calls = [],
    responses = []
  page.on('request', (q) => {
    if (q.url() === api + 'targets' || q.url().startsWith(base)) calls.push(q)
  })
  page.on('response', (r) => {
    if (r.url() === api + 'targets' || r.url().startsWith(base)) responses.push(r)
  })
  const count = (url) => calls.filter((q) => q.method() === 'POST' && q.url() === url).length
  await activate(button(page, '新建会话'))
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const control = (name) => button(dialog, name)
  const picker = dialog.getByLabel('新建会话连接')
  await picker.selectOption(target.id)
  const name = dialog.getByLabel('目录名称')
  const path = dialog.getByLabel('当前目录'),
    selected = dialog.getByLabel('已选工作目录')
  const mkdir = control('新建目录'),
    enter = control('创建'),
    choose = control('选择此目录')
  const warning = dialog.getByText('创建结果未确认，请核对父目录，勿重复创建。', { exact: true })
  const req = (url, method = 'POST') => {
    const response = page.waitForResponse((r) => r.url() === url && r.request().method() === method)
    response.catch(() => undefined)
    return response
  }
  const read = async (url, action, method = 'POST') => {
    const result = req(url, method)
    await action()
    const r = await result
    return { r, data: await r.json(), body: method === 'POST' ? r.request().postDataJSON() : null }
  }
  const dirs = await read(recent, () => activate(control('工作目录')), 'GET')
  const epoch = dirs.data.epoch
  const home = await read(tree, () => activate(control('浏览目录')))
  let parent = await read(tree, () => activate(control('workspace')))
  const here = (data) => data.breadcrumbs.at(-1).token
  const matches = (request, from, folder) =>
    request.parent === here(from) &&
    request.connectionEpoch === epoch &&
    request.name === folder &&
    Object.keys(request).sort().join() === 'connectionEpoch,name,parent'
  const valid = async (result, from, folder) => {
    const expected = from.cwd + '/' + folder
    await selected.filter({ hasText: expected }).waitFor()
    return (
      result.r.status() === 201 &&
      result.r.request().headers()['x-rc-device'] === deviceId &&
      matches(result.body, from, folder) &&
      result.data.cwd === expected &&
      result.data.targetId === target.id &&
      result.data.epoch === epoch &&
      !!result.data.selectionToken &&
      (await path.innerText()) === expected &&
      (await selected.innerText()) === expected &&
      (await choose.isEnabled()) &&
      !(await name.count())
    )
  }
  check(
    'FE4.mkdir.parent',
    home.r.ok() &&
      parent.r.ok() &&
      parent.data.cwd === '/workspace' &&
      !!parent.data.selectionToken &&
      parent.body.directory === home.data.items.find((i) => i.name === 'workspace').token,
    '仅从合成账号的真实 SFTP 目录树取已签名非根父目录',
  )
  await activate(mkdir)
  await name.fill('.')
  const review = rust ? null : req(tree)
  const invalid = await read(recent, () => activate(enter))
  if (rust) {
    await dialog.getByRole('alert').waitFor()
    check(
      'W11-093',
      invalid.r.status() === 422 &&
        invalid.data.phase === 'before_dispatch' &&
        invalid.data.nextAction === 'correct' &&
        (await name.inputValue()) === '.' &&
        (await enter.isEnabled()) &&
        count(recent) === 1 &&
        count(tree) === 2,
      'Rust 明确声明未派发的目录名称拒绝，显示错误、保留输入和可重提表单，未自动写入',
    )
  } else {
    const verified = await review
    await warning.waitFor()
    await mkdir.waitFor()
    check(
      'W11-093.unavailable',
      (mode === 'rust'
        ? invalid.r.status() === 422 &&
          invalid.data.code === 'INVALID_REQUEST' &&
          invalid.data.detail === '请求参数无效。' &&
          invalid.r.headers()['x-rc-stub'] !== 'true'
        : invalid.r.status() === 409) &&
        !invalid.data.phase &&
        !invalid.data.nextAction &&
        verified.ok() &&
        verified.request().postDataJSON().directory === here(parent.data) &&
        !(await name.count()) &&
        count(recent) === 1,
      (mode === 'rust' ? 'Rust' : 'Python') +
        ' 对名称错误未声明可纠正阶段，保守退出编辑并只读核查父目录，没有重放创建',
    )
    parent = { data: await verified.json() }
    await activate(mkdir)
  }
  await name.fill('  selected  ')
  const first = await read(recent, () => activate(enter))
  check(
    'W11-089',
    (await valid(first, parent.data, 'selected')) &&
      count(recent) === 2 &&
      count(create) === 0 &&
      !(await warning.count()),
    '用户修正后点击创建，仅发送当前代次、末级父标识和去空白后的单级名，201 后进入并选中新目录',
  )
  await activate(mkdir)
  await name.fill('  key-entry  ')
  const pageUrl = page.url()
  const second = await read(recent, () => name.press('Enter'))
  check(
    'W11-090',
    (await valid(second, first.data, 'key-entry')) &&
      count(recent) === 3 &&
      page.url() === pageUrl &&
      count(create) === 0,
    'Enter 提交时不离开页面，按新父目录签名只创建一级目录并选中',
  )
  await activate(mkdir)
  await name.fill('unconfirmed')
  let lost
  await page.route(
    recent,
    async (route) => {
      if (!permit(route.request())) return route.fallback()
      lost = await route.fetch({ maxRedirects: 0 })
      await route.abort('failed')
    },
    { times: 1 },
  )
  const before = count(tree)
  const again = await read(tree, () => activate(enter))
  const value = await lost.json()
  await warning.waitFor()
  await control('unconfirmed').waitFor()
  check(
    'W11-094',
    lost.status() === 201 &&
      matches(
        calls
          .filter((q) => q.url() === recent && q.method() === 'POST')
          .at(-1)
          .postDataJSON(),
        second.data,
        'unconfirmed',
      ) &&
      value.cwd === second.data.cwd + '/unconfirmed' &&
      again.r.ok() &&
      again.body.directory === here(second.data) &&
      !again.body.cursor &&
      again.data.cwd === second.data.cwd &&
      count(tree) === before + 1 &&
      !(await name.count()) &&
      (await selected.innerText()) === second.data.cwd &&
      count(recent) === 4,
    '第三次实际新建的 201 仅在浏览器侧丢失，提示勿重建，只读核查原父目录后列出已创建子项',
  )
  const chosen = await read(tree, () => activate(control('unconfirmed')))
  await selected.filter({ hasText: chosen.data.cwd }).waitFor()
  const kept =
    (await warning.isVisible()) &&
    count(recent) === 4 &&
    chosen.data.cwd === value.cwd &&
    chosen.body.directory === again.data.items.find((i) => i.name === 'unconfirmed').token
  await activate(mkdir)
  await name.waitFor()
  check(
    'W11-104',
    kept && !(await warning.count()) && (await name.inputValue()) === '' && count(recent) === 4,
    '另选新建子项时保留核查提示，再次打开命名表单后才清除，未重新写入',
  )
  await activate(control('取消'))
  await activate(choose)
  const submit = control('创建会话')
  await submit.waitFor()
  const marker = calls.length
  const result = await read(create, () => activate(submit))
  await page.getByRole('heading', { name: 'Verified empty thread', exact: true }).waitFor()
  const requests = calls.slice(marker, calls.indexOf(result.r.request()))
  const reads = [api + 'targets', base + '/pending', base + '/operations'].map((url) =>
    requests.find((q) => q.url() === url),
  )
  const verified = reads.map((q) => responses.find((r) => r.request() === q))
  const strict = reads.every(
    (q, i) =>
      q?.method() === 'GET' &&
      q.headers()['x-rc-device'] === deviceId &&
      verified[i]?.ok() &&
      (!i || requests.indexOf(q) > requests.indexOf(reads[i - 1])),
  )
  check(
    'W11-082',
    strict &&
      (await verified[0].json()).items.some((t) => t.id === target.id && t.manageable) &&
      (await verified[1].json()).epoch === epoch &&
      Array.isArray((await verified[2].json()).items) &&
      result.r.ok() &&
      result.body.cwd === chosen.data.cwd &&
      result.body.directoryToken === chosen.data.selectionToken &&
      result.body.connectionEpoch === epoch &&
      !!result.body.operationId &&
      result.data.state === 'confirmed' &&
      !!result.data.threadId &&
      count(create) === 1 &&
      count(recent) === 4,
    '手动确认后依次核对设备、待办、既有操作，以选择签名和本代次创建唯一空白会话，原生元数据验证先于 thread/start',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
