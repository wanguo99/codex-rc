import { test, assert, component, button, withWorkspaceFixture, loginWorkspace } from './harness.mjs'
import { workbench, tick, gone } from './workbench.mjs'

test('desktop message clicks dismiss a foreground request without approving it', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page: p, sessionRow, interactionWrites } = ctx
    p.setDefaultTimeout(5000)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    const approval = button(p.locator('.interaction-window-stack'), '同意本次')
    await approval.waitFor()
    const text = p.locator('.transcript').getByText('项目 A 最近消息', { exact: true })
    await text.evaluate((el) => {
      const range = document.createRange()
      range.selectNodeContents(el)
      const selection = window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
      el.click()
      selection.removeAllRanges()
    })
    assert.ok(await approval.isVisible())
    await text.evaluate((el) => el.click())
    await gone(approval)
    // CHECK read-tap
    assert.deepEqual(interactionWrites, [])
  }))

// Real WorkspaceTranscript and useTranscriptReader, mounted with a deterministic
// read port so manual scroll intent can be checked independently of sync timers.
async function timeline(t, count = 30) {
  const p = await component(t)
  await p.evaluate(async (count) => {
    const { createApp, h, ref } = window.Vue
    const { useTranscriptReader } = await import('/src/workspace/transcriptStore.ts')
    const { default: View } = await import('/src/workspace/WorkspaceTranscript.vue')
    const scope = { target: 'demo', epoch: 'generation', threadId: 'thread' }
    const archived = ref(false)
    const items = Array.from({ length: count }, (_, i) => ({
      id: 'm' + i,
      type: 'agentMessage',
      text: '阅读行' + i,
    }))
    const page = { turns: [{ id: 'turn', status: 'completed', items }], nextCursor: null }
    const records = []
    const marked = ref(null)
    const outgoing = ref([]),
      match = ref(null),
      reads = ref(0),
      retries = ref(0)
    const positions = {
      read: async () => marked.value,
      write: (_s, _a, mark) => records.push(mark),
      retry: () => retries.value++,
      account: () => 'account',
      ready: () => true,
    }
    const port = {
      readTranscript: async () => {
        reads.value++
        return page
      },
    }
    const app = createApp({
      setup() {
        const r = useTranscriptReader(
          port,
          archived,
          (signal) => !signal?.aborted,
          () => {},
          () => {},
          () => {},
          () => false,
          positions,
          () => true,
          () => ({ account: 'account', revision: 1 }),
        )
        window.reader = r
        window.showExecution = ref(false)
        const noContent = () => async () => ({ items: [], nextCursor: null })
        return () =>
          h(
            'div',
            { class: 'chat', style: 'display:flex; flex-direction:column; height:360px;width:640px' },
            [
              h(View, {
                reader: r,
                scope,
                archived: false,
                connected: true,
                showExecution: window.showExecution.value,
                liveActivity: null,
                renderAllMessages: false,
                messageMatch: match.value,
                outgoing: outgoing.value,
                activeTurnId: 'active',
                activityLoader: noContent,
                contentLoader: noContent,
                itemLoader: () => async () => ({ text: '合成展开文字', nextOffset: null }),
                updateExpandedText: () => {},
              }),
            ],
          )
      },
    })
    Object.assign(window, { scope, records, marked, outgoing, match, reads, retries, app })
    app.mount('#app')
    await window.reader.load(scope, 'open')
    await document.fonts.ready
  }, count)
  await tick(p)
  return p
}
test('intent comes from container wheel, touch, pointer and specific keyboard events only', async (t) => {
  const p = await timeline(t)
  const chat = p.locator('.transcript')
  const counts = await chat.evaluate((el) => {
    const entries = []
    const testEvent = (event) => {
      window.reader.followReply()
      const before = window.records.length
      el.dispatchEvent(event)
      el.scrollTop -= 125
      el.dispatchEvent(new Event('scroll'))
      window.reader.flushPosition()
      entries.push(window.records.length - before)
    }
    const keys = ['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' ', 'Enter', 'Escape', 'a']
    for (const key of keys) testEvent(new KeyboardEvent('keydown', { key }))
    testEvent(new WheelEvent('wheel', { deltaY: -125 }))
    testEvent(new TouchEvent('touchmove'))
    testEvent(new PointerEvent('pointerdown'))
    return entries
  })
  // CHECK read-intent
  assert.deepEqual(counts, [1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 1, 1, 1])
  assert.ok(await p.evaluate(() => window.records.some((m) => m?.turn === 'turn' && m?.item)))
  await p.evaluate(() => window.reader.followReply())
  // CHECK read-follow
  assert.equal(await p.evaluate(() => window.records.at(-1)), null)
  await p.locator('.chat').evaluate((el) => (el.style.height = '215px'))
  await tick(p)
  // CHECK read-resize
  assert.ok(await chat.evaluate((el) => Math.abs(el.scrollHeight - el.clientHeight - el.scrollTop) < 2))
})

test('the long-reply slider handles all arrow keys, releases capture and disappears if height is insufficient', () =>
  workbench(async ({ open, page: p, chat }) => {
    await p.route('**/targets/east/threads/shared/transcript*', (r) =>
      r.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: 'east-epoch',
          nextCursor: null,
          turns: [
            {
              id: 'turn',
              status: 'inProgress',
              items: [{ id: 'long', type: 'agentMessage', text: '模拟长消息\n\n'.repeat(100) }],
            },
          ],
        },
      }),
    )
    await open()
    await p.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 800)
    await p.evaluate(() => document.fonts.ready)
    await chat.hover()
    await p.mouse.wheel(0, -400)
    const slider = p.getByRole('slider', { name: '当前回复阅读进度' })
    await slider.waitFor()
    const rect = await slider.boundingBox()
    await p.mouse.move(rect.x + rect.width / 2, rect.y + rect.height / 2)
    await p.mouse.down()
    await p.locator('.transcript-jumps.dragging').waitFor()
    await p.mouse.up()
    await gone(p.locator('.transcript-jumps.dragging'))
    await tick(p)
    const now = async () => Number(await slider.getAttribute('aria-valuenow'))
    assert.ok(Math.abs((await now()) - 50) <= 1)
    for (const [key, diff] of [
      ['ArrowLeft', -1],
      ['ArrowDown', 1],
      ['ArrowUp', -1],
      ['ArrowRight', 1],
    ]) {
      const before = await now()
      await slider.press(key)
      await tick(p)
      // CHECK read-slider
      assert.equal(await now(), before + diff)
    }
    await p.locator('.transcript-wrap').evaluate((el) => (el.style.cssText = 'height:80px;flex:none'))
    await tick(p)
    // CHECK read-low
    assert.ok(await p.locator('.transcript-jumps').isHidden())
  }))

