import { test, assert, active, button, component, field } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'

const node = (name, token = name) => ({ name, token })
const home = {
  cwd: '/fixture',
  breadcrumbs: [node('/', 'root'), node('fixture', 'home')],
  items: [node('child')],
  nextCursor: null,
  selectionToken: 'choose-home',
}
const leaf = {
  cwd: '/fixture/child',
  breadcrumbs: [...home.breadcrumbs, node('child')],
  items: [],
  nextCursor: null,
  selectionToken: 'choose-child',
}

async function pick(p) {
  await button(p, '新建会话').click()
  const dialog = p.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const dir = button(dialog, '工作目录')
  await field(dialog, '新建会话连接').selectOption('')
  // CHECK dir-no-target
  assert.ok(await dir.isDisabled())
  await field(dialog, '新建会话连接').selectOption('west')
  await dir.click()
  return {
    dialog,
    dir,
    close: button(dialog, '取消选择目录'),
    confirm: button(dialog, '选择此目录'),
    selected: field(dialog, '已选工作目录'),
    browse: button(dialog, '浏览目录'),
  }
}

// Workbench tests exercise the production composition, including the store and HTTP adapter.
test('desktop keyboard, pointer, native radio, search and preserving a previous directory', () =>
  workbench(async ({ page: p, versions, lifecycleWrites }) => {
    const calls = []
    await p.route('**/targets/west/directories', (r) => {
      calls.push(r.request().method())
      return r.fulfill({
        json: {
          targetId: 'west',
          epoch: versions.west.epoch,
          paths: ['/fixture/Alpha', '/fixture/B\\path', 'D:\\目录\\Beta', 'D:\\'],
          nextCursor: null,
        },
      })
    })
    const { dialog, close, dir, confirm, selected } = await pick(p)
    const alpha = dialog.getByRole('radio', { name: /Alpha/ })
    await alpha.waitFor()
    // CHECK dir-focus
    await active(close)
    assert.ok(!(await p.evaluate(() => history.state?.directoryPicker)))
    await button(dialog, '常用目录').click()
    assert.equal(await button(dialog, '常用目录').getAttribute('aria-pressed'), 'true')
    // CHECK dir-display
    assert.deepEqual(await dialog.locator('.workspace-choice strong').allTextContents(), [
      'Alpha',
      'B\\path',
      'Beta',
      'D:\\',
    ])
    await alpha.press('Space')
    // CHECK dir-radio
    assert.equal(await selected.innerText(), '/fixture/Alpha')
    assert.ok(await alpha.isChecked())
    await close.press('Shift+Tab')
    // CHECK dir-back-tab
    await active(confirm)
    await p.keyboard.press('Tab')
    // CHECK dir-tab
    await active(close)
    const search = field(dialog, '查找授权工作目录')
    await search.fill('   BEta ')
    // CHECK dir-filter
    assert.deepEqual(await dialog.locator('.workspace-choice strong').allTextContents(), ['Beta'])
    assert.ok(await confirm.isDisabled())
    await search.fill('none')
    await dialog.getByText('无匹配项目。').waitFor()
    assert.equal(await selected.count(), 0)
    await search.fill(' FIXture/ ')
    // CHECK dir-restore
    assert.ok(await alpha.isChecked())
    assert.deepEqual(await dialog.locator('.workspace-choice strong').allTextContents(), ['Alpha', 'B\\path'])
    assert.deepEqual(calls, ['GET'])
    await confirm.click()
    await active(dir)
    assert.equal(await dir.innerText(), '/fixture/Alpha')
    await field(dialog, '会话名（可选）').fill('题目')
    for (const way of ['close', 'scrim', 'escape']) {
      await dir.click()
      await alpha.waitFor()
      assert.equal(await search.inputValue(), '')
      assert.equal(await selected.count(), 0)
      await dialog.locator('.workspace-choice', { hasText: 'Beta' }).click()
      // CHECK dir-label
      assert.equal(await selected.innerText(), 'D:\\目录\\Beta')
      if (way === 'close') await close.click()
      if (way === 'escape') await p.keyboard.press('Escape')
      if (way === 'scrim') {
        const box = await dialog.boundingBox()
        await p.mouse.move(box.x + 20, box.y + 20)
        await p.mouse.down()
        await p.mouse.move(2, 2)
        await p.mouse.up()
        assert.ok(await close.isVisible())
        await p.mouse.click(2, 2)
      }
      await dir.waitFor()
      // CHECK dir-dismiss
      await active(dir)
      assert.equal(await dir.innerText(), '/fixture/Alpha')
      assert.equal(await field(dialog, '会话名（可选）').inputValue(), '题目')
    }
    assert.deepEqual(lifecycleWrites, [])
  }))

