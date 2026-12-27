import { active, assert, button, component, emitted, fromProject, patch, test } from './harness.mjs'
import { tick, workbench } from './workbench.mjs'

const q = (id = 'alpha') => ({
  id,
  header: '题目' + id,
  question: '请回答' + id,
  isOther: true,
  options: [{ label: '默认' }],
})
const batch = {
  key: 'batch',
  method: 'item/tool/requestUserInput',
  title: '模拟问题',
  options: [],
  submitted: false,
  contextVersion: 'a'.repeat(64),
  questions: [q(), q('beta')],
}
const question = (id = 'alpha', other = {}) => ({
  ...batch,
  method: 'agentMessage/asyncQuestion',
  key: id,
  blocking: false,
  questions: [q(id)],
  dismissVersion: 'b'.repeat(64),
  ...other,
})
const approval = {
  ...batch,
  method: 'item/commandExecution/requestApproval',
  questions: undefined,
  key: 'confirm',
  title: '模拟审批',
  options: ['accept', 'decline'],
  approvalKind: 'command',
}
const activate = (el, how) => (how === 'click' ? el.click() : el.press(how))
const keys = ['click', 'Enter', 'Space']
const input = (p) => p.getByPlaceholder('输入其他操作或答案')
const open = (p) => p.locator('.interaction-banner-main')
const panel = (p) => p.locator('.interaction-dock')
const stack = (p) => p.locator('.interaction-window-stack')
const previews = (p) => p.locator('.interaction-stack-preview')
const answers = (p) => p.evaluate(() => window.sends)
const calls = (p) => p.evaluate(() => window.calls.map((row) => row[0]))

async function setup(p, inline, pending = [question()], config = {}) {
  await p.evaluate(
    async ({ inline, pending, config }) => {
      const { reactive } = window.Vue
      const { ApiError } = await import('/src/api.ts')
      const { InteractionChanged } = await import('/src/interactionWindows.ts')
      const source = {
        scope: { target: 'east', epoch: 'e1', threadId: 'test' },
        title: '示例',
        environment: '测试设备',
        keys: pending.map((req) => req.key),
        revision: 1,
      }
      const drafts = new Map(
        pending.map((req) => [req.key, reactive({ values: {}, candidates: {}, reusable: config.reusable })]),
      )
      window.fixture = reactive({
        pending,
        status: 'ready',
        automatic: true,
        notify: true,
        reads: 0,
        previews: 0,
        permitted: true,
        messagePermitted: true,
        complete: true,
        blocked: false,
        states: {},
        ...config,
      })
      const data = window.fixture
      window.sends = []
      window.drafts = drafts
      window.signals = []
      window.unlock = []
      const read = async (_, signal, current) => {
        data.reads++
        window.signals.push(signal)
        if (data.pause) await new Promise((done) => window.unlock.push(done))
        if (data.fail) throw new ApiError('模拟读取失败', data.fail)
        const { pending, permitted, messagePermitted, complete, blocked } = data
        return {
          pending: JSON.parse(JSON.stringify(pending)),
          drafts,
          needsAttention: !!pending.length || !!data.attention,
          permitted,
          messagePermitted,
          complete,
          blocked,
        }
      }
      const respond = async (scope, item, value, current) => {
        window.sends.push([item.key, value, current()])
        if (data.delay) await new Promise((done) => window.unlock.push(done))
        if (data.changed) throw new InteractionChanged()
        if (data.reject) throw Error('模拟提交失败')
        if (data.confirm) data.states[item.key] = 'confirmed'
        return { state: data.outcome || 'confirmed' }
      }
      const props = {
        ref: (el) => (window.host = el),
        busy: false,
        read,
        respond,
        responseState: (_, id) => data.states[id],
      }
      const dock = {
        sources: [source],
        automatic: () => data.automatic,
        canNotify: () => data.notify,
        status: () => data.status,
        previewQueued: () => {
          data.previews++
          return () => data.previews--
        },
      }
      const center = {
        scope: source.scope,
        title: source.title,
        environment: source.environment,
        revision: source.revision,
        pendingKeys: source.keys,
        hiddenKeys: [],
        complete: true,
        connected: true,
      }
      const app = document.getElementById('app')
      app.className = inline ? 'reader-inline-interaction' : 'workspace'
      app.style.cssText = 'display:block;width:100vw;height:100vh'
      await window.mount(
        inline ? 'workspace/InteractionCenter.vue' : 'InteractionDock.vue',
        { ...props, ...(inline ? center : dock) },
        {},
        ['close', 'denied', 'resolved'],
      )
    },
    { inline, pending, config },
  )
  await tick(p)
}