test('the unread badge reaches 99+ and clears when the reader follows again', async (t) => {
  const p = await timeline(t)
  const badge = await p.evaluate(() => {
    const r = window.reader
    r.following.value = false
    for (let i = 0; i < 5; i++) {
      const items = [{ id: i ? 'n' + (i * 21 - 1) : 'm29', type: 'agentMessage', text: 'shared' }]
      for (let n = 0; n < 21; n++) items.push({ id: 'n' + (i * 21 + n), type: 'agentMessage', text: '新增' })
      r.acceptLive({ reset: true, scope: window.scope, turns: [{ id: 'turn', status: 'inProgress', items }] })
    }
    const before = r.unseen.value
    r.followReply()
    return [before, r.unseen.value]
  })
  // CHECK read-unseen
  assert.deepEqual(badge, ['99+', 0])
})

test('render blocks split every fifteen messages; an empty active turn reserves its own tail', async (t) => {
  const p = await timeline(t, 120)
  const blocks = p.locator('.transcript .turn')
  assert.equal(await blocks.count(), 9)
  assert.equal(await blocks.first().locator('.message').count(), 15)
  assert.equal(await blocks.last().locator('.message').count(), 0)
  assert.equal(await p.locator('.turn-placeholder').count(), 0)
  await p.evaluate(() => {
    window.IntersectionObserver = undefined
    window.reader.acceptLive({
      scope: window.scope,
      reset: false,
      turns: [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'more', type: 'agentMessage', text: '第 121 条' }],
        },
      ],
    })
  })
  await tick(p)
  assert.equal(await blocks.count(), 10)
  assert.equal(await p.locator('.message.agent').count(), 121)
  // CHECK read-block
  assert.equal(await p.locator('.turn-placeholder').count(), 0)
})