test('recent directory read errors, duplicate paths, stalled cursors and full refresh', () =>
  workbench(async ({ page: p, versions }) => {
    const calls = []
    const replies = [
      { paths: ['/a'], nextCursor: 'first' },
      { paths: ['/b'], nextCursor: 'first' },
      { paths: ['/a', '/b'], nextCursor: 'second' },
      { paths: ['/b', '/c'], nextCursor: 'first' },
      { paths: ['/a'] },
      { paths: ['/c'] },
      { targetId: 'east', paths: ['/wrong'] },
      { epoch: 'prior', paths: ['/stale'] },
      { paths: [], nextCursor: 'last' },
      { paths: ['/end'] },
    ]
    await p.route('**/targets/west/directories*', (r) => {
      calls.push(new URL(r.request().url()).searchParams.get('cursor'))
      return r.fulfill({
        json: { targetId: 'west', epoch: versions.west.epoch, nextCursor: null, ...replies.shift() },
      })
    })
    const { dialog, selected, confirm } = await pick(p)
    const a = dialog.getByRole('radio', { name: /\/a/ })
    const more = button(dialog, '加载更多目录')
    const refresh = button(dialog, '刷新目录')
    const alert = dialog.getByRole('alert')
    await a.check()
    await more.click()
    await alert.filter({ hasText: '目录分页未推进' }).waitFor()
    // CHECK dir-pagination-deny
    assert.equal(await selected.innerText(), '/a')
    assert.ok(await confirm.isEnabled())
    await more.click()
    await dialog.getByRole('radio', { name: /\/b/ }).waitFor()
    await more.click()
    await dialog.getByText(/超过读取预算/).waitFor()
    // CHECK dir-pagination-merge
    assert.deepEqual(await dialog.locator('.workspace-choice small').allTextContents(), ['/a', '/b', '/c'])
    assert.equal(await more.count(), 0)
    await refresh.click()
    await gone(dialog.getByText(/超过读取预算/))
    await p.waitForFunction(() => document.querySelectorAll('.workspace-choice').length === 1)
    // CHECK dir-refresh-keep
    assert.ok(await a.isChecked())
    await refresh.click()
    const c = dialog.getByRole('radio', { name: /\/c/ })
    await c.waitFor()
    // CHECK dir-refresh-drop
    assert.ok(await confirm.isDisabled())
    await c.check()
    for (let i = 0; i < 2; i++) {
      await refresh.click()
      await alert.filter({ hasText: '连接已变化' }).waitFor()
      // CHECK dir-stale
      assert.ok(await c.isDisabled())
      assert.ok(await confirm.isDisabled())
      assert.equal(await selected.count(), 0)
    }
    await refresh.click()
    await more.waitFor()
    // CHECK dir-empty-cursor
    assert.equal(await dialog.getByRole('radio').count(), 0)
    await more.click()
    await dialog.getByRole('radio', { name: /\/end/ }).waitFor()
    assert.deepEqual(calls, [null, 'first', 'first', 'second', null, null, null, null, null, 'last'])
  }))

