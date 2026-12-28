import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'

async function activity(t, config = {}) {
  const page = await component(t)
  await page.evaluate(async (config) => {
    const { default: Activity } = await import('/src/TurnActivity.vue')
    const { reactive, createApp, h } = window.Vue
    window.waitRender = () => new Promise((resolve) => setTimeout(resolve, 0))
    window.pending = []
    window.reads = []
    window.item = (id, fields = {}) => ({
      id,
      type: 'commandExecution',
      text: id,
      status: 'completed',
      ...fields,
    })
    window.change = reactive({ connected: true, ...config })
    window.app = createApp({
      render: () =>
        h(Activity, {
          ...change,
          loadPage(cursor, signal) {
            return new Promise((resolve, reject) => pending.push({ cursor, signal, resolve, reject }))
          },
          loadContent(id, field, offset, signal) {
            return new Promise((resolve, reject) =>
              reads.push({ id, field, offset, signal, resolve, reject }),
            )
          },
        }),
    })
    app.mount('#app')
  }, config)
  return page
}

test('W14-036/037/053 · changing sessions must discard the former activity even with an identical turn ID', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { default: Details } = await import('/src/ThreadDetails.vue')
    const { h, reactive, createApp, nextTick } = window.Vue
    const calls = []
    const selected = reactive({ id: 'old' })
    const app = createApp({
      render: () =>
        h(Details, {
          thread: selected,
          turns: [{ id: 'shared', hasActivity: true }],
          connected: true,
          loadDetails: async () => ({ children: [], goal: null }),
          activityPage: (turn, cursor, signal) =>
            new Promise((resolve) => {
              calls.push({ owner: selected.id, turn, cursor, signal, resolve })
            }),
        }),
    })
    app.mount('#app')
    document.querySelector('.detail-tabs button:last-child').click()
    await nextTick()
    selected.id = 'fresh'
    await nextTick()
    const aborted = calls[0].signal.aborted
    for (const call of calls.toReversed()) {
      call.resolve({
        items: [{ id: 'one', type: 'commandExecution', text: call.owner + ' command' }],
        nextCursor: null,
      })
    }
    await new Promise((resolve) => setTimeout(resolve, 0))
    const preview = document.querySelector('.tool-preview')?.textContent
    app.unmount()
    return { aborted, preview, calls: calls.map((c) => [c.owner, c.turn, c.cursor]) }
  })
  assert.equal(result.aborted, true)
  assert.deepEqual(result.calls, [
    ['old', 'shared', null],
    ['fresh', 'shared', null],
  ])
  assert.equal(result.preview, 'fresh command')
})

test('W14-041/042/048/054 · after reconnect the retry control reissues a failed head read, not a retained cursor', async (t) => {
  const page = await activity(t, { inlineOutput: true })
  const result = await page.evaluate(async () => {
    pending[0].resolve({ items: [item('first')], nextCursor: 'earlier' })
    await waitRender()
    change.connected = false
    await waitRender()
    change.connected = true
    await waitRender()
    pending[1].reject(new Error('head unavailable'))
    await waitRender()
    const retry = document.querySelector('.activity-actions button:last-child')
    const hadError = !!document.querySelector('[role=alert]')
    retry.click()
    retry.click()
    await waitRender()
    pending[2].resolve({ items: [item('replacement')], nextCursor: null })
    await waitRender()
    return {
      hadError,
      calls: pending.map((p) => p.cursor),
      text: document.querySelector('.turn-activity').textContent,
    }
  })
  assert.equal(result.hadError, true)
  assert.deepEqual(result.calls, [null, null, null])
  assert.ok(result.text.includes('replacement') && !result.text.includes('first'))
})

test('W14-061/066/067/068/166/174/175 · a removed live item cannot block the next output or consume its receipt', async (t) => {
  const page = await activity(t, { inlineOutput: true })
  const result = await page.evaluate(async () => {
    pending[0].resolve({ items: [], nextCursor: null })
    change.liveItems = [item('old', { truncatedOutput: true })]
    await waitRender()
    change.liveItems = []
    await waitRender()
    const retained = !reads[0].signal.aborted
    change.liveItems = undefined
    await waitRender()
    const removed = reads[0].signal.aborted
    change.liveItems = [item('new', { truncatedOutput: true })]
    await waitRender()
    const beforeRelease = reads.map((r) => r.id)
    reads[0].resolve({ text: 'private old', nextOffset: 20 })
    await waitRender()
    for (const read of reads.slice(1)) read.resolve({ text: read.id + ' result', nextOffset: null })
    await waitRender()
    const text = document.querySelector('.turn-activity').textContent
    return { retained, removed, beforeRelease, text, offsets: reads.map((r) => [r.id, r.offset]) }
  })
  assert.equal(result.retained, true)
  assert.equal(result.removed, true)
  assert.deepEqual(result.beforeRelease, ['old', 'new'])
  assert.deepEqual(result.offsets, [
    ['old', 0],
    ['new', 0],
  ])
  assert.ok(result.text.includes('new result') && !result.text.includes('old'))
})

