// No service response is fabricated. The synthetic SFTP peer moves one empty
// fixture folder aside, puts a file at its old path, and restores the
// original folder before each retry.
import { appendFileSync, statSync } from 'node:fs'
import { setTimeout as wait } from 'node:timers/promises'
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
let tree
const permit = (req) => req.method() === 'POST' && req.url() === tree
async function run(page, writes, activate) {
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const recent = base + '/directories'
  tree = base + '/directory-tree'
  await page.getByText('alpha current', { exact: true }).first().waitFor()
  await activate(button(page, '新建会话'))
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  await dialog.getByLabel('新建会话连接').selectOption(target.id)
  const control = (name) => button(dialog, name)
  const list = dialog.locator('.directory-list'),
    path = dialog.getByLabel('当前目录'),
    trail = dialog.getByRole('navigation', { name: '目录路径' })
  const child = (name) => button(list, name),
    crumb = (name) => button(trail, name)
  const entries = () => list.locator('button.directory-entry bdi').allTextContents()
  const selected = dialog.getByLabel('已选工作目录')
  const choose = control('选择此目录'),
    mkdir = control('新建目录'),
    more = control('加载更多目录')
  const alert = dialog.locator('.directory-error'),
    retry = button(alert, '重试')
  const hide = dialog.getByRole('checkbox', { name: '显示隐藏目录' })
  const filter = dialog.getByLabel('查找授权工作目录')
  const home = control('主目录'),
    parent = control('返回上级目录')
  const chooseRecent = async (control) => {
    const response = page.waitForResponse(recent)
    response.catch(() => undefined)
    await activate(control)
    const r = await response
    await filter.waitFor()
    return { r, data: await r.json() }
  }
  const { data: dirs } = await chooseRecent(control('工作目录'))
  await filter.fill('workspace')
  let tick = 0
  async function move() {
    const flag = process.env.FE4_PATH_STAGE
    appendFileSync(flag, Buffer.of(++tick))
    const start = performance.now()
    while (statSync(flag).size !== tick * 2) {
      if (performance.now() - start > 3000) throw Error('SFTP fixture did not advance')
      await wait(10)
    }
  }
  async function navigate(control, token = null, cursor = null) {
    const before = writes.filter((url) => url === tree).length
    const pending = page.waitForResponse(tree)
    pending.catch(() => undefined)
    await activate(control)
    const r = await pending,
      q = r.request(),
      data = await r.json(),
      body = q.postDataJSON()
    const valid =
      q.method() === 'POST' &&
      q.headers()['x-rc-device'] === deviceId &&
      body.connectionEpoch === dirs.epoch &&
      (body.directory ?? null) === token &&
      (body.cursor ?? null) === cursor &&
      writes.filter((url) => url === tree).length === before + 1
    await dialog.locator('.directory-list[aria-busy=false]').waitFor()
    return { valid, body, r, data }
  }
  const expect = async (read, cwd) => {
    const { r, data, valid } = read
    const fit =
      cwd === '/'
        ? !data.selectionToken && !(await selected.count()) && (await choose.isDisabled())
        : !!data.selectionToken && (await selected.innerText()) === cwd && (await choose.isEnabled())
    return (
      valid &&
      r.ok() &&
      data.cwd === cwd &&
      data.targetId === target.id &&
      data.epoch === dirs.epoch &&
      (await path.innerText()) === cwd &&
      !(await alert.count()) &&
      fit &&
      (await trail.locator('[aria-current=page]').innerText()) === data.breadcrumbs.at(-1).name
    )
  }
  const parentPath = '/workspace/example',
    folder = parentPath + '/paged'
  const key = (entry, name) => entry.data.items.find((i) => i.name === name).token
  const openChild = (entry, name) => navigate(child(name), key(entry, name))
  const descend = async (entry) => {
    if (entry.data.cwd === '/') entry = await openChild(entry, 'workspace')
    if (entry.data.cwd === '/workspace') entry = await openChild(entry, 'example')
    return openChild(entry, 'paged')
  }
  const begin = await navigate(control('浏览目录'))
  let current = await descend(begin)
  const visible = current.data.items.filter((i) => !i.name.startsWith('.')).map((i) => i.name)
  const fresh = async (read) =>
    (await expect(read, folder)) &&
    read.data.items.length === 80 &&
    !!read.data.nextCursor &&
    (await more.isEnabled()) &&
    (await entries()).join() === visible.join()
  check(
    'FE4.paths.first',
    (await fresh(current)) &&
      visible.includes('a-unavailable') &&
      visible.includes('b-other') &&
      (await entries()).length === 79,
    '签名目录页含 80 子项，默认隐藏一个点目录，保留导航和选择签名',
  )
  const token = current.body.directory,
    cursor = current.data.nextCursor
  await move()
  const stale = await navigate(more, token, cursor)
  await alert.waitFor()
  const preserved = async () =>
    (await retry.isEnabled()) &&
    (await choose.isDisabled()) &&
    (await mkdir.isDisabled()) &&
    !(await more.count()) &&
    !(await selected.count()) &&
    (await path.innerText()) === folder &&
    (await entries()).join() === visible.join() &&
    (await crumb('paged').getAttribute('aria-current')) === 'page'
  check(
    'W11-075',
    stale.valid &&
      stale.r.status() === 409 &&
      stale.data.code === (mode === 'rust' ? 'STALE_SCOPE' : 'HTTP_409') &&
      !!(await alert.locator('.error').innerText()).trim() &&
      (await preserved()),
    '真实子目录清单改变，服务拒绝原游标，显示读取错误和重试，旧列表只供导航',
  )
  await move()
  const final = await navigate(retry, token, cursor)
  const appended = final.data.items.map((i) => i.name)
  check(
    'W11-077',
    (await expect(final, folder)) &&
      final.body.directory === stale.body.directory &&
      final.body.cursor === stale.body.cursor &&
      !(await more.count()) &&
      !(await alert.count()),
    '恢复原 SFTP 目录后，重试沿用失败页的原目录和游标，成功后清除错误',
  )
  check(
    'W11-070',
    final.valid &&
      current.data.items.length === 80 &&
      appended.length === 4 &&
      !final.data.nextCursor &&
      final.data.cwd === folder &&
      appended.at(-1) === 'z080',
    '首批 80 个合格子目录，续页按原签名取余下 4 个，隐藏终页按钮',
  )
  check(
    'W11-071',
    (await entries()).join() === [...visible, ...appended].join() &&
      !!final.data.selectionToken &&
      (await selected.innerText()) === final.data.cwd &&
      (await choose.isEnabled()),
    '同目录续页保留首批原顺序，追加其余可见项，重新允许确认',
  )
  const last = await openChild(final, 'z080')
  const up = await navigate(parent, last.data.breadcrumbs.at(-2).token)
  check(
    'W11-053',
    (await expect(up, folder)) && up.body.directory === last.data.breadcrumbs.at(-2).token && !up.body.cursor,
    '点击上级按倒数第二个导航标识，重新选择正确的父级目录',
  )
  const top = await navigate(crumb('workspace'), up.data.breadcrumbs[1].token)
  check(
    'W11-054',
    (await expect(top, '/workspace')) &&
      !top.body.cursor &&
      top.data.breadcrumbs.length === 2 &&
      (await crumb('workspace').getAttribute('aria-current')) === 'page',
    '从深层目录直达非上一级祖先，按层级签名导航且祖先变为当前页',
  )
  const root = await navigate(home)
  check(
    'W11-052',
    (await expect(root, '/')) && !root.body.directory && !root.body.cursor && (await mkdir.isDisabled()),
    '主目录清空临时选择和路径标识，回到不可选的合成根目录',
  )
  current = await descend(root)
  const refreshed = await navigate(crumb('paged'), current.data.breadcrumbs.at(-1).token)
  check(
    'W11-055',
    (await fresh(refreshed)) && !refreshed.body.cursor,
    '点击末级面包屑按新签名从首页刷新，重新取得可用游标',
  )
  current = refreshed
  const name = dialog.getByLabel('目录名称')
  await activate(mkdir)
  await name.fill('not-created')
  const viewed = await openChild(current, 'b-other')
  await activate(mkdir)
  await name.waitFor()
  check(
    'W11-088',
    viewed.valid &&
      viewed.data.cwd === folder + '/b-other' &&
      (await name.inputValue()) === '' &&
      !writes.includes(recent),
    '编辑时进入另一目录，原名称未提交，再次打开表单为空',
  )
  await activate(control('取消'))
  current = await navigate(parent, viewed.data.breadcrumbs.at(-2).token)
  const actions = [
    ['W11-076', retry, 'child', folder + '/a-unavailable'],
    ['W11-098', child('b-other'), 'sibling', folder + '/b-other'],
    ['W11-099', crumb('workspace'), 'ancestor', '/workspace'],
    ['W11-100', parent, 'parent', parentPath],
    ['W11-101', home, 'home', '/'],
    ['W11-102', crumb('paged'), 'current', folder],
  ]
  for (const [id, control, which, expected] of actions) {
    const old = key(current, 'a-unavailable')
    await move()
    const lost = await navigate(child('a-unavailable'), old)
    await alert.waitFor()
    const retained =
      lost.valid &&
      (mode === 'rust'
        ? lost.r.status() === 403 && lost.data.code === 'FORBIDDEN'
        : lost.r.status() === 409 && lost.data.code === 'HTTP_409') &&
      (await preserved())
    check(
      'W11-097.' + which,
      retained,
      '原路径不再是目录时，保留原列表与面包屑，禁用选择、新建并隐藏续页，显示重试',
    )
    await move()
    const crumbs = current.data.breadcrumbs
    const expectedKey = {
      child: old,
      sibling: key(current, 'b-other'),
      ancestor: crumbs[1].token,
      parent: crumbs.at(-2).token,
      home: null,
      current: crumbs.at(-1).token,
    }[which]
    const recovered = await navigate(control, expectedKey)
    check(
      id,
      retained &&
        (await expect(recovered, expected)) &&
        !recovered.body.cursor &&
        (which === 'child' || recovered.body.directory !== old),
      '子项读取失败后使用' +
        {
          child: '重试',
          sibling: '原列表另一项',
          ancestor: '原祖先',
          parent: '上级',
          home: '主目录',
          current: '原末级',
        }[which] +
        '独立重读首页，错误清除，选择只来自新返回的路径',
    )
    if (which === 'child' || which === 'sibling')
      current = await navigate(parent, recovered.data.breadcrumbs.at(-2).token)
    else current = which === 'current' ? recovered : await descend(recovered)
  }
  await activate(hide)
  await child('.hidden').waitFor()
  const back = await chooseRecent(control('返回常用目录'))
  const reset =
    !(await filter.inputValue()) &&
    !(await selected.count()) &&
    !(await hide.count()) &&
    (await choose.isDisabled())
  const again = await navigate(control('浏览目录'))
  check(
    'W11-016',
    reset &&
      back.r.ok() &&
      back.data.epoch === dirs.epoch &&
      back.data.targetId === target.id &&
      (await expect(again, '/')) &&
      !(await hide.isChecked()),
    '返回常用目录时重取首页，清空筛选和浏览临时路径，再进浏览器回到默认起点和隐藏状态',
  )
  // Lose a single real read response on the browser side. Keep the first
  // request scoped to this already selected target, and observe the retry.
  const attempts = []
  page.on('request', (q) => {
    if (q.url() === tree) attempts.push({ q, time: performance.now() })
  })
  let initial, at
  await page.route(
    tree,
    async (route) => {
      if (!permit(route.request())) return route.fallback()
      initial = await route.fetch({ maxRedirects: 0 })
      at = performance.now()
      await route.abort('failed')
    },
    { times: 1 },
  )
  const retried = await openChild(again, 'workspace')
  check(
    'W11-079',
    attempts.length === 2 &&
      initial.ok() &&
      (await initial.json()).cwd === '/workspace' &&
      attempts[0].q.failure() &&
      attempts[1].time - at >= 300 &&
      attempts.every(
        ({ q }) =>
          q.method() === 'POST' &&
          q.headers()['x-rc-device'] === deviceId &&
          q.postData() === retried.r.request().postData(),
      ) &&
      (await expect(retried, '/workspace')) &&
      !writes.includes(recent),
    '首次目录树只读 POST 回包在浏览器处丢失，退避后按原代次和签名自动重发一次并显示新目录，没有创建',
  )
}
await pair(() => fixture(narrow, run, permit))