test('directory browser Windows drive roots, breadcrumbs, reloading the current path and home', () =>
  workbench(async ({ page: p, versions }) => {
    const pc = node('此电脑', 'pc'),
      drive = node('D:\\', 'drive'),
      project = node('项目', 'work')
    const pages = {
      pc: { breadcrumbs: [pc], cwd: '/', items: [drive] },
      drive: { breadcrumbs: [pc, drive], cwd: 'D:\\', items: [project] },
      work: {
        breadcrumbs: [pc, drive, project],
        cwd: 'D:\\项目',
        items: [],
        selectionToken: 'signed-choice',
      },
    }
    const calls = []
    await p.route('**/targets/west/directory-tree', (r) => {
      const { directory, cursor } = r.request().postDataJSON()
      calls.push([directory, cursor])
      return r.fulfill({
        json: {
          targetId: 'west',
          epoch: versions.west.epoch,
          nextCursor: null,
          selectionToken: null,
          ...pages[directory ?? 'work'],
        },
      })
    })
    const { dialog, selected, browse, confirm } = await pick(p)
    const crumbs = dialog.getByRole('navigation', { name: '目录路径' })
    const entries = dialog.locator('.directory-list')
    await browse.click()
    await selected.waitFor()
    await browse.click()
    // CHECK dir-tree-active
    assert.equal(await browse.getAttribute('aria-pressed'), 'true')
    assert.equal(calls.length, 1)
    await button(crumbs, '此电脑').click()
    await button(entries, 'D:\\').waitFor()
    // CHECK dir-pc
    assert.ok(await button(dialog, '返回上级目录').isDisabled())
    assert.ok(await confirm.isDisabled())
    assert.ok(await button(dialog, '新建目录').isDisabled())
    await button(entries, 'D:\\').click()
    await button(entries, '项目').waitFor()
    // CHECK dir-drive
    assert.equal(await button(crumbs, 'D:\\').getAttribute('aria-current'), 'page')
    assert.ok(await confirm.isDisabled())
    assert.ok(await button(dialog, '新建目录').isDisabled())
    await button(entries, '项目').click()
    await dialog.getByText('没有子目录。').waitFor()
    // CHECK dir-win-select
    assert.equal(await selected.innerText(), 'D:\\项目')
    await button(crumbs, '项目').click()
    await selected.waitFor()
    await button(crumbs, 'D:\\').click()
    await dialog.getByText('请选择下一级目录。').waitFor()
    await button(dialog, '主目录').click()
    await selected.waitFor()
    // CHECK dir-breadcrumb
    assert.deepEqual(calls, [
      [null, null],
      ['pc', null],
      ['drive', null],
      ['work', null],
      ['work', null],
      ['drive', null],
      [null, null],
    ])
  }, phone))

// The same Vue picker, with injected directory readers and a deterministic minute tick.
async function picker(t, options = {}) {
  const p = await component(t, options)
  await p.evaluate(
    async ({ home, leaf }) => {
      const scheduled = window.setInterval
      const cancelled = window.clearInterval
      window.counters = { reads: 0, trees: 0, writes: 0, creates: [] }
      window.hold = {}
      window.setInterval = (fn, ms, ...rest) => {
        if (ms !== 60000) return scheduled(fn, ms, ...rest)
        window.minute = fn
        return -1
      }
      window.clearInterval = (id) => {
        if (id === -1) delete window.minute
        else cancelled(id)
      }
      const pause = async (name, signal) => {
        if (window.hold[name])
          await new Promise((resolve) => {
            window.hold[name] = { signal, resolve }
          })
      }
      const scoped = {
        targets: [{ target: 'west', epoch: 'one', label: '设备' }],
        initialTarget: 'west',
        models: async () => ({ available: true, items: [{ model: 's' }] }),
        pending: () => [],
        async read(scope, cursor, signal) {
          const id = ++window.counters.reads
          await pause('read', signal)
          return { items: [{ id: '/d' + id, cwd: '/d' + id }], nextCursor: null, complete: true }
        },
        async browse(scope, { directory }, signal) {
          window.counters.trees++
          await pause('tree', signal)
          return directory === 'child' ? leaf : home
        },
        async mkdir(scope, input, signal) {
          window.counters.writes++
          await pause('write', signal)
          return leaf
        },
        async create(scope, choice) {
          window.counters.creates.push(choice)
        },
      }
      await window.mount('WorkspaceDialog.vue', { scoped }, {}, ['close'])
    },
    { home, leaf },
  )
  const dir = button(p, '工作目录')
  return {
    p,
    dir,
    close: button(p, '取消选择目录'),
    confirm: button(p, '选择此目录'),
    selected: field(p, '已选工作目录'),
    browse: button(p, '浏览目录'),
    folder: button(p, '新建目录'),
    input: field(p, '目录名称'),
  }
}

