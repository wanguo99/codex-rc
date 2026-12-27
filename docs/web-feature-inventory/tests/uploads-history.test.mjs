import { test, assert, component, button } from './harness.mjs'
import { tick, gone } from './workbench.mjs'

async function history(t, { offscreen = false, local = false } = {}) {
  const p = await component(t)
  await p.evaluate(
    async ({ offscreen, local }) => {
      const c = document.createElement('canvas')
      c.width = 8
      c.height = 6
      window.jpeg = c.toDataURL('image/jpeg')
      window.png = c.toDataURL('image/png')
      window.reads = []
      window.released = 0
      if (offscreen) document.getElementById('app').style.marginTop = '4000px'
      await window.mount('ChatItem.vue', {
        item: {
          type: 'userMessage',
          id: 'synthetic-image',
          text: '正文\n[image]\n[image]\n[image]',
          imageLines: [1, 3],
          clientId: 'fixture',
        },
        ...(local
          ? {
              delivery: {
                state: 'confirmed',
                images: [window.png, window.png],
                releaseImages() {
                  window.released++
                  window.props.delivery.images = undefined
                },
              },
            }
          : {}),
        loadContent: (field, offset, signal) =>
          new Promise((resolve, reject) => window.reads.push({ field, offset, signal, resolve, reject })),
      })
    },
    { offscreen, local },
  )
  const waitRead = (n) => p.waitForFunction((count) => window.reads.length === count, n)
  const retry = button(p, '图片暂不可用 · 重试')
  const thumbs = p.locator('.attachment-thumb')
  const bubble = p.locator('.bubble')
  const loading = p.getByText('加载图片…', { exact: true })
  const finish = (n, indexes = ['jpeg', 'jpeg']) =>
    p.evaluate(
      ([n, keys]) =>
        window.reads[n].resolve({
          images: keys.map((key) => window[key] ?? key),
          text: '',
          nextOffset: null,
        }),
      [n, indexes],
    )
  return { p, waitRead, retry, thumbs, loading, bubble, finish }
}

test('offscreen history images wait for visibility, fetch once and keep literal marker text', async (t) => {
  const { p, waitRead, retry, thumbs, loading, bubble, finish } = await history(t, { offscreen: true })
  await loading.waitFor({ state: 'attached' })
  await tick(p)
  // CHECK image-lazy
  assert.equal(await p.evaluate(() => window.reads.length), 0)
  const box = await loading.boundingBox()
  assert.deepEqual([box.width, box.height], [140, 110])
  await loading.scrollIntoViewIfNeeded()
  await waitRead(1)
  // CHECK image-request
  assert.deepEqual(await p.evaluate(() => window.reads.map((r) => [r.field, r.offset, r.signal.aborted])), [
    ['images', 0, false],
  ])
  await finish(0)
  await thumbs.nth(1).waitFor()
  await gone(loading)
  // CHECK image-marker
  assert.equal((await bubble.textContent()).trim(), '正文\n[image]')
  assert.equal(await retry.count(), 0)
  assert.equal(await bubble.locator('.attachment-controls').count(), 0)
  assert.equal(
    await bubble.locator('.attachment-preview').evaluate((el) => getComputedStyle(el).flexWrap),
    'wrap',
  )
  await p.evaluate(() => window.scrollTo(0, 0))
  await tick(p)
  await thumbs.first().scrollIntoViewIfNeeded()
  await tick(p)
  assert.equal(await p.evaluate(() => window.reads.length), 1)
})

test('partial or unavailable previews keep the valid JPEG and expose explicit retry without a local fallback', async (t) => {
  const { p, waitRead, retry, thumbs, finish } = await history(t)
  await waitRead(1)
  await finish(0, ['jpeg', null, 'png', 'invalid'])
  await thumbs.first().waitFor()
  await retry.waitFor()
  // CHECK image-partial
  assert.equal(await thumbs.count(), 1)
  assert.match(await thumbs.first().locator('img').getAttribute('src'), /^data:image\/jpeg;base64,/)
  await retry.click()
  await waitRead(2)
  await gone(retry)
  assert.ok(await p.evaluate(() => window.reads[0].signal.aborted))
  await p.evaluate(() => window.reads[1].reject(new Error('合成失败')))
  await retry.waitFor()
  // CHECK image-retry-fail
  assert.equal(await thumbs.count(), 1)
  await retry.click()
  await waitRead(3)
  await finish(2)
  await thumbs.nth(1).waitFor()
  // CHECK image-retry
  assert.equal(await retry.count(), 0)
  assert.equal(await p.evaluate(() => window.reads.length), 3)
})

