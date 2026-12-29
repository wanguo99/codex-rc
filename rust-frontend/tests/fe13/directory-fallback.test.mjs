// F11-008. Mock the directory endpoints, keeping the workspace and its creation flow intact.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const restricted = '当前环境仅允许访问指定会话。'
const unavailable = '此设备不支持 SFTP，请使用常用目录。'
const lost = '无法读取设备目录，请检查 SFTP 服务或使用常用目录。'
const original = '/fixture/west-project'
const recent = '/fixture/west-approved'
const home = '/fixture/work'
const button = (scope, name) => scope.getByRole('button', { name, exact: true })

async function exercise(t, ctx, touch, scenario) {
  const { page, origin, versions, lifecycleWrites, commandWrites, interactionWrites, settingsWrites } = ctx
  const limited = scenario === 'restricted'
  const mkdir = scenario === 'mkdir'
  const press = (locator) => (touch ? locator.tap() : locator.click())
  page.setDefaultTimeout(5000)
  const outside = []
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url())
    if (url.origin === origin) return route.fallback()
    outside.push(url.protocol)
    return route.abort()
  })
  await loginWorkspace(ctx)
  const targetId = 'west'
  const epoch = versions.west.epoch
  const targetPath = '/api/v2/targets/west/'
  const requests = []
  const starts = []
  let lists = 0
  const outcomes = []
  page.on('response', (response) => {
    const url = new URL(response.url())
    if (url.origin !== origin || !url.pathname.startsWith(targetPath)) return
    const action = url.pathname.slice(targetPath.length)
    const method = response.request().method()
    if (['directories', 'directory-tree'].includes(action) || (action === 'threads' && method === 'POST')) {
      outcomes.push([method, action, response.status()])
    }
  })
  t.after(() =>
    t.diagnostic(JSON.stringify({ outcomes, starts: starts.length, commands: commandWrites.length })),
  )
  await page.route('**/api/v2/targets/*/*', (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin !== origin) return route.fallback()
    const method = req.method()
    if (method === 'POST' && url.pathname.endsWith('/threads')) {
      starts.push([url.pathname + url.search, req.postDataJSON()])
      return route.fallback()
    }
    if (!/\/(directories|directory-tree)$/.test(url.pathname)) return route.fallback()
    const body = req.postDataJSON()
    requests.push([method, url.pathname + url.search, body])
    const fail = (detail) =>
      route.fulfill({
        status: 409,
        json: { detail, code: 'HTTP_409', requestId: '00000000-0000-4000-8000-000000000111' },
      })
    if (url.pathname === targetPath + 'directory-tree') {
      if (!mkdir) return fail(limited ? restricted : unavailable)
      if (body.directory !== null) return fail(lost)
      return route.fulfill({
        json: {
          targetId,
          epoch,
          cwd: home,
          breadcrumbs: [
            { name: '/', token: 'root' },
            { name: 'work', token: 'parent' },
          ],
          selectionToken: 'selection-home',
          items: [],
          nextCursor: null,
        },
      })
    }
    if (method === 'POST') return fail(lost)
    lists++
    const stale = mkdir && lists === 2
    const paths = [stale ? '/fixture/stale' : lists === 1 ? original : recent]
    return route.fulfill({ json: { targetId, epoch: stale ? 'old-epoch' : epoch, paths, nextCursor: null } })
  })
  const getList = ['GET', targetPath + 'directories', null]
  const expected = [getList]
  const noSessionAction = () => {
    assert.deepEqual(requests, expected)
    assert.deepEqual(
      [starts, lifecycleWrites, commandWrites, interactionWrites, settingsWrites, outside],
      [[], [], [], [], [], []],
    )
  }

  await press(button(page, '新建会话'))
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const action = (name) => button(dialog, name)
  const target = dialog.getByLabel('新建会话连接')
  const choose = action('选择此目录')
  const picked = dialog.getByLabel('已选工作目录')
  const create = action('创建会话')
  const alert = (text) => dialog.getByRole('alert').filter({ hasText: text })
  const radio = (path) => dialog.getByRole('radio', { name: path })
  await target.selectOption(targetId)
  await press(action('工作目录'))
  await press(radio(original))
  assert.equal(await picked.innerText(), original)
  assert.ok(await choose.isEnabled())
  noSessionAction()

  await press(action('浏览目录'))
  expected.push([
    'POST',
    targetPath + 'directory-tree',
    { connectionEpoch: epoch, directory: null, cursor: null },
  ])
  if (mkdir) {
    await picked.filter({ hasText: home }).waitFor()
    await press(action('新建目录'))
    await dialog.getByLabel('目录名称').fill('child')
    assert.ok(await choose.isDisabled())
    noSessionAction()
    await press(action('创建'))
    expected.push([
      'POST',
      targetPath + 'directories',
      { connectionEpoch: epoch, parent: 'parent', name: 'child' },
    ])
    // A 409 on mkdir does not establish that no write occurred. The UI reads
    // the parent exactly once. This second SFTP call also fails.
    expected.push([
      'POST',
      targetPath + 'directory-tree',
      { connectionEpoch: epoch, directory: 'parent', cursor: null },
    ])
    await alert('创建结果未确认，请核对父目录，勿重复创建。').waitFor()
    await alert(lost).waitFor()
    assert.equal(await dialog.getByLabel('目录名称').count(), 0)
  } else {
    await alert(limited ? restricted : unavailable).waitFor()
    assert.equal(await dialog.getByLabel('当前目录').count(), 0)
  }
  assert.ok(await action('新建目录').isDisabled())
  assert.ok(await action('重试').isEnabled())
  assert.ok(await choose.isDisabled())
  assert.equal(await picked.count(), 0)
  assert.ok(await action('返回常用目录').isEnabled())
  noSessionAction()

  await press(action('返回常用目录'))
  expected.push(getList)
  if (mkdir) {
    await alert('连接已变化').waitFor()
    assert.equal(await dialog.getByRole('radio').count(), 0)
    assert.equal(await picked.count(), 0)
    assert.ok(await choose.isDisabled())
    noSessionAction()
    await press(action('刷新目录'))
    expected.push(getList)
  }
  await radio(recent).waitFor()
  assert.equal(await dialog.getByRole('alert').count(), 0)
  assert.equal(await radio(original).count(), 0)
  assert.equal(await dialog.getByRole('radio').count(), 1)
  assert.equal(await radio(recent).isChecked(), false)
  assert.equal(await picked.count(), 0)
  assert.ok(await choose.isDisabled())
  await press(radio(recent))
  assert.equal(await picked.innerText(), recent)
  await press(choose)
  assert.equal(await action('工作目录').innerText(), recent)
  noSessionAction()

  if (limited) {
    // A list entry does not grant permission to start a session in a restricted environment.
    await target.selectOption('east')
    assert.equal(await action('工作目录').innerText(), '请选择目录')
    assert.ok(await create.isDisabled())
    await press(action('关闭新建会话'))
    await dialog.waitFor({ state: 'detached' })
    noSessionAction()
    return
  }

  await press(create)
  await page.getByRole('heading', { name: '空白会话 1', exact: true }).waitFor()
  assert.equal(starts.length, 1)
  const operationId = starts[0][1].operationId
  assert.ok(typeof operationId === 'string' && operationId.length > 0)
  const body = { cwd: recent, connectionEpoch: epoch, operationId }
  assert.deepEqual(starts, [[targetPath + 'threads', body]])
  assert.deepEqual(lifecycleWrites, [{ path: targetPath + 'threads', body }])
  assert.deepEqual(requests, expected)
  assert.deepEqual([commandWrites, interactionWrites, settingsWrites, outside], [[], [], [], []])
}

for (const touch of [false, true]) {
  for (const scenario of ['restricted', 'unsupported', 'mkdir']) {
    test(`F11-008 ${touch ? 'touch' : 'desktop'} ${scenario} preserves the authorized directory route`, (t) =>
      withWorkspaceFixture((ctx) => exercise(t, ctx, touch, scenario), {
        creationDirectory: { cwd: recent },
        viewport: touch ? { width: 390, height: 844 } : { width: 1280, height: 800 },
        hasTouch: touch,
      }))
  }
}
