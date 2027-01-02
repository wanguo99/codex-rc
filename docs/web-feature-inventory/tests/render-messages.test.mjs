import { active, assert, button, component, emitted, mount, patch, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const dates = { startedAtMs: Date.UTC(2020, 0, 2, 9, 4), completedAtMs: Date.UTC(2020, 0, 2, 9, 6) }
const user = { id: 'u', type: 'userMessage', text: '**按原样**\n[image]', ...dates }
const reply = { id: 'a', type: 'agentMessage', text: '**已处理**\n第二行', ...dates }
async function timeDetails(p) {
  const clock = p.locator('.message-timestamp')
  await clock.click()
  const full = p.locator('.timestamp-full')
  assert.equal(await full.getAttribute('role'), 'status')
  assert.equal(await full.innerText(), await clock.getAttribute('title'))
  assert.match(await full.innerText(), /开始：.*2020.+09:04:00.* · 完成：.+09:06:00/)
  assert.equal(await clock.getAttribute('aria-expanded'), 'true')
  await clock.press('Enter')
  await gone(full)
  assert.equal(await clock.getAttribute('aria-expanded'), 'false')
}
test('W13 用户与 Codex 气泡分别展开消息时间，复制保留 Markdown，反馈独立复位', async (t) => {
  const p = await component(t, { timezoneId: 'UTC' })
  await p.evaluate(() => {
    window.copies = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (value) => copies.push(value) },
    })
  })
  await mount(p, 'ChatItem.vue', { item: user, messageAnchor: 'user-item', match: true })
  // CHECK rend-user
  assert.equal(
    await p.locator('.user.message-match[data-message-key=user-item] .bubble').textContent(),
    user.text,
  )
  assert.equal(await p.locator('.user .markdown-body').count(), 0)
  // CHECK rend-clock-user
  await timeDetails(p)
  const copy = p.getByTitle('复制消息')
  await copy.click()
  // CHECK rend-copy-user
  assert.deepEqual(await p.evaluate(() => copies), [user.text])
  await p.getByText('已复制', { exact: true }).waitFor()
  await p.getByText('复制', { exact: true }).waitFor()
  await mount(p, 'ChatItem.vue', { item: reply, actualModel: 'fixture-model' })
  // CHECK rend-model
  assert.equal(await p.getByTitle('该轮重路由模型：fixture-model').innerText(), 'fixture-model')
  assert.equal(await p.locator('.agent strong').innerText(), '已处理')
  // CHECK rend-clock-reply
  await timeDetails(p)
  await copy.click()
  // CHECK rend-copy-reply
  assert.deepEqual(await p.evaluate(() => copies), [user.text, reply.text])
  await p.evaluate(() => {
    navigator.clipboard.writeText = async () => {
      throw Error('fixture')
    }
    document.execCommand = () => false
  })
  await copy.click()
  // CHECK rend-copy-error
  await p.getByText('复制失败', { exact: true }).waitFor()
  await active(copy)
  await patch(p, { item: { ...reply, text: '' } })
  // CHECK rend-empty
  assert.equal(await p.locator('.message.agent').count(), 0)
})

test('W13 只接受有效生产时间，按当天、跨日、跨年与只有完成时间分别展示', async (t) => {
  const p = await component(t, { timezoneId: 'UTC' })
  await p.clock.setFixedTime(new Date('2026-02-03T16:45:00Z'))
  await mount(p, 'MessageTimestamp.vue', { startedAtMs: Date.UTC(2026, 1, 3, 7, 8) })
  const clock = p.locator('time')
  // CHECK rend-clock-today
  assert.equal(await clock.innerText(), '07:08')
  assert.equal(await clock.getAttribute('datetime'), '2026-02-03T07:08:00.000Z')
  await patch(p, { startedAtMs: Date.UTC(2026, 1, 2, 7, 8) })
  // CHECK rend-clock-month
  assert.match(await clock.innerText(), /^02\D02 07:08$/)
  await patch(p, dates)
  // CHECK rend-clock-year
  assert.match(await clock.innerText(), /^2020\D01\D02 09:04$/)
  await patch(p, { startedAtMs: null })
  // CHECK rend-clock-completed
  assert.match(await clock.innerText(), /^完成 2020/)
  await clock.click()
  assert.doesNotMatch(await p.locator('.timestamp-full').innerText(), /开始/)
  await patch(p, { startedAtMs: dates.completedAtMs })
  assert.doesNotMatch(await p.locator('.timestamp-full').innerText(), /完成/)
  for (const value of [null, Number.NaN, Infinity, 8640000000000001]) {
    await patch(p, { startedAtMs: value, completedAtMs: null })
    // CHECK rend-clock-unknown
    assert.equal(await p.locator('.timestamp-unknown').innerText(), '时间未知')
    assert.equal(await p.locator('button,.timestamp-full').count(), 0)
  }
})

