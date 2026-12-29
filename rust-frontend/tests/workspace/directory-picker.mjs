import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'

async function directoryPicker(page) {
  await page.getByRole('button', { name: '新建会话', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  await dialog.getByLabel('新建会话连接').selectOption('west')
  const button = (name) => dialog.getByRole('button', { name, exact: true })
  await button('工作目录').click()
  return { dialog, button, choose: button('选择此目录'), selected: dialog.getByLabel('已选工作目录') }
}

test('directories: stalled pages keep only the validated choice and allow a manual retry', async () => {
  await loggedIn(async ({ page, versions, lifecycleWrites }) => {
    const requests = []
    await page.route('**/targets/west/directories*', (route) => {
      const request = route.request()
      assert.equal(request.method(), 'GET')
      requests.push(new URL(request.url()).searchParams.get('cursor'))
      const [paths, nextCursor] = [
        [['/fixture/alpha'], 'a'],
        [['/fixture/rejected'], 'a'],
        [['/fixture/alpha', 'D:\\beta'], 'b'],
        [['/fixture/new'], 'a'],
      ][requests.length - 1]
      return route.fulfill({ json: { targetId: 'west', epoch: versions.west.epoch, paths, nextCursor } })
    })
    const { dialog, button, choose, selected } = await directoryPicker(page)
    const more = button('加载更多目录')
    await dialog.getByRole('radio', { name: /alpha/ }).check()
    await more.click()
    await dialog.getByRole('alert').filter({ hasText: '目录分页未推进' }).waitFor()
    assert.equal(await dialog.getByRole('radio').count(), 1)
    assert.equal(await selected.innerText(), '/fixture/alpha')
    assert.ok(await choose.isEnabled())
    await more.click()
    await dialog.getByRole('radio', { name: /beta/ }).waitFor()
    await more.click()
    await dialog.getByText(/超过读取预算/).waitFor()
    assert.equal(await more.count(), 0)
    assert.equal(await dialog.getByRole('radio').count(), 3)
    const input = dialog.getByLabel('查找授权工作目录')
    await input.fill('BETA')
    assert.equal(await dialog.getByRole('radio').count(), 1)
    assert.ok(await choose.isDisabled())
    await input.fill('/fixture/alpha')
    assert.equal(await selected.innerText(), '/fixture/alpha')
    assert.deepEqual(requests, [null, 'a', 'a', 'b'])
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('directories: disallow signed roots and reject mixed paths or a repeated cursor without merging', async () => {
  await loggedIn(async ({ page, versions, lifecycleWrites }) => {
    const root = { name: 'D:\\', token: 'drive' }
    const child = { name: 'child', token: 'child' }
    const queries = []
    await page.route('**/targets/west/directory-tree', (route) => {
      const { directory, cursor } = route.request().postDataJSON()
      queries.push([directory, cursor])
      const [cwd, name, nextCursor] = [
        ['/', 'virtual', null],
        [root.name, 'drive', null],
        ['D:\\child', 'first', 'a'],
        ['D:\\other', 'mixed', 'b'],
        ['D:\\child', 'more', 'b'],
        ['D:\\child', 'cycle', 'a'],
        ['D:\\child', 'last', null],
      ][queries.length - 1]
      const node = { name, token: name }
      return route.fulfill({
        json: {
          targetId: 'west',
          epoch: versions.west.epoch,
          cwd,
          breadcrumbs: [
            { name: '此电脑', token: 'root' },
            ...(name === 'virtual' ? [] : name === 'drive' ? [root] : [root, child]),
          ],
          items: [name === 'virtual' ? root : name === 'drive' ? child : node],
          selectionToken: 'unexpected-root-token',
          nextCursor,
        },
      })
    })
    const { dialog, button, choose, selected } = await directoryPicker(page)
    await button('浏览目录').click()
    for (const entry of [root, child]) {
      await button(entry.name).waitFor()
      assert.ok(await choose.isDisabled())
      assert.ok(await button('新建目录').isDisabled())
      assert.equal(await selected.count(), 0)
      await button(entry.name).click()
    }
    for (const message of ['目录已变化', '目录分页未推进']) {
      await selected.waitFor()
      await button('加载更多目录').click()
      await dialog.getByRole('alert').filter({ hasText: message }).waitFor()
      assert.ok(await choose.isDisabled())
      assert.ok(await button('新建目录').isDisabled())
      assert.equal(await selected.count(), 0)
      assert.equal(await button('加载更多目录').count(), 0)
      assert.ok(await button('first').isVisible())
      assert.equal((await button('mixed').count()) + (await button('cycle').count()), 0)
      await button('重试').click()
    }
    await button('last').waitFor()
    assert.equal(await selected.innerText(), 'D:\\child')
    assert.ok(await button('more').isVisible())
    assert.deepEqual(queries, [
      [null, null],
      ['drive', null],
      ['child', null],
      ['child', 'a'],
      ['child', 'a'],
      ['child', 'b'],
      ['child', 'b'],
    ])
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('directories: correct a rejected name, then reconcile a stale mkdir receipt without replay', async () => {
  await loggedIn(async ({ page, versions, lifecycleWrites, commandWrites }) => {
    const reads = [],
      writes = []
    const home = { name: 'fixture', token: 'signed-home' }
    const folder = { name: 'child', token: 'signed-child' }
    const tree = (node) => ({
      targetId: 'west',
      epoch: versions.west.epoch,
      cwd: node === folder ? '/fixture/child' : '/fixture',
      breadcrumbs: [{ name: '/', token: 'root' }, home, ...(node === folder ? [folder] : [])],
      items: node === folder ? [] : [folder],
      selectionToken: 'signed-choice',
      nextCursor: null,
    })
    await page.route('**/targets/west/directory-tree', (route) => {
      const { directory, cursor } = route.request().postDataJSON()
      reads.push([directory, cursor])
      return route.fulfill({ json: tree(directory === folder.token ? folder : home) })
    })
    await page.route('**/targets/west/directories', (route) => {
      if (route.request().method() !== 'POST') return route.fallback()
      writes.push(route.request().postDataJSON())
      if (writes.length === 1)
        return route.fulfill({
          status: 409,
          json: { detail: '请更正名称', code: 'BAD_NAME', phase: 'before_dispatch', nextAction: 'correct' },
        })
      return route.fulfill({ status: 201, json: { ...tree(folder), epoch: 'old-epoch' } })
    })
    const { dialog, button, choose, selected } = await directoryPicker(page)
    await button('浏览目录').click()
    await button('新建目录').click()
    const input = dialog.getByLabel('目录名称')
    assert.ok(await input.evaluate((el) => el === document.activeElement))
    await input.fill('invalid')
    await input.press('Enter')
    await dialog.getByText('请更正名称').waitFor()
    assert.equal(await input.inputValue(), 'invalid')
    assert.equal(reads.length, 1)
    assert.equal(writes.length, 1)
    assert.ok(await choose.isDisabled())
    await input.fill(' child ')
    await button('创建').click()
    const warning = dialog.getByText(/请核对父目录/)
    await warning.waitFor()
    await selected.waitFor()
    assert.equal(await selected.innerText(), '/fixture')
    assert.equal(await input.count(), 0)
    await button('child').click()
    await selected.filter({ hasText: '/fixture/child' }).waitFor()
    assert.ok(await warning.isVisible())
    await button('新建目录').click()
    assert.equal(await warning.count(), 0)
    assert.equal(await input.inputValue(), '')
    assert.deepEqual(
      writes,
      ['invalid', 'child'].map((name) => ({
        connectionEpoch: versions.west.epoch,
        parent: home.token,
        name,
      })),
    )
    assert.deepEqual(reads, [
      [null, null],
      [home.token, null],
      [folder.token, null],
    ])
    assert.equal(lifecycleWrites.length + commandWrites.length, 0)
  })
})

for (const mobile of [true, false]) {
  test(
    'directories: keyboard cycle, responsive history and draft retention when opened at ' +
      (mobile ? '390px' : '1280px'),
    async () => {
      const compact = { width: 390, height: 800 },
        wide = { width: 1280, height: 800 }
      await withWorkspaceFixture(
        async (ctx) => {
          const { page, lifecycleWrites } = ctx
          await loginWorkspace(ctx)
          let reads = 0
          page.on('request', (req) => {
            if (new URL(req.url()).pathname.endsWith('/targets/west/directories')) reads++
          })
          await page.getByRole('button', { name: '新建会话', exact: true }).click()
          const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
          const button = (name) => dialog.getByRole('button', { name, exact: true })
          const name = dialog.getByLabel('会话名（可选）')
          await dialog.getByLabel('新建会话连接').selectOption('west')
          await name.fill('保留草稿')
          const opener = button('工作目录')
          const historyMarker = () => page.evaluate(() => !!history.state?.directoryPicker)
          const fullWidth = () =>
            dialog.evaluate((el) => Math.abs(el.getBoundingClientRect().width - innerWidth) < 1)
          const focus = (el) => el.evaluate((el) => el === document.activeElement)
          await opener.click()
          const cancel = button('取消选择目录'),
            choose = button('选择此目录')
          const recent = dialog.getByRole('radio', { name: /west-project/ })
          await recent.waitFor()
          assert.ok(await focus(cancel))
          assert.equal(await fullWidth(), mobile)
          assert.equal(await historyMarker(), mobile)
          await recent.check()
          await cancel.focus()
          await page.keyboard.press('Shift+Tab')
          assert.ok(await focus(choose))
          await page.keyboard.press('Tab')
          assert.ok(await focus(cancel))
          await page.setViewportSize(mobile ? wide : compact)
          await page.waitForFunction((narrow) => matchMedia('(max-width:760px)').matches === narrow, !mobile)
          assert.equal(await fullWidth(), !mobile)
          assert.equal(await historyMarker(), mobile)
          assert.ok(await recent.isChecked())
          if (mobile) await page.goBack()
          else await cancel.click()
          await opener.waitFor()
          assert.ok(await focus(opener))
          assert.equal(await historyMarker(), false)
          if (mobile) {
            await page.goForward()
            assert.ok(await historyMarker())
          }
          assert.equal(await name.inputValue(), '保留草稿')
          assert.equal(await opener.innerText(), '请选择目录')
          assert.ok(await button('创建会话').isDisabled())
          assert.equal(reads, 1)
          assert.equal(lifecycleWrites.length, 0)
        },
        { viewport: mobile ? compact : wide, hasTouch: mobile },
      )
    },
  )
}

test('directories: mobile back while mkdir is pending keeps the same confirmation and never replays', async () => {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, versions, lifecycleWrites } = ctx
      await loginWorkspace(ctx)
      const home = { name: 'fixture', token: 'home' }
      const child = { name: 'project', token: 'child' }
      const parent = {
        targetId: 'west',
        epoch: versions.west.epoch,
        cwd: '/fixture',
        breadcrumbs: [{ name: '/', token: 'root' }, home],
        items: [],
        selectionToken: 'signed-home',
        nextCursor: null,
      }
      const result = {
        ...parent,
        cwd: '/fixture/project',
        breadcrumbs: [...parent.breadcrumbs, child],
        selectionToken: 'signed-project',
      }
      const pending = Promise.withResolvers()
      const calls = []
      await page.route('**/targets/west/directory-tree', (route) => route.fulfill({ json: parent }))
      await page.route('**/targets/west/directories', async (route) => {
        if (route.request().method() !== 'POST') return route.fallback()
        calls.push(route.request().postDataJSON())
        await pending.promise
        return route.fulfill({ status: 201, json: result })
      })
      const { dialog, button, selected, choose } = await directoryPicker(page)
      await button('浏览目录').click()
      await button('新建目录').click()
      const input = dialog.getByLabel('目录名称')
      await input.fill(child.name)
      const sent = page.waitForRequest(
        (req) => req.method() === 'POST' && new URL(req.url()).pathname.endsWith('/west/directories'),
      )
      try {
        await input.press('Enter')
        await sent
        await page.goBack()
        await page.waitForFunction(() => history.state?.directoryPicker === true)
        assert.ok(await button('取消选择目录').isDisabled())
        assert.ok(await choose.isDisabled())
        assert.ok(await input.isDisabled())
        assert.equal(await selected.count(), 0)
      } finally {
        pending.resolve()
      }
      await selected.waitFor()
      assert.equal(await selected.innerText(), result.cwd)
      await page.goBack()
      await button('工作目录').waitFor()
      assert.ok(await button('创建会话').isDisabled())
      assert.deepEqual(calls, [
        { connectionEpoch: versions.west.epoch, parent: home.token, name: child.name },
      ])
      assert.equal(lifecycleWrites.length, 0)
    },
    { viewport: { width: 390, height: 800 }, hasTouch: true },
  )
})

test('directories: catalog GET and read-only tree POST each retry a transient response', async () => {
  await loggedIn(async ({ page, versions, lifecycleWrites }) => {
    let recent = 0
    const trees = []
    const unavailable = { status: 503, json: { detail: 'temporary' } }
    const scope = { targetId: 'west', epoch: versions.west.epoch }
    await page.route('**/targets/west/directories', (route) => {
      assert.equal(route.request().method(), 'GET')
      return route.fulfill(
        ++recent === 1 ? unavailable : { json: { ...scope, paths: ['/fixture'], nextCursor: null } },
      )
    })
    await page.route('**/targets/west/directory-tree', (route) => {
      assert.equal(route.request().method(), 'POST')
      trees.push(route.request().postDataJSON())
      return route.fulfill(
        trees.length === 1
          ? unavailable
          : {
              json: {
                ...scope,
                cwd: '/fixture',
                breadcrumbs: [
                  { name: '/', token: 'root' },
                  { name: 'fixture', token: 'home' },
                ],
                items: [],
                selectionToken: 'signed-home',
                nextCursor: null,
              },
            },
      )
    })
    const { dialog, button, selected } = await directoryPicker(page)
    await dialog.getByRole('radio', { name: /fixture/ }).waitFor()
    await button('浏览目录').click()
    await selected.waitFor()
    assert.equal(await selected.innerText(), '/fixture')
    assert.equal(recent, 2)
    assert.deepEqual(
      trees,
      [0, 1].map(() => ({ directory: null, cursor: null, connectionEpoch: scope.epoch })),
    )
    assert.equal(lifecycleWrites.length, 0)
  })
})