const change = (p, config, refresh = false) =>
  p.evaluate(
    ({ config, refresh }) => {
      Object.assign(window.fixture, config)
      if (refresh) document.dispatchEvent(new Event('visibilitychange'))
    },
    { config, refresh },
  )
async function index(p, pending) {
  await p.evaluate((pending) => {
    const keys = pending.map((req) => req.key)
    window.fixture.pending = pending
    const props = window.props
    if (props.sources)
      props.sources = [{ ...props.sources[0], keys, revision: props.sources[0].revision + 1 }]
    else props.pendingKeys = keys
  }, pending)
  await tick(p)
}

for (const mode of ['dock', 'expanded', 'inline']) {
  const inline = mode === 'inline'
  test('close only the local prompt, including Escape, in ' + mode, async (t) => {
    const p = await component(t)
    for (const async of [false, true]) {
      for (const how of [...keys, 'Escape']) {
        await setup(p, inline, [async ? question() : approval])
        if (mode === 'expanded') await open(p).click()
        const close = button(p, async ? '收起异步提问' : '关闭待处理交互')
        assert.match(await close.getAttribute('title'), /保留待处理标记/)
        await activate(close, how)
        // CHECK decisions-close
        assert.deepEqual(await answers(p), [])
        if (inline) {
          const event = await emitted(p)
          assert.equal(event[0][0], 'close')
          assert.equal(event[0][1], how === 'Escape' ? undefined : async ? 'alpha' : 'confirm')
        } else {
          assert.equal(await panel(p).count(), 0)
          assert.deepEqual(await calls(p), [])
        }
      }
    }
  })

  test('dismiss only a signed async question, no answer sent, ' + mode, async (t) => {
    const p = await component(t, { hasTouch: true, viewport: { width: 420, height: 700 } })
    for (const how of [...keys, 'tap']) {
      await setup(p, inline, [question('alpha', { responseDisabled: true }), approval])
      if (mode === 'expanded') await open(p).click()
      const close = button(p, '关闭异步提问')
      assert.equal(await close.getAttribute('title'), '关闭本题，不发送答复')
      const ignored = await close.evaluate((el) =>
        [{ isComposing: true }, { repeat: true }].map((props) => {
          const event = new KeyboardEvent('keydown', {
            key: 'Enter',
            bubbles: true,
            cancelable: true,
            ...props,
          })
          el.dispatchEvent(event)
          return event.defaultPrevented
        }),
      )
      // CHECK decisions-dismiss-guard
      assert.deepEqual(ignored, [true, true])
      await close.dispatchEvent('click', { detail: 2 })
      assert.deepEqual(await answers(p), [])
      if (how === 'tap') await close.tap()
      else await activate(close, how)
      // CHECK decisions-dismiss
      assert.deepEqual(await answers(p), [['alpha', { dismiss: true }, true]])
      assert.equal(await p.evaluate(() => window.fixture.previews), 0)
    }
    for (const props of [
      { dismissVersion: 'c'.repeat(63) },
      { blocking: true },
      { questions: batch.questions },
    ]) {
      await setup(p, inline, [question('alpha', props)])
      if (mode === 'expanded') await open(p).click()
      assert.equal(await button(p, '关闭异步提问').count(), 0)
    }
    await setup(p, inline, [question('alpha', { contextVersion: undefined })])
    if (mode === 'expanded') await open(p).click()
    // CHECK decisions-dismiss-only
    assert.ok(await button(p, '关闭异步提问').isEnabled())
    if (mode !== 'dock') assert.ok(await input(p).isDisabled())
    await button(p, '关闭异步提问').click()
    assert.deepEqual(await answers(p), [['alpha', { dismiss: true }, true]])
    for (const config of [
      { messagePermitted: false },
      { permitted: false },
      { blocked: true },
      { states: { alpha: 'unknown' } },
    ]) {
      await setup(p, inline, [question()], config)
      if (mode === 'expanded') await open(p).click()
      // CHECK decisions-dismiss-denied
      assert.ok(await button(p, '关闭异步提问').isDisabled())
      assert.ok(await button(p, '收起异步提问').isEnabled())
    }
    await setup(p, inline, [question('alpha', { submitted: true })])
    if (mode === 'expanded') await open(p).click()
    assert.ok(await button(p, '关闭异步提问').isDisabled())
  })
}