test('minute refresh only for idle recents, returns abort on close and preserves confirmed choices', async (t) => {
  const { p, dir, close, confirm, browse } = await picker(t)
  const minute = () => p.evaluate(() => window.minute())
  const reads = () => p.evaluate(() => window.counters.reads)
  await minute()
  assert.equal(await reads(), 0)
  await p.evaluate(() => (window.hold.read = true))
  await dir.click()
  await p.getByText('正在查找常用目录…').waitFor()
  await minute()
  // CHECK dir-pending
  assert.equal(await reads(), 1)
  assert.ok(await button(p, '刷新目录').isDisabled())
  await close.click()
  const aborted = await p.evaluate(() => {
    const prev = window.hold.read
    delete window.hold.read
    window.delayed = prev.resolve
    return prev.signal.aborted
  })
  // CHECK dir-cancel-read
  assert.ok(aborted)
  await dir.click()
  const old = p.getByRole('radio', { name: /\/d2/ })
  await old.check()
  await p.evaluate(() => window.delayed())
  assert.ok(await old.isChecked())
  await minute()
  await p.getByRole('radio', { name: /\/d3/ }).waitFor()
  // CHECK dir-minute
  assert.ok(await confirm.isDisabled())
  await browse.click()
  await field(p, '当前目录').waitFor()
  await minute()
  assert.equal(await reads(), 3)
  await confirm.click()
  await minute()
  assert.equal(await reads(), 3)
  await button(p, '创建会话').click()
  // CHECK dir-tree-payload
  assert.deepEqual(await p.evaluate(() => window.counters.creates), [
    { directoryId: '/fixture', directoryToken: 'choose-home' },
  ])
  await dir.click()
  await p.getByRole('radio', { name: /\/d4/ }).check()
  await confirm.click()
  await button(p, '创建会话').click()
  // CHECK dir-recent-payload
  assert.deepEqual(await p.evaluate(() => window.counters.creates.at(-1)), { directoryId: '/d4' })
})

test('losing the selected device, renewing its epoch and unmounting while loading a tree', async (t) => {
  const { p, dir, close, browse, confirm } = await picker(t)
  await dir.click()
  await p.getByRole('radio').check()
  await confirm.click()
  await dir.click()
  await browse.click()
  await field(p, '当前目录').waitFor()
  await p.evaluate(() => (window.props.scoped.targets = []))
  // CHECK dir-target-lost
  await p.getByText('设备暂不可用，请返回选择设备。').waitFor()
  assert.ok(await browse.isDisabled())
  assert.ok(await button(p, '常用目录').isDisabled())
  assert.ok(await confirm.isDisabled())
  await p.evaluate(() => (window.props.scoped.targets = [{ target: 'west', epoch: 'two', label: '设备' }]))
  await p.getByRole('radio').waitFor()
  await close.click()
  assert.equal(await dir.innerText(), '请选择目录')
  await dir.click()
  await p.evaluate(() => (window.hold.tree = true))
  await browse.click()
  await p.getByText('正在读取服务器目录…').waitFor()
  // CHECK dir-load
  await active(p.locator('.directory-list'))
  assert.equal(await p.locator('.directory-list').getAttribute('aria-busy'), 'true')
  assert.ok(await button(p, '主目录').isDisabled())
  assert.ok(await confirm.isDisabled())
  await p.keyboard.press('Escape')
  await dir.waitFor()
  // CHECK dir-cancel-tree
  assert.ok(await p.evaluate(() => window.hold.tree.signal.aborted))
  await p.evaluate(() => window.hold.tree.resolve())
  assert.equal(await dir.innerText(), '请选择目录')
})

