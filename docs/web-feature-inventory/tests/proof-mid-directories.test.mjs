import { active, assert, button, component, field, test } from './harness.mjs'
import { phone, tick } from './workbench.mjs'

// Keep old results pending so changing the picker can be tested independently of fetch cancellation.
async function picker(t) {
  const p = await component(t, phone)
  await p.evaluate(async () => {
    window.seen = []
    window.pending = []
    const read = (mode, scope, query, signal) =>
      new Promise((resolve, reject) => {
        seen.push([mode, scope.epoch, query])
        pending.push({ resolve, reject, signal })
      })
    await window.mount('WorkspaceDialog.vue', {
      scoped: {
        targets: [{ target: 'fixture', label: '示例', epoch: 'a' }],
        models: async () => ({ available: true, items: [] }),
        pending: () => [],
        read: (...args) => read('recent', ...args),
        browse: (...args) => read('tree', ...args),
      },
    })
  })
  const finish = async (idx, result) => {
    await p.evaluate(([index, page]) => window.pending[index].resolve(page), [idx, result])
    await tick(p)
  }
  const recents = (paths, nextCursor = null) => ({
    items: paths.map((cwd) => ({ cwd, id: cwd })),
    nextCursor,
    complete: !nextCursor,
  })
  const output = field(p, '已选工作目录')
  const dir = button(p, '工作目录')
  const more = button(p, '加载更多目录')
  const confirm = button(p, '选择此目录')
  const browse = button(p, '浏览目录')
  await dir.tap()
  await p.getByText('正在查找常用目录…').waitFor()
  return { p, finish, recents, output, dir, more, confirm, browse }
}

test('phone reopens page one and keeps the confirmed path separate from a tentative second page', async (t) => {
  const { p, finish, recents, output, dir, more, confirm } = await picker(t)
  // CHECK proof-mid-recent-wait
  assert.ok(await confirm.isDisabled())
  await finish(0, recents(['/one'], 'later'))
  const first = p.getByRole('radio', { name: /one/ })
  await first.tap()
  const row = p.locator('.workspace-choice').first()
  // CHECK proof-mid-recent-choice
  assert.equal(await output.innerText(), '/one')
  assert.equal(await row.evaluate((el) => getComputedStyle(el).backgroundColor === 'rgba(0, 0, 0, 0)'), false)
  await more.tap()
  // CHECK proof-mid-recent-more
  assert.ok(await more.isDisabled())
  assert.ok(await confirm.isDisabled())
  await finish(1, recents(['/two']))
  assert.equal(await more.count(), 0)
  assert.deepEqual(await p.locator('.workspace-choice small').allTextContents(), ['/one', '/two'])
  assert.ok(await first.isChecked())
  assert.equal(await output.innerText(), '/one')
  await p.locator('.workspace-choice small').last().tap()
  assert.equal(await output.innerText(), '/two')
  await confirm.tap()
  await p.waitForFunction(() => !history.state?.directoryPicker)
  await active(dir)
  const name = field(p, '会话名（可选）')
  await name.fill('保留名称')
  await dir.tap()
  await finish(2, recents(['/one'], 'later'))
  // CHECK proof-mid-recent-reopen
  assert.deepEqual(await p.evaluate(() => seen), [
    ['recent', 'a', null],
    ['recent', 'a', 'later'],
    ['recent', 'a', null],
  ])
  assert.equal(await output.count(), 0)
  assert.equal(await p.getByRole('radio', { name: /two/ }).count(), 0)
  await first.tap()
  await p.goBack()
  await active(dir)
  // CHECK proof-mid-recent-pop
  assert.equal(await dir.innerText(), '/two')
  assert.equal(await name.inputValue(), '保留名称')
})