for (const inline of [false, true]) {
  test('advance, edit and complete every question in ' + (inline ? 'inline' : 'dock'), async (t) => {
    const p = await component(t)
    const row = (i) => p.locator('.request-card').filter({ hasText: batch.questions[i].question })
    async function show(i) {
      if (!inline) await open(p).click()
      await row(i).waitFor()
      return row(i)
    }
    for (const how of [...keys, 'input']) {
      await setup(p, inline, [batch], { reusable: { alpha: '之前', beta: '其他' } })
      const first = await show(0)
      assert.match(await first.innerText(), /1\/2/)
      if (how === 'input') {
        await input(first).fill('第一次')
        await input(first).press('Enter')
      } else {
        await activate(button(first, '找回之前的答案'), how)
        // CHECK decisions-reusable
        assert.equal(await input(first).inputValue(), '之前')
        assert.deepEqual(await answers(p), [])
        await activate(first.locator('.option'), how)
        assert.equal(await input(first).inputValue(), '默认')
        assert.deepEqual(await answers(p), [])
        await activate(button(first, '确认本题'), how)
      }
      const second = await show(1)
      assert.match(await second.innerText(), /已确认 1\/2/)
      assert.ok(await button(second, '提交全部答案').isDisabled())
      assert.deepEqual(await answers(p), [])
      if (how !== 'input') {
        await activate(button(second, '修改已确认答案'), how)
        // CHECK decisions-edit-batch
        assert.match(await second.innerText(), /已确认 0\/2/)
        if (!inline) await previews(p).first().click()
        await show(0)
        assert.equal(await input(first).inputValue(), '默认')
        await activate(button(first, '确认本题'), how)
        await show(1)
      }
      await input(second).fill('第二次')
      if (how === 'input') await input(second).press('Enter')
      else await activate(button(second, '提交全部答案'), how)
      // CHECK decisions-batch-keys
      assert.deepEqual(await answers(p), [
        ['batch', { answers: { alpha: [how === 'input' ? '第一次' : '默认'], beta: ['第二次'] } }, true],
      ])
    }
  })

  test(
    'closing one unconfirmed field cannot drop a required answer in ' + (inline ? 'inline' : 'dock'),
    async (t) => {
      const p = await component(t)
      for (const how of keys) {
        await setup(p, inline, [batch])
        if (!inline) await open(p).click()
        await activate(button(p, '关闭待处理交互').first(), how)
        if (!inline) await open(p).click()
        assert.equal(await input(p).count(), 1)
        assert.deepEqual(await calls(p), [])
        await input(p).fill('第二题')
        await button(p, '确认本题').click()
        if (!inline) await open(p).click()
        // CHECK decisions-missing-field
        assert.match(await p.locator('.question').innerText(), /请回答alpha/)
        assert.ok(await button(p, '提交全部答案').isDisabled())
        assert.deepEqual(await answers(p), [])
        await activate(button(p, '关闭待处理交互'), how)
        if (inline) assert.deepEqual(await emitted(p), [['close', 'batch']])
        else assert.equal(await stack(p).count(), 0)
      }
    },
  )
}

const waitRead = (p, count) => p.waitForFunction((count) => window.fixture.reads === count, count)
const visibility = (p, value = 'visible') =>
  p.evaluate((value) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value })
    document.dispatchEvent(new Event('visibilitychange'))
  }, value)
const release = (p) => p.evaluate(() => window.unlock.shift()?.())

test('stack previews, keyboard activation and actual focus after local closure', async (t) => {
  const p = await component(t)
  await p.evaluate(() =>
    document.body.insertAdjacentHTML(
      'beforeend',
      '<button id="origin">发起</button><button id="other">目标</button>',
    ),
  )
  const origin = p.locator('#origin')
  const items = ['A', 'B', 'C', 'D', 'E'].map((id) => question(id))
  for (const pos of [0, 1]) {
    for (const how of keys) {
      await setup(p, false, items)
      assert.equal(await previews(p).count(), 2)
      // CHECK decisions-order-stack
      assert.match(await previews(p).nth(1).innerText(), /另有 2 项/)
      assert.match(await previews(p).nth(pos).getAttribute('aria-label'), /示例 · 测试设备/)
      await origin.focus()
      await open(p).focus()
      await activate(previews(p).nth(pos), how)
      // CHECK decisions-reorder-stack
      await active(panel(p))
      assert.match(await panel(p).innerText(), new RegExp('请回答' + items[pos + 1].key))
      await p.keyboard.press('Escape')
      await tick(p)
      // CHECK decisions-escape-blur
      assert.equal(await p.evaluate(() => document.activeElement.tagName), 'BODY')
      assert.match(await panel(p).innerText(), /请回答A/)
      for (let i = 0; i < 4; i++) await open(p).press('Escape')
      assert.equal(await stack(p).count(), 0)
      // CHECK decisions-origin
      assert.deepEqual(await answers(p), [])
      await p.evaluate(() => window.host.open(window.props.sources[0], document.querySelector('#origin')))
      await active(open(p))
      assert.equal(await previews(p).count(), 2)
      assert.ok(
        await p.evaluate(() => {
          window.props.layoutKey = 'rotated'
          return window.host.dismissFront()
        }),
      )
      await active(panel(p))
      assert.match(await panel(p).innerText(), /请回答B/)
      await p.evaluate(() => {
        window.props.sources = []
        window.host.clear()
      })
      assert.equal(await stack(p).count(), 0)
      await origin.focus()
      assert.equal(await p.evaluate(() => window.host.dismissFront()), false)
    }
  }
})