test('real execution tail remains mounted when the rest of the latest range is out of view', async (t) => {
  const p = await timeline(t, 151)
  await p.evaluate(() => (window.showExecution.value = true))
  const live = p.getByRole('switch', { name: '实时执行记录' })
  await live.waitFor()
  await p.locator('.transcript').evaluate((el) => {
    el.dispatchEvent(new WheelEvent('wheel', { deltaY: -1000 }))
    el.scrollTop = 0
    el.dispatchEvent(new Event('scroll'))
  })
  await p.getByText('阅读行0', { exact: true }).waitFor()
  await p.locator('.turn-placeholder').first().waitFor({ state: 'attached' })
  // CHECK read-live-pin
  assert.equal(await live.getAttribute('aria-checked'), 'true')
  await p.evaluate(() => (window.showExecution.value = false))
  await gone(live)
})

test('virtual rows preserve focus, selection and exact height across signature and width changes', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    const { h, createApp, ref } = window.Vue
    const { default: Block } = await import('/src/TranscriptBlock.vue')
    window.IntersectionObserver = class {
      constructor(notify, opts) {
        window.visibility = notify
        window.visibilityMargin = opts.rootMargin
      }
      observe(el) {
        window.virtualRow = el
      }
      disconnect() {}
    }
    const signature = ref('first')
    const width = ref('400px')
    Object.assign(window, { signature, width })
    createApp({
      render: () =>
        h('div', { style: { width: width.value } }, [
          h(
            Block,
            { root: document.body, enabled: true, signature: signature.value },
            {
              default: () =>
                h(
                  'button',
                  { style: 'display:block;width:100%;font-size:16px' },
                  '测试行'.repeat(signature.value === 'first' ? 12 : 40),
                ),
            },
          ),
        ]),
    }).mount('#app')
  })
  const row = p.locator('.turn')
  const height = async () => row.evaluate((el) => el.getBoundingClientRect().height)
  const target = row.locator('button')
  const observe = (visible) =>
    p.evaluate((visible) => window.visibility([{ isIntersecting: visible }]), visible)
  await target.focus()
  await observe(false)
  assert.ok(await target.isVisible())
  await target.evaluate((el) => {
    el.blur()
    const r = document.createRange()
    r.selectNodeContents(el)
    const s = window.getSelection()
    s.removeAllRanges()
    s.addRange(r)
  })
  await observe(false)
  // CHECK read-pin
  assert.ok(await target.isVisible())
  const before = await height()
  await p.evaluate(() => window.getSelection().removeAllRanges())
  await observe(false)
  assert.equal(await target.count(), 0)
  assert.equal(await height(), before)
  assert.equal(await row.getAttribute('aria-hidden'), 'true')
  assert.equal(await p.evaluate(() => window.visibilityMargin), '1000px 0px')
  await p.evaluate(() => (window.signature.value = 'new'))
  await tick(p)
  const longer = await height()
  assert.ok(longer > before)
  await p.evaluate(() => (window.width.value = '180px'))
  await tick(p)
  await tick(p)
  // CHECK read-remeasure
  assert.ok((await height()) > longer)
  await observe(true)
  assert.ok(await target.isVisible())
})

