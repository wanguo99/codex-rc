import { test, assert, button, field, active } from './harness.mjs'
import { workbench, tick, gone } from './workbench.mjs'

const fixed = { holdVersions: () => true }
const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const create = (p) => button(p, '新建会话')
const picker = (p) => dialog(p, '新建会话')
const target = (p) => field(picker(p), '新建会话连接')
const chooseModel = (p) => field(picker(p), '初始模型')
const rows = (p) => button(p, /加载更多会话/)
const directory = async (p) => {
  await button(picker(p), '工作目录').click()
  const select = dialog(p, '选择工作目录')
  await button(select, '加载更多目录').click()
  await select.getByRole('radio', { name: /west-page-two/ }).check()
  await button(select, '选择此目录').click()
  await picker(p).waitFor()
}

test('target filtering precedes the open conversation, nonmatching backdrop releases are ignored and the close button restores focus', () =>
  workbench(async (ctx) => {
    const { page: p, open, deviceFilter, lifecycleWrites } = ctx
    await open('项目 A')
    await deviceFilter.selectOption('west')
    await create(p).click()
    await chooseModel(p).waitFor()
    // CHECK proof-early-life-priority
    assert.equal(await target(p).inputValue(), 'west')
    assert.deepEqual(
      await target(p)
        .locator('option')
        .evaluateAll((list) => list.map((el) => el.value)),
      ['', 'east', 'west'],
    )
    const name = field(picker(p), '会话名（可选）')
    await name.fill('保留的会话名称')
    const box = await name.boundingBox()
    await p.mouse.move(box.x + 18, box.y + 12)
    await p.mouse.down()
    await p.mouse.move(2, 2, { steps: 4 })
    await p.mouse.up()
    // CHECK proof-early-life-scrim
    assert.equal(await name.inputValue(), '保留的会话名称')
    await button(picker(p), '关闭新建会话').click()
    await gone(picker(p))
    // CHECK proof-early-life-close
    await active(create(p))
    await create(p).click()
    assert.equal(await name.inputValue(), '')
    await name.press('Escape')
    await active(create(p))
    assert.deepEqual(lifecycleWrites, [])
  }, fixed))

test('online and authorized targets still need a ready catalogue', () =>
  workbench(
    async ({ page: p }) => {
      await p.getByText('west · 会话暂不可用', { exact: true }).waitFor()
      await create(p).click()
      // CHECK proof-early-life-candidates
      assert.deepEqual(
        await target(p)
          .locator('option')
          .evaluateAll((nodes) => nodes.map((n) => n.value)),
        ['', 'east'],
      )
      assert.equal(await target(p).inputValue(), 'east')
    },
    fixed,
    async ({ page: p }) => {
      for (const path of ['active-threads', 'threads?*'])
        await p.route('**/targets/west/' + path, (r) =>
          r.fulfill({ status: 409, json: { detail: 'fixture' } }),
        )
    },
    { expectedRows: 2 },
  ))

test('late model data is ignored after switching devices, even when the chosen folder has already changed', () =>
  workbench(async ({ page: p }) => {
    await p.evaluate(() => {
      const base = window.fetch.bind(window)
      window.fetch = (path, init) => {
        if (String(path).includes('/west/models?'))
          return new Promise((resolve) => {
            window.modelHold = {
              signal: init.signal,
              release: () => resolve(Response.json({ available: true, items: [{ model: 'late' }] })),
            }
          })
        return base(path, init)
      }
    })
    await create(p).click()
    await target(p).selectOption('west')
    await picker(p).getByText('正在读取可用模型…', { exact: true }).waitFor()
    await directory(p)
    assert.ok(await button(picker(p), '创建会话').isEnabled())
    await target(p).selectOption('east')
    await chooseModel(p).waitFor()
    await p.evaluate(() => window.modelHold.release())
    await tick(p)
    // CHECK proof-early-life-model-scope
    assert.equal(await p.evaluate(() => window.modelHold.signal.aborted), true)
    assert.equal(await chooseModel(p).locator('option[value=late]').count(), 0)
    assert.ok(await button(picker(p), '创建会话').isDisabled())
    assert.match(await button(picker(p), '工作目录').textContent(), /请选择目录/)
    assert.match(await chooseModel(p).textContent(), /合成模型/)
    await chooseModel(p).selectOption('fixture-next')
    // CHECK proof-early-life-model-note
    await picker(p).getByText('创建后应用于此会话的后续轮次，权限保持不变。').waitFor()
    await target(p).selectOption('')
    await picker(p).getByText('请选择连接。', { exact: true }).waitFor()
    assert.equal(await chooseModel(p).count(), 0)
  }, fixed))

test('creation model read uses a 15s deadline and only an explicit retry starts a second read', () =>
  workbench(async ({ page: p }) => {
    await p.evaluate(() => {
      const timeout = AbortSignal.timeout
      AbortSignal.timeout = (ms) => {
        if (ms !== 15000) return timeout.call(AbortSignal, ms)
        window.candidateDeadline = new AbortController()
        return window.candidateDeadline.signal
      }
      const base = window.fetch.bind(window)
      window.modelReads = 0
      window.fetch = (path, init) => {
        if (String(path).includes('/east/models?') && ++window.modelReads === 1)
          return new Promise((resolve, reject) => {
            init.signal.addEventListener('abort', () => reject(init.signal.reason))
          })
        return base(path, init)
      }
    })
    await create(p).click()
    await target(p).selectOption('east')
    await p.waitForFunction(() => window.modelReads === 1)
    await p.evaluate(() => window.candidateDeadline.abort(new DOMException('fixture', 'TimeoutError')))
    await picker(p)
      .getByText(/模型列表不可用，将沿用设备默认设置/)
      .waitFor()
    // CHECK proof-early-life-model-timeout
    assert.equal(await p.evaluate(() => window.modelReads), 1)
    await button(picker(p), '重试').click()
    await chooseModel(p).waitFor()
    // CHECK proof-early-life-model-retry
    assert.equal(await p.evaluate(() => window.modelReads), 2)
  }, fixed))