test('status labels, placeholders, asynchronous manual load without taking focus back, no transient automatic banner', async (t) => {
  const p = await component(t)
  const next = [question('unknown'), question('await')]
  await setup(p, false, [question(), ...next], { states: { unknown: 'unknown', await: 'submitting' } })
  // CHECK decisions-preview-state
  assert.match(await previews(p).first().innerText(), /结果待核对/)
  assert.match(await previews(p).last().innerText(), /已提交，等待确认/)
  await previews(p).first().click()
  assert.match(await panel(p).innerText(), /请勿重复提交/)
  await open(p).click()
  assert.ok(await input(p).isDisabled())
  await setup(p, false, [question()], { pause: true })
  await waitRead(p, 1)
  assert.equal(await stack(p).count(), 0)
  await p.evaluate(() => {
    document.body.insertAdjacentHTML('beforeend', '<button id="origin">发起</button><input id="destination">')
    document.querySelector('#origin').focus()
    window.host.open(window.props.sources[0])
  })
  // CHECK decisions-manual-focus
  await active(open(p))
  assert.match(await panel(p).innerText(), /正在核对请求/)
  const destination = p.locator('#destination')
  await destination.focus()
  await release(p)
  await button(p, '输入').waitFor()
  await active(destination)
  await setup(p, false, [question()], { pause: true })
  await p.evaluate(() => window.host.open(window.props.sources[0]))
  await button(p, '关闭待处理交互').click()
  await release(p)
  await tick(p)
  // CHECK decisions-placeholder-close
  assert.equal(await stack(p).count(), 0)
  await setup(p, false, [question()], { pause: true })
  await p.evaluate(() => window.host.open(window.props.sources[0]))
  await change(p, { pending: [], attention: true, pause: false })
  await release(p)
  await open(p).click()
  // CHECK decisions-empty-dock
  assert.match(await panel(p).innerText(), /后台尚未提供可响应请求/)
})

test('dock delivery queue: explicit choice, preview, cancellation, dismissal, deferred retry and mode changes', async (t) => {
  const p = await component(t)
  const deferred = question('alpha', { responseDisabled: true })
  const cancel = button(p, '取消排队')
  const count = () => p.evaluate(() => window.fixture.previews)
  for (const how of keys) {
    await setup(p, false, [deferred, approval])
    await open(p).click()
    await activate(p.locator('.option'), how)
    assert.equal(await count(), 0)
    assert.deepEqual(await answers(p), [])
    await activate(button(p, '排队提交'), how)
    // CHECK decisions-queue
    assert.equal(await count(), 1)
    assert.match(await stack(p).innerText(), /答案将在会话可接收时发送/)
    assert.match(await panel(p).innerText(), /同意本次/)
    await activate(cancel, how)
    // CHECK decisions-cancel-queue
    assert.equal(await count(), 0)
    assert.equal(await cancel.count(), 0)
    assert.deepEqual(await answers(p), [])
    await previews(p).first().click()
    await open(p).click()
    assert.equal(await input(p).inputValue(), '默认')
    await input(p).fill('保留答案')
    await input(p).press('Enter')
    assert.equal(await count(), 1)
    await change(p, { notify: false, automatic: false })
    await tick(p)
    assert.equal(await stack(p).count(), 0)
    await patch(p, { busy: true })
    await index(p, [question('alpha', { dismissVersion: 'd'.repeat(64) })])
    assert.equal(await count(), 1)
    assert.deepEqual(await answers(p), [])
    await patch(p, { busy: false })
    await tick(p)
    // CHECK decisions-unblock
    assert.deepEqual(await answers(p), [['alpha', { answers: { alpha: ['保留答案'] } }, true]])
    assert.equal(await count(), 0)
  }
  await setup(p, false, [deferred])
  await open(p).click()
  assert.ok(await input(p).isDisabled())
  assert.equal(await button(p, '排队提交').count(), 0)
  await setup(p, true, [deferred, approval])
  // CHECK decisions-no-inline-queue
  assert.ok(await input(p).isDisabled())
  assert.equal(await button(p, '排队提交').count(), 0)
  assert.ok(await button(p, '关闭异步提问').isEnabled())
})