async function manual(p, to) {
  await p.locator('.transcript').evaluate((el, to) => {
    el.dispatchEvent(new WheelEvent('wheel', { deltaY: -120 }))
    el.scrollTop = to
    el.dispatchEvent(new Event('scroll'))
  }, to)
  await tick(p)
}
test('reading positions survive a width change and following the tail clears them', async (t) => {
  const p = await timeline(t)
  await manual(p, 270)
  await manual(p, 245)
  const saved = await p.evaluate(() => {
    window.reader.flushPosition()
    window.marked.value = window.records.at(-1)
    return window.marked.value
  })
  assert.equal(saved.turn, 'turn')
  assert.equal(saved.pages, 1)
  assert.ok(saved.width > 500 && saved.item)
  assert.ok(saved.fraction >= 0 && saved.fraction <= 1)
  await p.locator('.chat').evaluate((el) => (el.style.width = '340px'))
  await p.evaluate(() => window.reader.load(window.scope, 'open'))
  await tick(p)
  const restored = await p.evaluate(() => {
    const view = window.reader.chat.value
    const mark = window.marked.value
    const node = [...view.querySelectorAll('[data-message-key]')].find(
      (n) => n.dataset.messageKey === JSON.stringify([mark.turn, mark.item]),
    )
    const rect = (
      node.querySelectorAll('p,li,pre,h1,h2,h3,blockquote')[mark.block] ?? node
    ).getBoundingClientRect()
    return [
      Math.abs(rect.top - view.getBoundingClientRect().top + rect.height * mark.fraction),
      view.clientWidth,
    ]
  })
  // CHECK read-align
  assert.ok(restored[0] < 2 && restored[1] !== saved.width, JSON.stringify(restored))
  await manual(p, 284)
  await p.waitForFunction(() => window.records.length >= 2)
  await manual(p, 100000)
  // CHECK read-bookmark
  assert.equal(await p.evaluate(() => window.records.at(-1)), null)
})
test('bookmarks flush on page events and teardown; online and verified recovery retry only pending sync', async (t) => {
  const p = await timeline(t)
  await p.evaluate(() => {
    window.dispatchEvent(new Event('online'))
    window.dispatchEvent(new Event('codex-rc:read-connection-restored'))
  })
  // CHECK read-retry
  assert.equal(await p.evaluate(() => window.retries.value), 2)
  let count = 0
  for (const action of ['pagehide', 'visibilitychange', 'back', 'reset', 'unmount']) {
    await manual(p, 470 - count * 57)
    await p.evaluate((action) => {
      if (action === 'pagehide') window.dispatchEvent(new Event('pagehide'))
      if (action === 'visibilitychange') document.dispatchEvent(new Event('visibilitychange'))
      if (action === 'back') window.reader.leavePage()
      if (action === 'reset') window.reader.reset()
      if (action === 'unmount') window.app.unmount()
    }, action)
    // CHECK read-flush
    assert.equal(await p.evaluate(() => window.records.length), ++count, action)
    if (action === 'reset') await p.evaluate(() => window.reader.load(window.scope, 'open'))
  }
  await p.evaluate(() => window.dispatchEvent(new Event('online')))
  assert.equal(await p.evaluate(() => window.retries.value), 2)
})
test('reader protects matches, expansions, execution and in-flight delivery anchors separately', async (t) => {
  const p = await timeline(t)
  await p.evaluate(() => {
    window.match.value = { turnId: 'turn', itemId: 'm5', key: 'matched' }
    window.outgoing.value = [
      {
        id: 'sending',
        type: 'userMessage',
        state: 'submitting',
        text: '发送中',
        before: 'prior',
        provisionalEcho: 'echo',
      },
      { id: 'sent', type: 'userMessage', state: 'confirmed', text: '已发送', before: 'ignored' },
    ]
  })
  await button(p, '执行记录').click()
  const protectedKeys = await p.evaluate(() => [...window.reader.extraPins.value])
  assert.ok(protectedKeys.includes('["turn","m15"]'))
  assert.ok(!protectedKeys.includes('ignored'))
  assert.ok(['matched', 'prior', 'echo'].every((k) => protectedKeys.includes(k)))
  await p.evaluate(() => {
    window.reader.acceptLive({
      reset: false,
      scope: window.scope,
      turns: [
        {
          id: 'turn',
          status: 'completed',
          items: [{ id: 'm30', type: 'agentMessage', text: '长回复摘要', truncatedText: true }],
        },
      ],
    })
  })
  await button(p, '加载完整文本').click()
  await p.waitForFunction(() => window.reader.extraPins.value.has('["turn","m30"]'))
  // CHECK read-extra-pins
  assert.ok(await p.evaluate(() => window.reader.extraPins.value.has('matched')))
})