test('760 CSS pixels or less isolate the picker in history, including landscape and unmount', async (t) => {
  const { p, dir, close } = await picker(t, { hasTouch: true, viewport: { width: 760, height: 390 } })
  await p.evaluate(() => history.replaceState({ source: 'directory-fixture' }, ''))
  await dir.tap()
  const dialog = p.getByRole('dialog', { name: '选择工作目录' })
  // CHECK dir-width
  assert.deepEqual(await dialog.boundingBox(), { x: 0, y: 0, width: 760, height: 390 })
  assert.deepEqual(await p.evaluate(() => history.state), {
    source: 'directory-fixture',
    directoryPicker: true,
  })
  await close.tap()
  await p.waitForFunction(() => !history.state?.directoryPicker)
  await active(dir)
  await p.setViewportSize({ width: 761, height: 390 })
  await dir.tap()
  assert.ok((await dialog.boundingBox()).width < 761)
  assert.deepEqual(await p.evaluate(() => history.state), { source: 'directory-fixture' })
  await close.tap()
  await p.setViewportSize(phone.viewport)
  await dir.tap()
  await p.goBack()
  await active(dir)
  // CHECK dir-back
  assert.deepEqual(await p.evaluate(() => history.state), { source: 'directory-fixture' })
  await dir.tap()
  await p.evaluate(() => window.mountedApp.unmount())
  await p.waitForFunction(() => !history.state?.directoryPicker)
  await p.evaluate(() => window.dispatchEvent(new PopStateEvent('popstate')))
  // CHECK dir-unmount
  assert.deepEqual(await p.evaluate(() => [typeof window.minute, window.calls, history.state]), [
    'undefined',
    [],
    { source: 'directory-fixture' },
  ])
})

test('mkdir blocks cancellation and browser back, emits a single creation and then permits confirmation', async (t) => {
  const { p, dir, close, confirm, browse, folder, input, selected } = await picker(t, phone)
  await dir.tap()
  await browse.tap()
  await selected.waitFor()
  await folder.tap()
  // CHECK dir-edit
  await active(input)
  assert.equal(await input.getAttribute('maxlength'), '255')
  assert.equal(await input.getAttribute('autocomplete'), 'off')
  assert.equal(await selected.count(), 0)
  assert.ok(await confirm.isDisabled())
  await input.fill('  ')
  const create = button(p, '创建')
  // CHECK dir-empty-name
  assert.ok(await create.isDisabled())
  await input.press('Enter')
  assert.equal(await p.evaluate(() => window.counters.writes), 0)
  await input.press('Escape')
  // CHECK dir-cancel-edit
  assert.equal(await selected.innerText(), '/fixture')
  assert.equal(await input.count(), 0)
  await folder.tap()
  assert.equal(await input.inputValue(), '')
  await input.fill('child')
  await p.evaluate(() => (window.hold.write = true))
  await create.tap()
  await p.getByText('正在创建目录…').waitFor()
  // CHECK dir-lock
  for (const control of [
    input,
    close,
    confirm,
    button(p, '取消'),
    create,
    button(p, '返回常用目录'),
    button(p, '主目录'),
    field(p, '显示隐藏目录'),
  ])
    assert.ok(await control.isDisabled())
  await p.evaluate(() => document.querySelector('form').requestSubmit())
  await p.getByRole('dialog').dispatchEvent('keydown', { key: 'Escape', bubbles: true })
  await p.goBack()
  await p.waitForFunction(() => history.state?.directoryPicker)
  // CHECK dir-back-locked
  assert.ok(await close.isVisible())
  assert.equal(await p.evaluate(() => window.counters.writes), 1)
  await p.evaluate(() => window.hold.write.resolve())
  await p.getByText('没有子目录。').waitFor()
  assert.equal(await selected.innerText(), '/fixture/child')
  await confirm.tap()
  await p.waitForFunction(() => !history.state?.directoryPicker)
  assert.equal(await dir.innerText(), '/fixture/child')
  assert.deepEqual(await p.evaluate(() => window.counters.creates), [])
})