test('a local copy remains until the exact history request returns all slots', async (t) => {
  const { p, waitRead, retry, thumbs, finish } = await history(t, { local: true })
  await waitRead(1)
  await thumbs.nth(1).waitFor()
  const src = () => thumbs.first().locator('img').getAttribute('src')
  await finish(0, ['jpeg', null])
  await tick(p)
  // CHECK image-local
  assert.match(await src(), /^data:image\/png;base64,/)
  assert.equal(await p.evaluate(() => window.released), 0)
  assert.equal(await retry.count(), 0)
  await p.evaluate(() => (window.props.item.clientId = 'next-fixture'))
  await waitRead(2)
  await finish(1)
  await p.waitForFunction(() => window.released === 1)
  // CHECK image-transfer
  assert.match(await src(), /^data:image\/jpeg;base64,/)
  assert.equal(await retry.count(), 0)
})

test('client changes, image marker changes and unmount abort pending reads and reject stale previews', async (t) => {
  const { p, waitRead, retry, thumbs, finish } = await history(t)
  await waitRead(1)
  await p.evaluate(() => (window.props.item.clientId = 'other'))
  await waitRead(2)
  await p.evaluate(() => (window.props.item.imageLines = [3]))
  await waitRead(3)
  await finish(0)
  await finish(1)
  await tick(p)
  // CHECK image-retire
  assert.deepEqual(await p.evaluate(() => window.reads.map((r) => r.signal.aborted)), [true, true, false])
  assert.equal((await thumbs.count()) + (await retry.count()), 0)
  await p.evaluate(() => window.mountedApp.unmount())
  await finish(2, ['jpeg'])
  // CHECK image-unmount
  assert.ok(await p.evaluate(() => window.reads[2].signal.aborted))
  assert.equal(await thumbs.count(), 0)
})

test('attachment echoes require exact operation and image count and retain a ten-image page budget', async (t) => {
  const p = await component(t)
  const data = await p.evaluate(async () => {
    const { useOutgoingMessages } = await import('/src/workspace/outgoingMessages.ts')
    const selection = { target: 'target', epoch: 'current', threadId: 'thread' }
    const reader = {
      selected: Vue.ref(selection),
      transcript: Vue.ref({ turns: [] }),
      chat: Vue.ref(null),
      historyRead: Vue.ref(true),
      inputVerified: Vue.ref(true),
    }
    const archived = Vue.ref(false)
    const scope = Vue.effectScope()
    const m = scope.run(() => useOutgoingMessages(reader, archived))
    const item = (id, count) => ({
      type: 'userMessage',
      id: 'item-' + id,
      clientId: id,
      imageLines: Array.from({ length: count }, (_, i) => i),
      text: '[image]',
    })
    const visible = () => m.visibleBubbles.value.map((row) => [row.operationId, row.images?.length ?? 0])
    const publish = async (...items) => {
      reader.transcript.value = { turns: [{ id: 'turn', items }] }
      await Vue.nextTick()
    }
    const send = (id, count) => {
      const images = Array.from({ length: count }, (_, i) => id + i)
      m.previewMessage(selection, '[image]', {
        textOnly: false,
        message: { kind: 'message', images },
      }).submitted(id, null)
    }
    const entries = []
    send('first', 6)
    const first = item('first', 6)
    await publish({ ...first, clientId: undefined })
    entries.push(m.visibleOutgoing.value.length)
    await publish(first)
    entries.push([m.visibleOutgoing.value.length, visible()])
    send('second', 5)
    const second = item('second', 5)
    await publish(first, second)
    entries.push(visible())
    await publish(first, { ...second, imageLines: [0] })
    entries.push(visible())
    send('third', 4)
    await publish(first, second, item('third', 3))
    entries.push(visible())
    send('last', 2)
    await publish(first, second, item('third', 3), item('last', 2))
    entries.push(visible()[0])
    m.visibleBubbles.value[0].releaseImages()
    entries.push(visible()[0])
    archived.value = true
    entries.push(visible())
    scope.stop()
    return entries
  })
  // CHECK image-match
  assert.equal(data[0], 1)
  assert.deepEqual(data[1], [0, [['first', 6]]])
  // CHECK image-cap
  assert.deepEqual(data[2], [
    ['second', 5],
    ['first', 0],
  ])
  // CHECK image-rebind
  assert.deepEqual(data[3], [
    ['second', 0],
    ['first', 0],
  ])
  assert.deepEqual(data[4], [
    ['third', 0],
    ['second', 0],
    ['first', 0],
  ])
  // CHECK image-release
  assert.deepEqual(data.slice(5), [['last', 2], ['last', 0], []])
})
