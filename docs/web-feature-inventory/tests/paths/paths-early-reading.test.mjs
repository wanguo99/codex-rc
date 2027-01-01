import { assert, button, field, focused, fromProject, test } from '../harness.mjs'
import { gone, phone, tick, workbench } from '../workbench.mjs'

const { sendLiveFrame } = await fromProject('tests/live-transcript.mjs')
const transcript = '**/targets/east/threads/shared/transcript*'
const item = (id, text) => ({ id, text, type: 'agentMessage' })
const turn = (items) => ({ id: 'turn', status: 'completed', items })
const response = (items) => ({
  targetId: 'east',
  epoch: 'east-epoch',
  threadId: 'shared',
  nextCursor: null,
  turns: [turn(items)],
})
const distance = (pane) => pane.evaluate((n) => n.scrollHeight - n.clientHeight - n.scrollTop)
const follows = (pane) => pane.evaluate((n) => n.classList.contains('follow-latest'))

for (const mode of ['archive', 'ordinary', 'earlier']) {
  test('slider endpoints stay relative to the reply, with following at the tail only ' + mode, () =>
    workbench(
      async ({ page: p, open, chat, statusFilter }) => {
        const archived = mode === 'archive'
        const long = item('reply', Array.from({ length: 120 }, (_, i) => '当前回答 ' + i).join('\n\n'))
        const rows = [long]
        if (mode === 'earlier') rows.push(item('later', '后续内容\n\n'.repeat(24)))
        const reads = []
        const path = archived ? '**/targets/west/threads/created-1/transcript*' : transcript
        await p.route(path, (route) => {
          reads.push(new URL(route.request().url()).searchParams.get('cursor'))
          const json = response(rows)
          json.turns[0].hasActivity = false
          if (archived) Object.assign(json, { targetId: 'west', epoch: 'west-epoch', threadId: 'created-1' })
          return route.fulfill({ json })
        })
        if (archived) await statusFilter.selectOption('archived')
        await open(archived ? '归档样例' : '项目 A')
        const reply = chat.locator('.message.agent').first()
        await p.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 1200)
        await p.evaluate(() => document.fonts.ready)
        await tick(p)
        await reply.evaluate((row) => {
          const pane = row.closest('.transcript')
          pane.dispatchEvent(new WheelEvent('wheel', { deltaY: -500 }))
          pane.scrollTop += row.getBoundingClientRect().top - pane.getBoundingClientRect().top + 500
          pane.dispatchEvent(new Event('scroll'))
        })
        const slider = p.getByRole('slider', { name: '当前回复阅读进度' })
        await slider.press('Home')
        await tick(p)
        // CHECK path-early-slider-home
        assert.equal(await slider.getAttribute('aria-valuenow'), '0')
        assert.equal(await slider.getAttribute('aria-valuetext'), '0%')
        assert.ok(Math.abs((await reply.boundingBox()).y - (await chat.boundingBox()).y - 8) < 2)
        assert.equal(await follows(chat), false)
        await slider.press('End')
        await tick(p)
        // CHECK path-early-slider-end
        assert.equal(await slider.getAttribute('aria-valuenow'), '100')
        assert.equal(await slider.getAttribute('aria-valuetext'), '100%')
        const tail = await distance(chat)
        assert.equal(tail < 40, archived, 'mode=' + mode + ' tail=' + tail)
        assert.equal(await follows(chat), tail < 40)
        assert.equal(await button(p, '跳到最新消息').count(), tail < 40 ? 0 : 1)
        assert.deepEqual(reads, [null])
      },
      { holdVersions: () => true },
      (ctx) => {
        if (mode === 'archive')
          ctx.created.push({ target: 'west', archived: true, thread: ctx.row('created-1', '归档样例') })
      },
    ),
  )
}