test('a response from a previous mkdir is ignored after the target changes', async (t) => {
  const { p, dir, browse, confirm, folder, input } = await picker(t)
  await dir.click()
  await browse.click()
  await folder.click()
  await input.fill('child')
  await p.evaluate(() => (window.hold.write = true))
  await input.press('Enter')
  await p.getByText('正在创建目录…').waitFor()
  await p.evaluate(() => (window.props.scoped.targets[0].epoch = 'renewed'))
  await p.getByRole('radio').waitFor()
  assert.ok(await p.evaluate(() => window.hold.write.signal.aborted))
  await p.evaluate(() => window.hold.write.resolve())
  await tick(p)
  // CHECK dir-write-expired
  assert.ok(await confirm.isDisabled())
  assert.ok(await browse.isEnabled())
  assert.equal(await field(p, '已选工作目录').count(), 0)
})

test('directory navigation, cursor mismatch, retry, duplicate item updates and loops', () =>
  workbench(async ({ page: p, versions, lifecycleWrites }) => {
    const calls = []
    const replies = [
      { nextCursor: 'page-a' },
      { cwd: '/changed', nextCursor: 'page-b' },
      { nextCursor: 'page-a' },
      { items: [node('child', 'updated'), node('.hidden')], nextCursor: 'page-b' },
      { nextCursor: 'page-a' },
      { items: [node('child', 'updated'), node('.hidden')] },
      leaf,
    ]
    await p.route('**/targets/west/directory-tree', (r) => {
      const { directory, cursor } = r.request().postDataJSON()
      calls.push([directory, cursor])
      return r.fulfill({
        json: { targetId: 'west', epoch: versions.west.epoch, ...home, ...replies.shift() },
      })
    })
    const { dialog, selected, browse, confirm } = await pick(p)
    await browse.click()
    const more = button(dialog, '加载更多目录')
    const retry = button(dialog, '重试')
    await more.click()
    await dialog.getByText('目录已变化，请重新浏览。').waitFor()
    // CHECK dir-tree-changed
    assert.ok(await confirm.isDisabled())
    assert.equal(await selected.count(), 0)
    assert.equal(await more.count(), 0)
    await retry.click()
    // CHECK dir-tree-stalled
    await dialog.getByText('目录分页未推进。').waitFor()
    await retry.click()
    await selected.waitFor()
    const items = dialog.locator('.directory-entry bdi')
    assert.deepEqual(await items.allTextContents(), ['child'])
    await field(dialog, '显示隐藏目录').check()
    // CHECK dir-tree-merge
    assert.deepEqual(await items.allTextContents(), ['child', '.hidden'])
    await more.click()
    // CHECK dir-tree-cycle
    await dialog.getByText('目录分页未推进。').waitFor()
    assert.ok(await button(dialog, '新建目录').isDisabled())
    await retry.click()
    await selected.waitFor()
    await gone(more)
    await button(dialog, 'child').click()
    await dialog.getByText('没有子目录。').waitFor()
    assert.equal(await selected.innerText(), leaf.cwd)
    // CHECK dir-tree-retry
    assert.deepEqual(calls, [
      [null, null],
      [null, 'page-a'],
      [null, 'page-a'],
      [null, 'page-a'],
      [null, 'page-b'],
      [null, 'page-b'],
      ['updated', null],
    ])
    assert.equal(lifecycleWrites.length, 0)
  }))