test('W13 历史搜索中的时间入口可展开和收起且不读取原消息', async (t) => {
  const p = await component(t, { ...phone, timezoneId: 'UTC' })
  await p.evaluate(async (stamp) => {
    window.reads = 0
    await window.mount('HistorySearchPanel.vue', {
      threadId: 'thread',
      initialQuery: '示例',
      connected: true,
      findLoaded: () => [],
      searchPage: async () => ({
        scanned: 1,
        partialCount: 0,
        nextCursor: null,
        matches: [{ turnId: 't', itemId: 'a', role: 'agent', excerpt: '示例', ...stamp }],
      }),
      readItem: () => {
        reads++
      },
    })
  }, dates)
  await button(p, '开始搜索').tap()
  // CHECK rend-clock-history
  await timeDetails(p)
  assert.equal(await p.evaluate(() => reads), 0)
})

test('W13 文本节选逐段拼接，重复点击互斥，失败保留原段，卸载撤销并释放查找文本', async (t) => {
  const p = await component(t)
  await p.evaluate(async (item) => {
    window.reads = []
    await window.mount(
      'ChatItem.vue',
      {
        item: { ...item, status: 'inProgress', truncatedText: true },
        messageAnchor: 'turn-item',
        loadContent: (field, offset, signal) =>
          new Promise((resolve, reject) => {
            reads.push([field, offset])
            window.respond = resolve
            window.fail = () => reject(Error('合成读取失败'))
            window.lastSignal = signal
          }),
      },
      {},
      ['expandedText'],
    )
  }, reply)
  const more = button(p, '加载完整文本')
  // CHECK rend-no-expand
  assert.equal(await more.count(), 0)
  await p.evaluate(() => {
    window.props.item.status = 'completed'
  })
  await more.click()
  // CHECK rend-expanding
  assert.ok(await more.isDisabled())
  await more.evaluate((el) => el.click())
  assert.equal(await p.evaluate(() => reads.length), 1)
  await p.evaluate(() => respond({ text: '**完整段一**', nextOffset: 8 }))
  await p.locator('.agent strong').getByText('完整段一').waitFor()
  await more.click()
  await p.evaluate(() => fail())
  // CHECK rend-expand-failed
  await p.getByText('合成读取失败').waitFor()
  assert.ok(await more.isEnabled())
  assert.equal(await p.locator('.agent strong').innerText(), '完整段一')
  await more.click()
  await p.evaluate(() => respond({ text: '\n\n完整段二', nextOffset: null }))
  // CHECK rend-expand-pages
  assert.deepEqual(await p.evaluate(() => reads), [
    ['text', 0],
    ['text', 8],
    ['text', 8],
  ])
  await gone(more)
  assert.equal(await p.locator('.content-truncated').count(), 0)
  const expanded = [
    ['expandedText', 'turn-item', '**完整段一**'],
    ['expandedText', 'turn-item', '**完整段一**\n\n完整段二'],
  ]
  assert.deepEqual(await emitted(p), expanded)
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK rend-expand-unmount
  assert.deepEqual(await emitted(p), [...expanded, ['expandedText', 'turn-item']])
  assert.ok(await p.evaluate(() => lastSignal.aborted))
})