test('desktop jump checks the head page immediately and clears the unseen marker before the reply', () =>
  workbench(async ({ page: p, chat, open, controls, commandWrites }) => {
    await open()
    await controls.waitForLiveSelection('east', 'shared')
    await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await p.evaluate(() => document.fonts.ready)
    await tick(p)
    await chat.evaluate((el) => {
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: -300 }))
      el.scrollTop -= 300
      el.dispatchEvent(new Event('scroll'))
    })
    const latest = button(p, '跳到最新消息')
    await latest.waitFor()
    const tail = item('reply', '项目 A 最近消息')
    const incoming = item('incoming', '后续片段')
    sendLiveFrame(controls, true, [turn([tail, incoming])])
    await latest.filter({ hasText: /1 条新消息/ }).waitFor()
    const held = Promise.withResolvers()
    const reads = []
    await p.route(transcript, async (r) => {
      reads.push(new URL(r.request().url()).searchParams.get('cursor'))
      await held.promise
      await r.fallback()
    })
    const refreshed = p.waitForResponse(transcript)
    try {
      await Promise.all([p.waitForRequest(transcript), latest.click()])
      await gone(latest)
      await tick(p)
      // CHECK path-early-jump-held
      assert.equal(await follows(chat), true)
      assert.ok((await distance(chat)) < 2)
      assert.equal(
        await p
          .locator('.transcript-jumps')
          .getByText(/条新消息/)
          .count(),
        0,
      )
      assert.deepEqual(reads, [null])
    } finally {
      held.resolve()
    }
    await refreshed
    await tick(p)
    sendLiveFrame(controls, false, [turn([item('last', '跟随测试句')])])
    await chat.getByText('跟随测试句', { exact: true }).waitFor()
    await tick(p)
    // CHECK path-early-jump-after
    assert.ok((await distance(chat)) < 2)
    assert.equal(await latest.count(), 0)
    assert.equal(commandWrites.length, 0)
  }))

test('a live first item removes the opening placeholder before the held HTTP transcript finishes', () =>
  workbench(async ({ page: p, chat, open, controls }) => {
    const held = Promise.withResolvers()
    let finished = false
    await p.route(transcript, async (route) => {
      await held.promise
      finished = true
      await route.fallback()
    })
    try {
      await open()
      const loading = chat.getByText('正在读取消息…', { exact: true })
      await loading.waitFor()
      await controls.waitForLiveSelection('east', 'shared')
      sendLiveFrame(controls, true, [turn([item('first', '抢先到达的实时消息')])])
      await chat.getByText('抢先到达的实时消息', { exact: true }).waitFor()
      // CHECK path-early-read-live-first
      assert.equal(await loading.count(), 0)
      assert.equal(finished, false)
    } finally {
      held.resolve()
    }
  }))

test('clicking details hands off focus and identifies the selected device and working directory', () =>
  workbench(async ({ page: p, open, a }) => {
    await open()
    const more = button(p, '当前会话更多操作')
    await more.click()
    const menu = p.getByRole('dialog', { name: '会话管理' })
    await button(menu, '展开全部操作').click()
    await button(menu, '会话详情').click()
    const dialog = p.getByRole('dialog', { name: '会话详情' })
    await dialog.getByText('任务目标与子会话', { exact: true }).waitFor()
    await tick(p)
    // CHECK path-early-details-identity
    assert.equal(await menu.count(), 0)
    assert.ok(await focused(button(dialog, '关闭会话详情')))
    assert.equal(await dialog.locator('.dialog-body > strong').innerText(), a.title)
    assert.equal(await dialog.locator('.dialog-body > p').innerText(), 'east · ' + a.cwd)
    assert.equal(await button(dialog, '目标/子会话').getAttribute('aria-pressed'), 'true')
    assert.equal(await button(dialog, '概览').getAttribute('aria-pressed'), 'false')
  }))

test('search in phone reading mode advances and wraps between distinct messages while preserving the draft', () =>
  workbench(async ({ page: p, open, chat, input, commandWrites }) => {
    await p.route(transcript, (r) =>
      r.fulfill({
        json: response([item('first', '目标词 甲'), item('other', '唯一内容'), item('end', '目标词 乙')]),
      }),
    )
    await open()
    await chat.getByText('目标词 乙', { exact: true }).waitFor()
    await input.fill('原始输入')
    await button(p, '当前会话更多操作').tap()
    await button(p.getByRole('dialog', { name: '会话管理' }), '查找消息').tap()
    const q = field(p, '查找已加载消息')
    await q.fill('唯一内容')
    await chat.locator('.message-match').getByText('唯一内容').waitFor()
    await q.blur()
    await chat.tap({ position: { x: 3, y: 30 } })
    await gone(input)
    await q.fill('目标词')
    const status = p.locator('.message-search').getByRole('status')
    await status.getByText('2 / 2', { exact: true }).waitFor()
    // CHECK path-early-read-recount
    assert.match(await chat.locator('.message-match').innerText(), /目标词 乙/)
    for (const [pos, word] of [
      ['1 / 2', '甲'],
      ['2 / 2', '乙'],
    ]) {
      await q.press('Enter')
      await status.getByText(pos, { exact: true }).waitFor()
      // CHECK path-early-read-wrap
      assert.ok((await chat.locator('.message-match').innerText()).includes('目标词 ' + word))
      assert.ok(await p.locator('.workspace.chat-reading').isVisible())
      assert.equal(commandWrites.length, 0)
    }
    await q.press('Escape')
    await p.keyboard.press('Escape')
    await input.waitFor()
    assert.equal(await input.inputValue(), '原始输入')
  }, phone))