test('queued answers are not sent after edits, supersession, lost scope, logout or explicit reset', async (t) => {
  const p = await component(t)
  for (const why of ['context', 'revision', 'unavailable', 'gone', 'done', 'clear', 'removed', 'unmount']) {
    await setup(p, false, [question('alpha', { responseDisabled: true }), approval])
    await open(p).click()
    await input(p).fill('排队中的文本')
    await input(p).press('Enter')
    assert.equal(await p.evaluate(() => window.fixture.previews), 1)
    if (why === 'unavailable') {
      await change(p, { status: 'waiting' })
      await change(p, { status: 'ready' })
      await previews(p).first().click()
      // CHECK decisions-queue-disconnected
      assert.match(await panel(p).innerText(), /连接或登录状态已变化/)
      await open(p).click()
      assert.equal(await input(p).inputValue(), '排队中的文本')
    } else if (why === 'context' || why === 'revision') {
      await index(p, [
        question('alpha', why === 'context' ? { contextVersion: 'd'.repeat(64) } : { title: '不同的问题' }),
      ])
      await open(p).click()
      // CHECK decisions-queue-changed
      assert.match(await panel(p).innerText(), /排队答案未发送/)
    } else if (why === 'removed') {
      await index(p, [approval])
    } else if (why === 'clear')
      await p.evaluate(() => {
        window.props.sources = []
        window.host.clear()
      })
    else if (why === 'unmount') await p.evaluate(() => window.mountedApp.unmount())
    else {
      await change(p, { status: why })
      assert.deepEqual(await calls(p), why === 'done' ? ['resolved'] : [])
    }
    // CHECK decisions-queue-abort
    assert.equal(await p.evaluate(() => window.fixture.previews), 0, why)
    assert.deepEqual(await answers(p), [])
  }
})

test('bundled workspace: Esc dismisses one question and a later transcript tap hides the next without answering', () =>
  workbench(async (ctx) => {
    const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
    const { page: p, open: select, chat, sessionRow, windowWrites } = ctx
    await select()
    const message = chat.getByText('项目 A 最近消息', { exact: true })
    await message.waitFor()
    presentQuestions(ctx, [q(), q('beta')], false, true)
    await previews(p).first().click()
    await active(panel(p))
    await p.keyboard.press('Escape')
    await tick(p)
    // CHECK decisions-bundle-blur
    assert.equal(await p.evaluate(() => document.activeElement.tagName), 'BODY')
    assert.match(await panel(p).innerText(), /请回答alpha/)
    await message.click()
    // CHECK decisions-tap-text
    assert.equal(await stack(p).count(), 0)
    assert.deepEqual(windowWrites, [])
    await sessionRow('项目 A').locator('.red-dot.big').waitFor()
  }))