test('replacing a directory list suspends selection, dropping an old tree response after reconnect', async (t) => {
  const { p, finish, recents, output, more, confirm, browse } = await picker(t)
  await finish(0, recents([], 'empty-page'))
  // CHECK proof-mid-recent-empty
  assert.equal(await field(p, '查找授权工作目录').count(), 0)
  await p.getByText(/暂无常用目录/).waitFor()
  await more.tap()
  await finish(1, recents(['/chosen']))
  const row = p.getByRole('radio')
  await row.tap()
  await button(p, '刷新目录').tap()
  // CHECK proof-mid-recent-refresh
  assert.ok(await row.isDisabled())
  assert.ok(await confirm.isDisabled())
  assert.equal(await output.count(), 0)
  await finish(2, recents(['/chosen']))
  assert.ok(await row.isChecked())
  assert.ok(await confirm.isEnabled())
  await button(p, '刷新目录').tap()
  await browse.tap()
  await p.getByText('正在读取服务器目录…').waitFor()
  // CHECK proof-mid-recent-abort
  assert.ok(await p.evaluate(() => pending[3].signal.aborted))
  await p.evaluate(() => {
    window.props.scoped.targets[0].epoch = 'b'
  })
  await p.getByText('正在查找常用目录…').waitFor()
  await finish(5, recents(['/renewed']))
  await row.tap()
  await p.evaluate(() => pending[3].reject(new Error('迟到错误')))
  await finish(4, { cwd: '/stale', selectionToken: 'old', breadcrumbs: [], items: [] })
  // CHECK proof-mid-tree-generation
  assert.ok(await p.evaluate(() => pending[4].signal.aborted))
  assert.deepEqual(await p.evaluate(() => seen.slice(-3)), [
    ['recent', 'a', null],
    ['tree', 'a', { directory: null, cursor: null }],
    ['recent', 'b', null],
  ])
  assert.equal(await p.getByRole('alert').count(), 0)
  assert.equal(await output.innerText(), '/renewed')
  assert.equal(await field(p, '当前目录').count(), 0)
})

test('both mobile directory paths are independently readable and a bidirectional leaf uses its opaque token', async (t) => {
  const { p, finish, recents, output, confirm, browse } = await picker(t)
  await finish(0, recents(['/short']))
  await browse.tap()
  await p.getByText('正在读取服务器目录…').waitFor()
  const name = '目录部分'.repeat(36)
  const cwd = '/demo/' + name
  const label = '资料-أمثلة'
  await finish(1, {
    cwd,
    items: [{ name: label, token: 'next' }],
    selectionToken: 'path-token',
    breadcrumbs: [
      { name: 'demo', token: 'parent' },
      { name, token: 'leaf' },
    ],
  })
  const current = field(p, '当前目录')
  const path = button(p.getByRole('navigation', { name: '目录路径' }), name)
  // CHECK proof-mid-path-title
  assert.equal(await path.getAttribute('title'), name)
  for (const indicator of [current, output]) {
    assert.equal(await indicator.innerText(), cwd)
    const scroll = await indicator.evaluate((el) => {
      const visible =
        el.scrollHeight > el.clientHeight && el.clientHeight > 0 && el.scrollWidth <= el.clientWidth + 1
      el.scrollTop = el.scrollHeight
      return visible && el.scrollTop > 0
    })
    // CHECK proof-mid-path-scroll
    assert.ok(scroll)
  }
  const entry = button(p, label)
  assert.equal(await entry.locator('bdi').textContent(), label)
  await entry.tap()
  // CHECK proof-mid-tree-token
  assert.deepEqual(await p.evaluate(() => seen.at(-1)), ['tree', 'a', { directory: 'next', cursor: null }])
  assert.equal(await output.count(), 0)
  assert.ok(await confirm.isDisabled())
  await finish(2, {
    cwd: cwd + '/' + label,
    items: [],
    breadcrumbs: [{ name: label, token: 'next' }],
    selectionToken: 'chosen',
  })
  assert.equal(await output.innerText(), cwd + '/' + label)
  assert.ok(await confirm.isEnabled())
})