test('folder validation before dispatch permits correction, mismatched receipt reads parent once', () =>
  workbench(async ({ page: p, versions, lifecycleWrites }) => {
    const requests = []
    const scope = { targetId: 'west', epoch: versions.west.epoch }
    await p.route('**/targets/west/directory-tree', (r) => {
      requests.push(r.request().postDataJSON())
      return r.fulfill({ json: { ...scope, ...home } })
    })
    await p.route('**/targets/west/directories', (r) => {
      if (r.request().method() === 'GET') return r.fallback()
      const data = r.request().postDataJSON()
      requests.push(data)
      if (data.name === 'first')
        return r.fulfill({
          status: 422,
          json: {
            detail: '请修改目录名',
            code: 'INVALID_INPUT',
            phase: 'before_dispatch',
            nextAction: 'correct',
          },
        })
      if (data.name === 'second') return r.fulfill({ json: { ...scope, ...leaf, epoch: 'changed' } })
      return r.fulfill({ status: 201, json: { ...scope, ...leaf } })
    })
    const { dialog, browse, selected, confirm } = await pick(p)
    const folder = button(dialog, '新建目录')
    const create = button(dialog, '创建')
    const input = field(dialog, '目录名称')
    await browse.click()
    await folder.click()
    await input.fill('   first   ')
    await create.click()
    // CHECK dir-before
    await dialog.getByRole('alert').filter({ hasText: '请修改目录名' }).waitFor()
    assert.ok(await input.isEnabled())
    assert.ok(await confirm.isDisabled())
    await input.fill('second')
    await create.click()
    await dialog.getByText(/请核对父目录/).waitFor()
    await selected.waitFor()
    // CHECK dir-wrong-epoch
    assert.equal(await selected.innerText(), home.cwd)
    assert.equal(await input.count(), 0)
    await folder.click()
    assert.equal(await input.inputValue(), '')
    assert.equal(await dialog.getByRole('alert').count(), 0)
    await input.fill('  child  ')
    await create.click()
    await dialog.getByText('没有子目录。').waitFor()
    assert.equal(await selected.innerText(), leaf.cwd)
    const connectionEpoch = scope.epoch
    // CHECK dir-submit-click
    assert.deepEqual(requests, [
      { connectionEpoch, directory: null, cursor: null },
      { connectionEpoch, parent: 'home', name: 'first' },
      { connectionEpoch, parent: 'home', name: 'second' },
      { connectionEpoch, directory: 'home', cursor: null },
      { connectionEpoch, parent: 'home', name: 'child' },
    ])
    assert.equal(lifecycleWrites.length, 0)
  }))

test('new tree page scroll and navigation while editing discard uncommitted text', async (t) => {
  const { p, dir, browse, folder, input, selected } = await picker(t, phone)
  await p.evaluate(
    ({ home, leaf }) => {
      const crumbs = Array.from({ length: 15 }, (_, n) => ({ name: '层' + n, token: 'level' + n }))
      const items = Array.from({ length: 30 }, (_, n) => ({ name: '子目录' + n, token: 'item' + n }))
      window.props.scoped.browse = async (scope, { directory }) =>
        directory ? { ...leaf, breadcrumbs: [...crumbs, ...leaf.breadcrumbs], items } : { ...home, items }
    },
    { home, leaf },
  )
  await dir.tap()
  await browse.tap()
  const entries = p.locator('.directory-list')
  await button(entries, '子目录25').scrollIntoViewIfNeeded()
  assert.ok(await entries.evaluate((el) => el.scrollTop > 0))
  await folder.tap()
  await input.fill('草稿')
  await button(entries, '子目录25').tap()
  await selected.filter({ hasText: leaf.cwd }).waitFor()
  // CHECK dir-scroll
  assert.equal(await entries.evaluate((el) => el.scrollTop), 0)
  const crumbs = p.locator('.breadcrumbs')
  assert.ok(
    await crumbs.evaluate((el) => el.scrollLeft > 0 && el.scrollWidth - el.clientWidth - el.scrollLeft < 1),
  )
  assert.equal(await input.count(), 0)
  await folder.tap()
  assert.equal(await input.inputValue(), '')
  await button(p, '主目录').tap()
  await selected.waitFor()
  // CHECK dir-edit-navigate
  assert.equal(await p.evaluate(() => window.counters.writes), 0)
})

test('identity, connection generation and abort are checked before and after each directory call', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const { useSessionManagement } = await import('/src/workspace/sessionManagementStore.ts')
    const scope = { target: 'west', epoch: 'one' }
    const effects = Vue.effectScope()
    let requests = 0,
      valid = true,
      loggedIn = true,
      finish
    const mock = async () => {
      requests++
      if (finish) finish()
      return {}
    }
    const store = effects.run(() =>
      useSessionManagement({
        archived: Vue.ref(false),
        selected: Vue.ref(null),
        lifecycle: { busy: Vue.ref(false) },
        createTargets: Vue.ref([scope]),
        selectedEnvironment: Vue.ref('west'),
        lifecycleCurrent: () => valid,
        identityCurrent: () => loggedIn,
        readDirectories: mock,
        browseDirectories: mock,
        createDirectory: mock,
      }),
    )
    const results = []
    for (const method of ['read', 'browse', 'mkdir']) {
      for (const when of ['before', 'after']) {
        for (const reason of ['identity', 'scope', 'abort']) {
          valid = loggedIn = true
          const before = requests
          const ctl = new AbortController()
          const invalidate = () => {
            if (reason === 'identity') loggedIn = false
            if (reason === 'scope') valid = false
            if (reason === 'abort') ctl.abort()
          }
          finish = when === 'after' ? invalidate : undefined
          if (when === 'before') invalidate()
          const msg = await store.directorySource.value[method](scope, null, ctl.signal).then(
            () => null,
            (e) => e.message,
          )
          results.push([requests - before, msg])
        }
      }
    }
    effects.stop()
    return results
  })
  // CHECK dir-gates
  assert.deepEqual(
    results,
    Array.from({ length: 18 }, (_, i) => [i % 6 >= 3 ? 1 : 0, '连接或登录身份已变化。']),
  )
})