for (const inline of [false, true]) {
  const surface = inline ? 'inline' : 'dock'
  const host = (p) => (inline ? p.locator('.inline-interaction') : panel(p))
  test(surface + ' stale key sets, aborted reads, polling, background and access loss', async (t) => {
    const p = await component(t)
    await setup(p, inline, [question()], { pause: true })
    await waitRead(p, 1)
    if (inline) assert.match(await host(p).innerText(), /正在核对请求/)
    else assert.equal(await host(p).count(), 0)
    await index(p, [question('beta')])
    // CHECK decisions-read-superseded
    assert.equal(await p.evaluate(() => window.signals[0].aborted), inline)
    await release(p)
    await waitRead(p, 2)
    assert.equal(await input(p).count(), 0)
    await change(p, { pause: false })
    await release(p)
    if (!inline) await open(p).click()
    assert.match(await host(p).innerText(), /请回答beta/)
    await input(p).fill('未提交的草稿')
    await visibility(p, 'hidden')
    if (inline) await patch(p, { revision: 3 })
    else await index(p, [question('beta')])
    await tick(p)
    // CHECK decisions-hidden
    assert.equal(await p.evaluate(() => window.fixture.reads), 2)
    await visibility(p, 'visible')
    await waitRead(p, 3)
    assert.equal(await input(p).inputValue(), '未提交的草稿')
    await change(p, { complete: false, blocked: true, pending: [] })
    await waitRead(p, 4)
    // CHECK decisions-incomplete-view
    assert.equal(await input(p).inputValue(), '未提交的草稿')
    assert.ok(await input(p).isDisabled())
    assert.match(await host(p).innerText(), /待核对/)
    if (inline) await patch(p, { connected: false })
    else await change(p, { status: 'waiting' })
    // CHECK decisions-waiting
    assert.match(await host(p).innerText(), /请求状态待核对/)
    await change(p, { fail: 503 })
    if (inline) await patch(p, { connected: true })
    else await change(p, { status: 'ready' })
    await host(p).getByRole('alert').first().waitFor()
    // CHECK decisions-transient
    assert.equal(await input(p).inputValue(), '未提交的草稿')
    assert.ok(await input(p).isDisabled())
    assert.match(await host(p).innerText(), /模拟读取失败/)
    await change(p, { fail: 0, pending: [question('beta')], complete: true, blocked: false })
    await waitRead(p, 6)
    // CHECK decisions-recover
    assert.equal(await host(p).getByRole('alert').count(), 0)
    assert.ok(await input(p).isEnabled())
    assert.equal(await input(p).inputValue(), '未提交的草稿')
    assert.deepEqual(await answers(p), [])
    await change(p, { pause: true })
    if (inline) await patch(p, { complete: false })
    else await change(p, { status: 'waiting' })
    if (inline) await patch(p, { complete: true })
    else await change(p, { status: 'ready' })
    await waitRead(p, 7)
    await p.evaluate(() => window.mountedApp.unmount())
    // CHECK decisions-unmount
    assert.ok(await p.evaluate(() => window.signals.at(-1).aborted))
    await release(p)
    assert.equal(await host(p).count(), 0)
  })
  test(surface + ' access denial propagates only 401, 403 and 404', async (t) => {
    const p = await component(t)
    for (const fail of [401, 403, 404, 503]) {
      await setup(p, inline, [question()], { fail })
      // CHECK decisions-denial
      assert.deepEqual(await calls(p), fail === 503 ? [] : ['denied'])
      if (!inline && fail !== 503) assert.equal(await stack(p).count(), 0)
      else {
        if (!inline) await open(p).click()
        assert.match(await host(p).innerText(), /模拟读取失败/)
      }
    }
  })
  test(
    surface + ' guarded submit, fresh confirmation, changed version, error and notice levels',
    async (t) => {
      const p = await component(t)
      for (const state of ['changed', 'reject', 'confirm', 'awaiting_confirmation', 'submitting']) {
        await setup(p, inline, [question()], {
          delay: true,
          outcome: ['awaiting_confirmation', 'submitting'].includes(state) ? state : 'confirmed',
          [state]: true,
        })
        if (!inline) await open(p).click()
        await input(p).fill('我的回答')
        await input(p).press('Enter')
        // CHECK decisions-locked
        assert.deepEqual(await answers(p), [['alpha', { answers: { alpha: ['我的回答'] } }, true]])
        if (inline) {
          assert.match(await host(p).innerText(), /正在提交/)
          assert.ok(await input(p).isDisabled())
          assert.ok(await button(p, '收起异步提问').isDisabled())
        } else assert.equal(await host(p).count(), 0)
        await release(p)
        await tick(p)
        if (state === 'confirm') {
          // CHECK decisions-resolve
          assert.deepEqual(await calls(p), [inline ? 'close' : 'resolved'])
        } else if (state === 'changed' || state === 'reject') {
          if (!inline) await open(p).click()
          const role = state === 'changed' ? 'status' : 'alert'
          // CHECK decisions-notice
          assert.match(
            await host(p).getByRole(role).first().innerText(),
            state === 'changed' ? /本次操作未发送/ : /模拟提交失败/,
          )
          assert.equal(await input(p).inputValue(), '我的回答')
          assert.equal(await p.evaluate(() => window.fixture.reads), 2)
        } else {
          // CHECK decisions-delivering
          assert.deepEqual(await calls(p), [])
          if (!inline) assert.equal(await host(p).count(), 0)
          assert.equal(await p.evaluate(() => window.fixture.reads), 2)
        }
        assert.equal((await answers(p)).length, 1)
      }
    },
  )
  test(surface + ' receipt notices are consumed once, previously hidden questions return', async (t) => {
    const p = await component(t)
    await setup(p, inline)
    if (!inline) await button(p, '收起异步提问').click()
    await p.evaluate(() => (window.drafts.get('alpha').receiptNotice = '上次操作需重新核对'))
    await waitRead(p, 2)
    if (!inline) await open(p).click()
    // CHECK decisions-receipt-restore
    assert.match(await host(p).getByRole('alert').innerText(), /上次操作需重新核对/)
    assert.equal(await p.evaluate(() => window.drafts.get('alpha').receiptNotice), undefined)
    assert.deepEqual(await answers(p), [])
  })
}

test('inline hides explicit and confirmed requests, preserves pending states and closes on a verified empty view', async (t) => {
  const p = await component(t)
  await setup(p, true, [question(), question('hidden'), question('resolved'), question('unknown')], {
    states: { resolved: 'confirmed', unknown: 'unknown' },
  })
  await patch(p, { hiddenKeys: ['hidden'] })
  // CHECK decisions-inline-states
  assert.equal(await p.locator('.request-card').count(), 2)
  assert.ok(await input(p).first().isEnabled())
  assert.ok(await input(p).last().isDisabled())
  assert.match(await p.getByRole('alert').innerText(), /操作结果待核对/)
  await change(p, { pending: [] }, true)
  await tick(p)
  // CHECK decisions-inline-empty
  assert.deepEqual(await calls(p), ['close'])
})