test('W13 用户节选按当前会话、轮次和偏移续读，已展开正文可复制', () =>
  workbench(
    async ({ page: p, open, chat }) => {
      const calls = []
      await p.route('**/targets/east/threads/shared/transcript?*', (route) =>
        route.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            epoch: 'east-epoch',
            nextCursor: null,
            turns: [
              {
                id: 'turn',
                status: 'completed',
                items: [{ ...user, text: '用户长文预览', truncatedText: true }],
              },
            ],
          },
        }),
      )
      await p.route('**/targets/east/threads/shared/items/u?*', (route) => {
        const query = new URL(route.request().url()).searchParams
        calls.push(Object.fromEntries(query))
        return route.fulfill({
          json: {
            text: calls.length === 1 ? '用户正文' : '后段',
            nextOffset: calls.length === 1 ? 4 : null,
            totalLength: 6,
          },
        })
      })
      await p.evaluate(() => {
        Object.defineProperty(navigator, 'clipboard', {
          configurable: true,
          value: {
            writeText: async (text) => {
              window.copied = text
            },
          },
        })
      })
      await open()
      const more = button(chat, '加载完整文本')
      await more.click()
      await chat.getByText('用户正文', { exact: true }).waitFor()
      await more.click()
      await chat.getByText('用户正文后段', { exact: true }).waitFor()
      // CHECK rend-expand-user
      assert.deepEqual(
        calls,
        ['0', '4'].map((offset) => ({ turnId: 'turn', field: 'text', archived: 'false', offset })),
      )
      await chat.getByTitle('复制消息').click()
      assert.equal(await p.evaluate(() => window.copied), '用户正文后段')
    },
    { holdVersions: () => true },
  ))

test('W13 历史图片近屏加载，缺失项可重试，切换原消息时丢弃旧响应，成功后释放临时图片', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(async (item) => {
    const root = document.querySelector('#app')
    root.style.marginTop = '6000px'
    window.jpeg = document.createElement('canvas').toDataURL('image/jpeg')
    window.reads = []
    window.releases = 0
    await window.mount('ChatItem.vue', {
      item: { ...item, clientId: 'a', text: '[image]\n[image]\n末尾文本\n[image]', imageLines: [1, 3] },
      delivery: {
        state: 'confirmed',
        releaseImages: () => {
          releases++
        },
      },
      loadContent: (field, offset, signal) =>
        new Promise((resolve) => reads.push({ resolve, signal, field, offset })),
    })
  }, user)
  const bubble = p.locator('.user .bubble')
  await tick(p)
  // CHECK rend-img-lazy
  assert.equal(await p.evaluate(() => reads.length), 0)
  await bubble.scrollIntoViewIfNeeded()
  await p.waitForFunction(() => reads.length === 1)
  assert.equal(await p.evaluate(() => reads[0].field), 'images')
  assert.equal(await p.evaluate(() => reads[0].offset), 0)
  // CHECK rend-img-lines
  assert.match(await bubble.textContent(), /^\[image\]\n末尾文本加载图片/)
  await p.evaluate(() => reads[0].resolve({ images: [jpeg, 'data:image/png;base64,AA=='] }))
  const retry = button(p, '图片暂不可用 · 重试')
  await retry.waitFor()
  await bubble.getByRole('img').first().waitFor()
  // CHECK rend-img-partial
  assert.equal(await bubble.getByRole('img').count(), 1)
  assert.equal(await p.evaluate(() => releases), 0)
  await retry.tap()
  await p.waitForFunction(() => reads.length === 2)
  await p.evaluate(() => {
    window.props.item.clientId = 'b'
  })
  await p.waitForFunction(() => reads.length === 3)
  // CHECK rend-img-cancel
  assert.ok(await p.evaluate(() => reads[1].signal.aborted))
  await p.evaluate(() => reads[1].resolve({ images: [jpeg, jpeg] }))
  assert.equal(await p.evaluate(() => releases), 0)
  await p.evaluate(() => reads[2].resolve({ images: [jpeg, jpeg] }))
  await button(p, '查看会话图片 2').waitFor()
  // CHECK rend-img-complete
  assert.equal(await p.evaluate(() => releases), 1)
  assert.equal(await retry.count(), 0)
  await p.evaluate(() => {
    window.props.item.imageLines = []
    window.props.delivery.images = [jpeg, jpeg]
  })
  // CHECK rend-img-local
  assert.equal(await bubble.evaluate((el) => el.textContent), '[image]\n[image]')
})

test('W13 内容格式错误由适配器拒绝，正文偏移校验与执行输出区分', async (t) => {
  const p = await component(t)
  const values = await p.evaluate(async () => {
    const { normalizeItemContent } = await import('/src/types.ts')
    return [
      { text: '有正文' },
      { text: 1 },
      { text: '', nextOffset: -1 },
      { text: '', nextOffset: 0.2 },
      { text: '', nextOffset: 0 },
    ].map((item) => {
      try {
        return normalizeItemContent(item).nextOffset
      } catch (e) {
        return e.message
      }
    })
  })
  // CHECK rend-content-format
  assert.deepEqual(values, [null, ...Array(3).fill('执行记录内容格式不兼容。'), 0])
})