test('trimming protects the measured viewport, focus, bookmark and newly loaded page', async (t) => {
  const p = await component(t)
  const info = await p.evaluate(async () => {
    const { useHistoryWindow } = await import('/src/workspace/historyWindow.ts')
    const win = useHistoryWindow(window.Vue.shallowRef([]))
    const viewport = document.createElement('div')
    viewport.style.cssText = 'width:400px;height:90px;overflow:auto'
    document.querySelector('#app').append(viewport)
    const turns = []
    for (let i = 0; i < 10; i++) {
      const section = document.createElement('section')
      const node = document.createElement('button')
      section.className = 'turn'
      section.style.height = '130px'
      node.dataset.messageKey = JSON.stringify(['t' + i, 'row'])
      node.textContent = 'row' + i
      section.append(node)
      viewport.append(section)
      if (i === 2) node.focus({ preventScroll: true })
      const turn = { id: 't' + i, status: 'completed', items: [{ id: 'row', text: '字'.repeat(215000) }] }
      if (i < 8) win.budget.record({ turns: [turn], nextCursor: null }, 'cursor' + i)
      turns.push(turn)
    }
    const range = [{ turns, nextCursor: null }]
    const fit = () => win.fit(range, viewport, { turn: 't1', item: 'row' }, { turns: [turns[3]] })
    const zero = win.fit(range, null) === range
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    const hidden = fit() === range
    delete document.visibilityState
    const kept = fit().flatMap((p) => p.turns.map((t) => t.id))
    return { zero, hidden, kept, stillLarge: win.historyLimited.value }
  })
  // CHECK read-window
  assert.deepEqual(info, {
    zero: true,
    hidden: true,
    kept: ['t0', 't1', 't2', 't3', 't8', 't9'],
    stillLarge: false,
  })
})

test('a trimmed top can be explicitly reloaded, without triggering automatic pagination', async (t) => {
  const p = await component(t)
  // Exercise real budget accounting without rendering megabytes of synthetic
  // text: the measured serialized Turn can include non-presented metadata.
  await p.evaluate(async () => {
    const { useTranscriptReader } = await import('/src/workspace/transcriptStore.ts')
    const { default: View } = await import('/src/workspace/WorkspaceTranscript.vue')
    const { h, ref, createApp } = window.Vue
    const scope = { target: 'demo', epoch: 'generation', threadId: 'thread' }
    const requests = []
    const positions = {
      read: async () => null,
      write: () => {},
      retry: () => {},
      account: () => 'account',
      ready: () => true,
    }
    const port = {
      readTranscript: async (_r, { cursor }) => {
        const i = cursor ? Number(cursor) : 0
        requests.push(i)
        return {
          nextCursor: String(i + 1),
          turns: [
            {
              id: 't' + i,
              status: 'completed',
              actualModel: 'x'.repeat(940 * 1024),
              items: Array.from({ length: 14 }, (_, j) => ({
                id: 'm' + j,
                type: 'userMessage',
                text: i + ' / ' + j,
              })),
            },
          ],
        }
      },
    }
    const app = createApp({
      setup() {
        const reader = useTranscriptReader(
          port,
          ref(false),
          (signal) => !signal?.aborted,
          () => {},
          () => {},
          () => {},
          () => false,
          positions,
          () => true,
          () => ({ account: 'account', revision: 1 }),
        )
        window.reader = reader
        const noContent = () => async () => ({ items: [], nextCursor: null })
        return () =>
          h('div', { class: 'chat', style: 'display:flex;flex-direction:column;height:360px;width:640px' }, [
            h(View, {
              reader,
              scope,
              archived: false,
              connected: true,
              showExecution: false,
              liveActivity: null,
              renderAllMessages: true,
              messageMatch: null,
              outgoing: [],
              activityLoader: noContent,
              contentLoader: noContent,
              itemLoader: noContent,
              updateExpandedText: () => {},
            }),
          ])
      },
    })
    app.mount('#app')
    window.pageReads = requests
    const r = window.reader
    await r.load(scope, 'open')
    for (let n = 0; n < 3; n++) await r.load(scope, 'older')
    r.acceptLive({
      reset: false,
      scope,
      turns: [
        {
          id: 'new',
          status: 'inProgress',
          actualModel: 'y'.repeat(540 * 1024),
          items: [{ id: 'new', type: 'agentMessage', text: '新消息' }],
        },
      ],
    })
  })
  const older = button(p, '重新加载已收起的更早消息')
  await older.waitFor()
  assert.deepEqual(await p.evaluate(() => window.pageReads), [0, 1, 2, 3])
  await older.click()
  // CHECK read-trim-top
  assert.deepEqual(await p.evaluate(() => window.pageReads), [0, 1, 2, 3, 3])
})