test('creation in flight blocks double submission, close and Esc, then preserves all choices on an explicit rejection', () =>
  workbench(async ({ page: p, commandWrites }) => {
    const gate = Promise.withResolvers(),
      posts = []
    await p.route('**/targets/west/threads', async (r) => {
      if (r.request().method() !== 'POST') return r.fallback()
      const body = r.request().postDataJSON()
      posts.push(body)
      await gate.promise
      await r.fulfill({
        json: {
          action: 'create',
          targetId: 'west',
          threadId: null,
          operationId: body.operationId,
          state: 'rejected',
          reviewed: false,
        },
      })
    })
    await create(p).click()
    const d = picker(p)
    await target(p).selectOption('west')
    await chooseModel(p).selectOption('fixture-next')
    const effort = field(d, '推理强度')
    await effort.selectOption('high')
    const name = field(d, '会话名（可选）')
    await name.fill('保留名称')
    await directory(p)
    try {
      await Promise.all([
        p.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/west/threads')),
        button(d, '创建会话').click(),
      ])
      const pending = button(d, '创建中…')
      await pending.evaluate((el) => el.click())
      await p.keyboard.press('Escape')
      // CHECK proof-early-life-create-lock
      assert.ok(await pending.isDisabled())
      assert.ok(await button(d, '关闭新建会话').isDisabled())
      assert.ok(await button(d, '核对新建操作').isDisabled())
      assert.equal(posts.length, 1)
    } finally {
      gate.resolve()
    }
    await d
      .getByRole('alert')
      .filter({ hasText: /后台未执行/ })
      .waitFor()
    // CHECK proof-early-life-create-kept
    assert.deepEqual(
      await Promise.all([
        target(p).inputValue(),
        name.inputValue(),
        chooseModel(p).inputValue(),
        effort.inputValue(),
      ]),
      ['west', '保留名称', 'fixture-next', 'high'],
    )
    assert.match(await button(d, '工作目录').textContent(), /west-page-two/)
    assert.equal(await button(d, '创建会话').isEnabled(), true)
    assert.deepEqual(commandWrites, [])
  }, fixed))

test('recovering a nonloaded result clears the search and opens the exact original identifier without a new command', () =>
  workbench(async (ctx) => {
    const { page: p, sessionRow, statusFilter, commandWrites, lifecycleWrites } = ctx
    await statusFilter.selectOption('unloaded')
    await button(p, '搜索会话').click()
    const query = p.getByRole('textbox', { name: '搜索会话', exact: true })
    await query.fill('历史')
    await Promise.all([
      p.waitForRequest((r) => new URL(r.url()).searchParams.get('search') === '历史'),
      query.press('Enter'),
    ])
    await rows(p).click()
    await sessionRow('历史项目').locator('.thread-row').click()
    await button(p, '恢复会话').click()
    await button(p, '恢复会话').waitFor({ state: 'hidden' })
    await p.locator('.chat-heading').getByText('历史项目', { exact: true }).waitFor()
    // CHECK proof-early-life-resume-search
    assert.equal(await query.inputValue(), '')
    assert.equal(await field(p, '筛选类型').inputValue(), 'device')
    assert.equal(lifecycleWrites.length, 1)
    assert.ok(lifecycleWrites[0].path.endsWith('/west/threads/older-id/resume'))
    assert.deepEqual(commandWrites, [])
  }, fixed))

test('an unconfirmed manual attachment blocks duplicate actions while the receipt is pending, then errors stay on their own row', () =>
  workbench(
    async (ctx) => {
      const { page: p, sessionRow, commandWrites } = ctx
      const gate = Promise.withResolvers()
      let attempts = 0
      const path = '**/threads/auxiliary-id/resume'
      await p.route(path, async (r) => {
        const request = r.request().postDataJSON()
        attempts++
        await gate.promise
        await r.fulfill({
          json: {
            targetId: 'east',
            threadId: 'auxiliary-id',
            operationId: request.operationId,
            action: 'resume',
            state: 'rejected',
            reviewed: false,
          },
        })
      })
      await sessionRow('辅助项目').locator('.thread-row').click()
      const attach = button(p, '接入会话')
      try {
        await Promise.all([p.waitForRequest(path), attach.click()])
        await p
          .getByText(/正在等待操作回执/)
          .first()
          .waitFor()
        // CHECK proof-early-life-attach-lock
        assert.ok(await button(p, '核对恢复操作').isDisabled())
        assert.ok(await attach.isDisabled())
      } finally {
        gate.resolve()
      }
      const error = p.locator('.reader-lifecycle [role=alert]')
      await error.waitFor()
      assert.match(await error.textContent(), /后台未执行/)
      await sessionRow('项目 A').locator('.thread-row').click()
      await p.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
      // CHECK proof-early-life-attach-error
      assert.equal(await error.count(), 0)
      assert.equal(attempts, 1)
      assert.deepEqual(commandWrites, [])
    },
    fixed,
    (ctx) => {
      ctx.a2.attached = ctx.a2.canSend = false
    },
  ))