test('transient reads may retry but a mkdir does not', async (t) => {
  const p = await component(t)
  const calls = []
  await p.route('**/targets/west/**', (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname
    const name = path.endsWith('/directory-tree') ? 'tree' : req.method() === 'GET' ? 'recent' : 'mkdir'
    const retried = calls.includes(name)
    calls.push(name)
    return retried
      ? r.fulfill({ json: { targetId: 'west', epoch: 'one', paths: ['/recent'], ...home } })
      : r.abort()
  })
  const result = await p.evaluate(async () => {
    const { ApiV2Adapter } = await import('/src/adapters/apiV2.ts')
    const { bindSessionDevice, bindMutationReadiness } = await import('/src/api.ts')
    bindSessionDevice('fixture')
    bindMutationReadiness(() => true)
    const s = new ApiV2Adapter()
    const scope = { target: 'west', epoch: 'one' },
      signal = AbortSignal.timeout(5000)
    const first = await s.readDirectories(scope, null, signal)
    const second = await s.browseDirectories(scope, { directory: null, cursor: null }, signal)
    const write = await s
      .createDirectory(scope, { name: 'new', parent: 'home' }, signal)
      .catch((e) => e.status)
    return [first.items[0].cwd, second.cwd, write]
  })
  assert.deepEqual(result, ['/recent', '/fixture', 0])
  // CHECK dir-retries
  assert.deepEqual(calls, ['recent', 'recent', 'tree', 'tree', 'mkdir'])
})

test('phone touch opens recents, pages, returns from unavailable SFTP and selects a folder', () =>
  workbench(async ({ page: p, versions, lifecycleWrites }) => {
    let available = false
    await p.route('**/targets/west/directory-tree', (r) => {
      if (!available)
        return r.fulfill({ status: 409, json: { detail: '此设备不支持 SFTP，请使用常用目录。' } })
      return r.fulfill({
        json: {
          targetId: 'west',
          epoch: versions.west.epoch,
          ...(r.request().postDataJSON().directory ? leaf : home),
        },
      })
    })
    await button(p, '新建会话').tap()
    const dialog = p.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
    await field(dialog, '新建会话连接').selectOption('west')
    const dir = button(dialog, '工作目录')
    await dir.tap()
    await button(dialog, '加载更多目录').tap()
    const row = dialog.getByRole('radio', { name: /west-page-two/ })
    await row.tap()
    assert.ok(await row.isChecked())
    const browse = button(dialog, '浏览目录')
    await browse.tap()
    await dialog.getByRole('alert').filter({ hasText: '使用常用目录' }).waitFor()
    assert.ok(await button(dialog, '选择此目录').isDisabled())
    await button(dialog, '返回常用目录').tap()
    await dialog.getByRole('radio', { name: /west-project/ }).waitFor()
    // CHECK dir-fallback
    assert.equal(await field(dialog, '已选工作目录').count(), 0)
    available = true
    await browse.tap()
    await button(dialog, 'child').tap()
    await dialog.getByText('没有子目录。').waitFor()
    await button(dialog, '选择此目录').tap()
    // CHECK dir-touch
    assert.equal(await dir.innerText(), leaf.cwd)
    assert.equal(lifecycleWrites.length, 0)
  }, phone))