test('dock suppresses initial popups behind overlays and reads at most four visible groups at once', async (t) => {
  const p = await component(t)
  await p.evaluate(() =>
    document.body.insertAdjacentHTML(
      'beforeend',
      '<div class="modal-scrim" style="display:block;width:50px;height:50px"></div>',
    ),
  )
  await setup(p, false, [question()], { pause: true })
  assert.equal(await p.evaluate(() => window.fixture.reads), 0)
  await p.evaluate(() => (document.querySelector('.modal-scrim').className = 'rail-drawer'))
  await visibility(p)
  // CHECK decisions-prevent-modal
  assert.equal(await p.evaluate(() => window.fixture.reads), 0)
  await p.evaluate(() => {
    document.querySelector('.rail-drawer').remove()
    const source = window.props.sources[0]
    window.props.sources = Array.from({ length: 7 }, (_, i) => ({
      ...source,
      title: '请求' + i,
      scope: { ...source.scope, threadId: 't' + i },
    }))
  })
  await waitRead(p, 4)
  // CHECK decisions-four-groups
  assert.equal(await p.evaluate(() => window.unlock.length), 4)
  await release(p)
  await waitRead(p, 5)
  assert.equal(await p.evaluate(() => window.unlock.length), 4)
  await change(p, { pause: false })
  await p.evaluate(() => window.unlock.splice(0).forEach((done) => done()))
  await waitRead(p, 7)
  assert.equal(await previews(p).count(), 2)
  assert.match(await stack(p).innerText(), /另有 4 项/)
  await p.evaluate(
    () =>
      (window.props.sources = window.props.sources.map((src) => ({
        ...src,
        title: '新标题',
        environment: '新环境',
      }))),
  )
  // CHECK decisions-dock-titles
  assert.match(await panel(p).innerText(), /新标题 · 新环境/)
  assert.equal(await p.evaluate(() => window.fixture.reads), 7)
})

test('answer preview strips line breaks, respects the byte limit and skips secrets and incomplete answers', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async (item) => {
    const { useOutgoingMessages } = await import('/src/workspace/outgoingMessages.ts')
    const { ref } = window.Vue
    const scope = { target: 'east', epoch: 'e1', threadId: 'unit' }
    const state = useOutgoingMessages(
      {
        selected: ref(scope),
        transcript: ref({ turns: [] }),
        chat: ref(null),
        inputVerified: ref(true),
        historyRead: ref(true),
      },
      ref(false),
    )
    const good = { answers: { alpha: ['答复'] } }
    const question = item.questions[0]
    const ignored = [
      [{ ...item, method: 'item/tool/requestUserInput' }, good],
      [{ ...item, questions: [] }, good],
      [{ ...item, questions: [{ ...question, isSecret: true }] }, good],
      [item, { answers: {} }],
      [item, { answers: { alpha: ['一', '二'] } }],
      [item, { answers: { alpha: [''] } }],
    ].every(
      ([req, value]) => !state.previewAnswer(scope, req, value) && !state.previewQueued(scope, req, value),
    )
    question.question = '行\r\n' + '字'.repeat(180)
    const snapshot = () => state.outgoing.value.map((entry) => [entry.text, entry.state, entry.requestKey])
    const clear = state.previewQueued(scope, item, good)
    const queue = snapshot()
    clear()
    const cleared = snapshot()
    const preview = state.previewAnswer(scope, item, good)
    preview.refused()
    const rejected = snapshot()
    state.previewAnswer(scope, { ...item, key: 'other' }, good)
    state.previewAnswer(scope, item, good)
    return { ignored, queue, cleared, rejected, resent: snapshot() }
  }, question())
  const text = '> 行  ' + '字'.repeat(169) + '\n\n答复'
  // CHECK decisions-preview-answer
  assert.ok(result.ignored)
  assert.deepEqual(result.queue, [[text, 'queued', 'alpha']])
  assert.deepEqual(result.cleared, [])
  assert.deepEqual(result.rejected, [[text, 'rejected', 'alpha']])
  assert.deepEqual(result.resent, [
    [text, 'submitting', 'other'],
    [text, 'submitting', 'alpha'],
  ])
})

