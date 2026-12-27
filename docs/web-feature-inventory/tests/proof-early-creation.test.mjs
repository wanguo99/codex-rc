import { test, assert, button, field } from './harness.mjs'
import { workbench, tick } from './workbench.mjs'

const initial = (p) => p.getByRole('dialog', { name: '新建会话', exact: true })
const model = (p) => field(initial(p), '初始模型')
const choice = (p) => field(initial(p), '新建会话连接')

async function pick(p) {
  await button(initial(p), '工作目录').click()
  await button(p, '加载更多目录').click()
  await p.getByRole('radio', { name: /west-page-two/ }).check()
  await button(p, '选择此目录').click()
  await initial(p).waitFor()
}

test('a confirmed creation starts reading the exact new thread while the directory refresh is still held', () =>
  workbench(
    async (ctx) => {
      const { page: p, sessionRow, lifecycleWrites, commandWrites } = ctx
      await button(p, '新建会话').click()
      await choice(p).selectOption('west')
      await pick(p)
      const gate = Promise.withResolvers()
      const requests = []
      const hold = async (r) => {
        requests.push(new URL(r.request().url()).pathname)
        await gate.promise
        await r.fallback()
      }
      await p.route('**/targets/west/active-threads', hold)
      await p.route('**/targets/west/threads?*', hold)
      try {
        await Promise.all([
          p.waitForResponse('**/targets/west/threads/created-1/transcript?*'),
          p.waitForRequest('**/targets/west/active-threads'),
          button(initial(p), '创建会话').click(),
        ])
        // CHECK proof-early-life-blank
        assert.equal(await sessionRow('空白会话 1').count(), 0)
        assert.equal(await p.evaluate(() => history.state?.codexRcOpenSession?.threadId), 'created-1')
        assert.ok(requests.some((path) => path.endsWith('/west/active-threads')))
        assert.equal(lifecycleWrites.length, 1)
        assert.deepEqual(commandWrites, [])
      } finally {
        gate.resolve()
      }
      await sessionRow('空白会话 1').waitFor()
      await p.locator('.chat-heading').getByText('空白会话 1', { exact: true }).waitFor()
    },
    { holdVersions: () => true },
  ))

test('same target with a replaced epoch clears directory and reasoning choices and reloads models for that epoch', () =>
  workbench(async (ctx) => {
    const { page: p, versions, publish, lifecycleWrites } = ctx
    await button(p, '新建会话').click()
    await choice(p).selectOption('west')
    await model(p).selectOption('fixture-next')
    const effort = field(initial(p), '推理强度')
    await effort.selectOption('high')
    await pick(p)
    assert.ok(await button(initial(p), '创建会话').isEnabled())
    const response = p.waitForResponse((r) => r.url().includes('/west/models?epoch=replaced'), {
      timeout: 14000,
    })
    versions.west = { ...versions.west, epoch: 'replaced', revision: versions.west.revision + 1 }
    publish()
    await response
    await model(p).waitFor()
    // CHECK proof-early-life-epoch
    assert.deepEqual(
      [await choice(p).inputValue(), await model(p).inputValue(), await effort.inputValue()],
      ['west', '', ''],
    )
    assert.ok(await effort.isDisabled())
    assert.ok(await button(initial(p), '创建会话').isDisabled())
    assert.equal((await button(initial(p), '工作目录').textContent()).trim(), '请选择目录')
    assert.equal(lifecycleWrites.length, 0)
  }))

test('management menu names its target, permits selection of the full path and confines long content to the header', () =>
  workbench(
    async (ctx) => {
      const { page: p, open, menu, a } = ctx
      await open()
      await button(p, '当前会话更多操作').click()
      await menu.waitFor()
      await tick(p)
      const heading = menu.locator('.menu-heading')
      const cwd = heading.locator('.menu-session-directory')
      // CHECK proof-early-life-context
      assert.equal(await heading.locator('.menu-session-title').textContent(), a.title)
      assert.equal(await heading.locator('.menu-session-context').textContent(), 'east')
      assert.equal(await cwd.textContent(), a.cwd)
      assert.equal(await cwd.evaluate((el) => getComputedStyle(el).userSelect), 'text')
      assert.ok(
        await heading.evaluate((el) => {
          el.scrollTop = 80
          return el.scrollTop > 0 && el.clientHeight <= 142 && el.scrollWidth === el.clientWidth
        }),
      )
    },
    { holdVersions: () => true },
    (ctx) => {
      ctx.a.cwd = '/fixture/' + 'very-long-segment/'.repeat(50)
    },
  ))