for (const mode of ['historical', 'inlineOutput']) {
  test(
    'W14-065/072/076/077 · ' + mode + ' never uses an unsafe output offset, including retry',
    async (t) => {
      const page = await activity(t, { [mode]: true })
      const result = await page.evaluate(async () => {
        pending[0].resolve({
          items: [item('job', { truncatedOutput: true, output: 'original preview' })],
          nextCursor: null,
        })
        await waitRender()
        const button = () =>
          [...document.querySelectorAll('button')].find((node) => node.textContent.includes('查看完整输出'))
        button()?.click()
        await waitRender()
        reads[0].resolve({ text: 'invalid', nextOffset: Number.MAX_SAFE_INTEGER + 1 })
        await waitRender()
        reads[1]?.resolve({ text: 'invalid second', nextOffset: null })
        await waitRender()
        const before = document.querySelector('.turn-activity').textContent
        const rejected = !!document.querySelector('.content-truncated .error')
        if (change.inlineOutput) {
          change.connected = false
          await waitRender()
          change.connected = true
          await waitRender()
          pending[1].resolve({
            items: [item('job', { truncatedOutput: true, output: 'original preview' })],
            nextCursor: null,
          })
        } else button()?.click()
        await waitRender()
        reads.at(-1).resolve({ text: 'verified output', nextOffset: null })
        await waitRender()
        const after = document.querySelector('.turn-activity').textContent
        return { before, rejected, after, offsets: reads.map((r) => r.offset) }
      })
      assert.equal(result.rejected, true)
      assert.ok(result.before.includes('original preview') && !result.before.includes('invalid'))
      assert.deepEqual(result.offsets, [0, 0])
      assert.ok(result.after.includes('verified output'))
    },
  )
}

test('W14-053/107/111 · a long tool command cannot keep reading after the panel disconnects', async (t) => {
  const page = await activity(t, { inlineOutput: true })
  const result = await page.evaluate(async () => {
    const entry = item('command preview', { truncatedText: true })
    pending[0].resolve({ items: [entry], nextCursor: null })
    await waitRender()
    const more = () => document.querySelector('.content-truncated button')
    more().click()
    await waitRender()
    reads[0].resolve({ text: 'approved prefix', nextOffset: 15 })
    await waitRender()
    more().click()
    await waitRender()
    change.connected = false
    await waitRender()
    const cancelled = reads[1].signal.aborted
    more()?.click()
    reads[1].resolve({ text: 'stale suffix', nextOffset: null })
    await waitRender()
    const offline = document.querySelector('.turn-activity').innerText
    change.connected = true
    await waitRender()
    pending[1].resolve({ items: [entry], nextCursor: null })
    await waitRender()
    more()?.click()
    await waitRender()
    reads.at(-1).resolve({ text: ' fresh suffix', nextOffset: null })
    await waitRender()
    return {
      cancelled,
      offline,
      offsets: reads.map((r) => r.offset),
      after: document.querySelector('.turn-activity').innerText,
    }
  })
  assert.equal(result.cancelled, true)
  assert.ok(result.offline.includes('approved prefix') && !result.offline.includes('stale suffix'))
  assert.deepEqual(result.offsets, [0, 15, 15])
  assert.ok(result.after.includes('approved prefix fresh suffix'))
})

test('W14-138/140/167 · an older native close event must not empty a just reopened output review', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { default: Review } = await import('/src/OutputReview.vue')
    const { h, ref, createApp, nextTick } = window.Vue
    const text = ref('original')
    const app = createApp({ render: () => h(Review, {}, () => h('pre', text.value)) })
    app.mount('#app')
    const trigger = document.querySelector('.copy-tool')
    trigger.click()
    await nextTick()
    const dialog = document.querySelector('dialog')
    const closed = new Promise((resolve) => dialog.addEventListener('close', () => resolve(), { once: true }))
    dialog.querySelector('button').click()
    trigger.click()
    await closed
    text.value = 'updated after reopen'
    await nextTick()
    return { open: dialog.open, content: dialog.querySelector('pre')?.textContent }
  })
  assert.equal(result.open, true)
  assert.equal(result.content, 'updated after reopen')
})

test('W14-036/053 · session detail failure and goal content cannot survive a switch to an offline scope', async (t) => {
  const page = await component(t)
  const text = await page.evaluate(async () => {
    const { default: Details } = await import('/src/ThreadDetails.vue')
    const { h, reactive, createApp, nextTick } = window.Vue
    const selection = reactive({ thread: { id: 'one' }, connected: true })
    createApp({
      render: () =>
        h(Details, {
          ...selection,
          activityPage: async () => ({ items: [], nextCursor: null }),
          loadDetails: async () => {
            throw new Error('old failure')
          },
        }),
    }).mount('#app')
    await new Promise((resolve) => setTimeout(resolve, 0))
    const prior = document.querySelector('.thread-extra').textContent
    selection.thread = { id: 'two' }
    selection.connected = false
    await nextTick()
    return [prior, document.querySelector('.thread-extra').textContent]
  })
  assert.ok(text[0].includes('old failure'))
  assert.ok(!text[1].includes('old failure'))
})
