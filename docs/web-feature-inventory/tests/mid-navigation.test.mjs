import { active, assert, button, component, field, test } from './harness.mjs'
import { gone, phone, workbench } from './workbench.mjs'

test('W12 会话内查找和详情从同一菜单以键盘激活，退出后焦点回到菜单按钮', () =>
  workbench(async ({ page: p, open }) => {
    await open()
    const origin = button(p, '当前会话更多操作')
    const menu = p.getByRole('dialog', { name: '会话管理' })
    const search = field(p, '查找已加载消息')
    for (const key of ['Enter', 'Space']) {
      await origin.click()
      await button(menu, '展开全部操作').click()
      await button(menu, '查找消息').press(key)
      await gone(menu)
      // CHECK mid-nav-search
      await active(search)
      await search.press('Escape')
      await gone(search)
      await active(origin)
    }
    await origin.click()
    await button(menu, '展开全部操作').click()
    await button(menu, '会话详情').press('Space')
    await gone(menu)
    const close = button(p, '关闭会话详情')
    // CHECK mid-nav-details
    await active(close)
    await close.press('Escape')
    await gone(close)
    await active(origin)
  }))

async function browser(t) {
  const p = await component(t, phone)
  await p.evaluate(async () => {
    const node = (name) => ({ name, token: 'path-' + name })
    window.reads = []
    window.writes = []
    const read = async (_scope, { directory, cursor }) => {
      reads.push([directory, cursor])
      const name = directory?.slice(5) ?? '默认'
      if (name === '缺失') throw Error('模拟读取失败')
      if (name === '等待')
        await new Promise((resolve) => {
          window.release = resolve
        })
      return {
        cwd: '/' + name,
        selectionToken: 'choice-' + name,
        breadcrumbs: ['起点', '中间', name].map(node),
        items: ['缺失', '替代', '等待', '.点目录'].map(node),
        nextCursor: 'page-2',
      }
    }
    const mkdir = async (_scope, op) => {
      writes.push(op)
      throw Error('合成回执缺失')
    }
    await window.mount(
      'workspace/DirectoryBrowser.vue',
      { scope: { target: 'east', epoch: 'epoch' }, busy: false, read, mkdir },
      {},
      ['select', 'creating'],
    )
  })
  await button(p, '缺失').waitFor()
  return p
}

test('W11 导航失败后可以改走原列表、面包屑、上级或主目录，不重试失败路径', async (t) => {
  const p = await browser(t)
  for (const [name, target] of [
    ['替代', '替代'],
    ['起点', '起点'],
    ['返回上级目录', '中间'],
    ['主目录', null],
    ['默认', '默认'],
  ]) {
    await button(p, '缺失').tap()
    await p.getByText('模拟读取失败').waitFor()
    // CHECK mid-nav-failed
    assert.deepEqual(await p.evaluate(() => calls.at(-1)), ['select', null])
    assert.ok(await button(p, '新建目录').isDisabled())
    assert.equal(await button(p, '加载更多目录').count(), 0)
    assert.ok(await button(p, '重试').isEnabled())
    await button(p, name).tap()
    await gone(button(p, '重试'))
    const current = target ?? '默认'
    // CHECK mid-nav-other
    assert.deepEqual(await p.evaluate(() => [reads.at(-1), calls.at(-1)]), [
      [target ? 'path-' + target : null, null],
      ['select', { directoryId: '/' + current, directoryToken: 'choice-' + current }],
    ])
    assert.ok(await button(p, '新建目录').isEnabled())
  }
  assert.equal(await p.evaluate(() => reads.length), 11)
})

test('W11 目录读取中可以改变隐藏目录过滤，过渡页和下一页均生效', async (t) => {
  const p = await browser(t)
  await button(p, '等待').tap()
  await p.getByText('正在读取服务器目录…').waitFor()
  const hidden = field(p, '显示隐藏目录')
  await hidden.check()
  // CHECK mid-nav-filter
  assert.ok(await button(p, '.点目录').isDisabled())
  assert.deepEqual(await p.evaluate(() => reads), [
    [null, null],
    ['path-等待', null],
  ])
  await p.evaluate(() => release())
  await p.getByText('/等待', { exact: true }).waitFor()
  assert.ok(await button(p, '.点目录').isEnabled())
  assert.equal(await p.evaluate(() => reads.length), 2)
})

test('W11 不确定的创建结果在改选路径后继续提示，重新开启命名表单才清空', async (t) => {
  const p = await browser(t)
  await button(p, '新建目录').tap()
  await field(p, '目录名称').fill('新目录')
  await button(p, '创建').tap()
  const warning = p.getByText('创建结果未确认，请核对父目录，勿重复创建。')
  await warning.waitFor()
  await button(p, '替代').tap()
  await p.getByText('/替代', { exact: true }).waitFor()
  // CHECK mid-nav-uncertain
  assert.ok(await warning.isVisible())
  assert.deepEqual(await p.evaluate(() => [writes, reads.map((x) => x[0])]), [
    [{ parent: 'path-默认', name: '新目录' }],
    [null, 'path-默认', 'path-替代'],
  ])
  await button(p, '新建目录').tap()
  await gone(warning)
  assert.equal(await field(p, '目录名称').inputValue(), '')
})