test('pointer hold freezes overlay measurements through move; release, cancellation or window blur remeasure', async (t) => {
  const p = await component(t)
  const width = () => stack(p).evaluate((el) => el.style.getPropertyValue('--interaction-width'))
  const down = (el, flags = {}) =>
    el.dispatchEvent('pointerdown', { pointerId: 3, button: 0, isPrimary: true, ...flags })
  const releasePointer = (name, id = 3) =>
    p.evaluate(
      ({ name, id }) => {
        if (name === 'blur') window.dispatchEvent(new FocusEvent('blur'))
        else document.dispatchEvent(new PointerEvent(name, { pointerId: id }))
      },
      { name, id },
    )
  for (const end of ['pointerup', 'pointercancel', 'blur']) {
    await p.setViewportSize({ width: 800, height: 700 })
    await setup(p, false)
    assert.equal(await width(), '560px')
    await down(open(p))
    await open(p).dispatchEvent('pointermove', { pointerId: 3, clientX: 120, clientY: 190 })
    await p.setViewportSize({ width: 390, height: 650 })
    await tick(p)
    // CHECK decisions-hold
    assert.equal(await width(), '560px')
    await releasePointer('pointerup', 9)
    await tick(p)
    assert.equal(await width(), '560px')
    await releasePointer(end)
    await tick(p)
    // CHECK decisions-release
    assert.equal(await width(), '374px')
    assert.equal(await stack(p).count(), 1)
    assert.deepEqual(await answers(p), [])
  }
  for (const flags of [{ isPrimary: false }, { button: 1 }]) {
    await down(open(p), flags)
    await p.setViewportSize({ width: flags.button ? 390 : 410, height: 650 })
    await tick(p)
    assert.equal(await width(), flags.button ? '374px' : '394px')
  }
  await open(p).click()
  await down(input(p))
  await p.setViewportSize({ width: 450, height: 650 })
  await tick(p)
  // CHECK decisions-no-hold
  assert.equal(await width(), '434px')
})

test('dock follows composer, attachment, reader status and mobile workspace, with list space and short-panel compression', async (t) => {
  const p = await component(t)
  await p.evaluate(() =>
    document.body.insertAdjacentHTML(
      'beforeend',
      '<div class="composer" style="all:initial;position:fixed;display:block;top:650px;left:160px;width:420px;height:70px">' +
        '<div class="attachment-preview" style="all:initial;display:block;width:420px;height:24px"></div><div class="composer-input" style="all:initial;display:block;width:420px;height:36px"></div></div>',
    ),
  )
  await setup(p, false, [question(), approval])
  const measure = () =>
    stack(p).evaluate((el) =>
      ['width', 'left', 'bottom', 'max-height'].map((k) =>
        parseFloat(el.style.getPropertyValue('--interaction-' + k)),
      ),
    )
  // CHECK decisions-anchor
  assert.deepEqual(await measure(), [420, 160, 178, 500])
  await p.evaluate(() => {
    document.querySelector('.attachment-preview').remove()
    window.props.layoutKey = 'remove'
  })
  await tick(p)
  assert.deepEqual(await measure(), [420, 160, 178, 500])
  await p.evaluate(() => {
    const box = document.getElementById('app')
    box.insertAdjacentHTML(
      'beforeend',
      '<div class="chat" style="all:initial"><div class="reader-lifecycle" style="all:initial;position:fixed;display:block;top:260px;left:200px;width:480px;height:40px"></div></div>',
    )
    window.props.layoutKey = 'notice'
  })
  await tick(p)
  // CHECK decisions-anchor-notice
  assert.deepEqual(await measure(), [480, 200, 568, 244])
  await p.setViewportSize({ width: 440, height: 306 })
  await open(p).click()
  await tick(p)
  // CHECK decisions-short-panel
  assert.equal(await previews(p).count(), 0)
  assert.equal((await measure())[0], 424)
  assert.ok(await stack(p).evaluate((el) => el.classList.contains('interaction-answer-in-workspace')))
  await p.evaluate(() => {
    const app = document.getElementById('app')
    document.documentElement.classList.add('rc-mobile-viewport')
    app.style.cssText = 'position:fixed;top:12px;left:4px;display:block;width:420px;height:270px'
    window.props.layoutKey = 'keyboard'
  })
  await tick(p)
  // CHECK decisions-mobile-keyboard
  assert.deepEqual(await measure(), [404, 8, 8, 254])
  await p.evaluate(() => {
    const app = document.getElementById('app')
    app.classList.add('mobile-layout')
    app.insertAdjacentHTML('beforeend', '<ul class="thread-list"></ul>')
    window.host.dismissFront()
  })
  await button(p, '关闭待处理交互').click()
  await p.evaluate(() => window.host.open(window.props.sources[0]))
  const space = () =>
    p.evaluate(
      () =>
        parseFloat(document.querySelector('.thread-list').style.getPropertyValue('--list-dock-height')) || 0,
    )
  await tick(p)
  // CHECK decisions-list-height
  assert.ok((await space()) > 0)
  await p.evaluate(() => {
    window.props.sources = []
    window.host.clear()
  })
  await tick(p)
  assert.equal(await space(), 0)
})
