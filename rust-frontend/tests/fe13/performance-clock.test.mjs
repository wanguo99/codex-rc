import assert from 'node:assert/strict'
import test from 'node:test'
import { briefTime, messageTime, sessionTime } from '../../src/conversationTime.ts'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

test('FE13.13: a render shares each time format and releases its local time zone afterwards', async () => {
  const native = Intl.DateTimeFormat
  let created = 0
  Intl.DateTimeFormat = new Proxy(native, {
    construct(target, args) {
      created++
      return Reflect.construct(target, args)
    },
  })
  try {
    const render = (i) => {
      const date = new Date(Date.UTC(2001, 2, 8, 13, i))
      briefTime(date)
      briefTime(date, true)
      sessionTime(date)
      messageTime(date)
    }
    for (let i = 0; i < 500; i++) render(i)
    assert.equal(created, 5)
    await Promise.resolve()
    render(0)
    assert.equal(created, 10)
  } finally {
    Intl.DateTimeFormat = native
  }
})

// Use the browser's previous locale methods as an independent reference, including
// local midnight, timezone names and separators, which vary across engines.
function expectedTimes({ start, end, today }) {
  const short = (ms, includeYear = false) => {
    const date = new Date(ms)
    const clock = date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
    if (ms === today) return clock
    const day = date.toLocaleDateString('zh-CN', {
      ...(includeYear ? { year: 'numeric' } : {}),
      month: '2-digit',
      day: '2-digit',
    })
    return day + ' ' + clock
  }
  const exact = (ms) =>
    new Date(ms).toLocaleString('zh-CN', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
      timeZoneName: 'short',
    })
  return {
    session: short(start),
    today: short(today),
    todayTitle: '最后输入时间：' + new Date(today).toLocaleString('zh-CN', { hour12: false }),
    sessionTitle: '最后输入时间：' + new Date(start).toLocaleString('zh-CN', { hour12: false }),
    started: short(start, true),
    startedTitle: '开始：' + exact(start) + ' · 完成：' + exact(end),
    completed: '完成 ' + short(today),
    completedTitle: '完成：' + exact(today),
  }
}

async function assertTime(locator, ms, label, title) {
  const clock = locator.locator('time')
  await clock.waitFor()
  assert.equal(await clock.getAttribute('datetime'), new Date(ms).toISOString())
  assert.equal(await clock.textContent(), label)
  assert.equal(await locator.getAttribute('title'), title)
  assert.equal(await locator.getAttribute('aria-label'), title)
}

test('FE13.13: list and message clocks retain distinct dates, precise labels and unknown time', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, a, a2 } = ctx
    const today = Date.UTC(2026, 7, 4, 13, 45)
    const start = Date.UTC(2024, 10, 3, 8, 59, 58)
    const end = start + 7654
    await page.clock.setFixedTime(new Date(today))
    ctx.updateAttention(false, undefined, false)
    a.lastInputAt = start / 1000
    a2.lastInputAt = today / 1000
    await page.route('**/targets/east/threads/shared/transcript*', (route) =>
      route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: ctx.versions.east.epoch,
          nextCursor: null,
          turns: [
            {
              id: 'clock',
              status: 'completed',
              items: [
                { id: 'one', type: 'userMessage', text: '合成开始', startedAtMs: start, completedAtMs: end },
                { id: 'two', type: 'agentMessage', text: '合成完成', completedAtMs: today },
                { id: 'three', type: 'agentMessage', text: '合成未知' },
              ],
            },
          ],
        },
      }),
    )
    await loginWorkspace(ctx)
    const ref = await page.evaluate(expectedTimes, { start, end, today })
    const row = sessionRow('项目 A')
    await assertTime(row.locator('.time'), start, ref.session, ref.sessionTitle)
    await assertTime(sessionRow('辅助项目').locator('.time'), today, ref.today, ref.todayTitle)
    await row.locator('.thread-row').click()
    const message = (text) => page.locator('.message').filter({ hasText: text })
    const first = message('合成开始')
    const button = first.locator('.message-timestamp')
    await assertTime(button, start, ref.started, ref.startedTitle)
    await button.press('Enter')
    assert.equal(await button.getAttribute('aria-expanded'), 'true')
    assert.equal(await button.evaluate((el) => el === document.activeElement), true)
    assert.equal(await first.getByRole('status').textContent(), ref.startedTitle)
    await button.press('Space')
    assert.equal(await button.getAttribute('aria-expanded'), 'false')
    assert.equal(await button.evaluate((el) => el === document.activeElement), true)
    assert.equal(await first.getByRole('status').count(), 0)
    await assertTime(
      message('合成完成').locator('.message-timestamp'),
      today,
      ref.completed,
      ref.completedTitle,
    )
    const missing = message('合成未知').locator('.timestamp-unknown')
    assert.equal(await missing.textContent(), '时间未知')
    assert.equal(await missing.getAttribute('title'), 'Codex 未提供该消息的准确时间')
    assert.equal(await message('合成未知').locator('time').count(), 0)
  })
})

test('FE13.13: observe a visible clock only while history can supply its time', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, a, a2, versions, sessionRow, statusFilter, reads } = ctx
    ctx.updateAttention(false, undefined, false)
    await page.addInitScript(() => {
      window.clockObservers = new Set()
      window.IntersectionObserver = class extends IntersectionObserver {
        observe(el) {
          if (el.classList.contains('time')) window.clockObservers.add(this)
          super.observe(el)
        }
        disconnect() {
          window.clockObservers.delete(this)
          super.disconnect()
        }
      }
    })
    // Keep the same row in the history response when it leaves the active projection.
    await page.route('**/targets/east/threads?*', (route) => {
      if (new URL(route.request().url()).searchParams.get('archived') === 'true') return route.fallback()
      return route.fulfill({
        json: {
          targetId: 'east',
          epoch: versions.east.epoch,
          threads: [a, a2],
          loadedIds: a.attached ? [a.id, a2.id] : [a2.id],
          loadedComplete: true,
          nextCursor: null,
        },
      })
    })
    await loginWorkspace(ctx)
    await page.getByLabel('会话排序', { exact: true }).selectOption('title-asc')
    const row = sessionRow(a.title)
    const readsOfClock = () => reads.filter((path) => path.includes('/east/threads/shared/message-time'))
    const observing = () => page.evaluate(() => window.clockObservers.size)
    assert.equal(await observing(), 0)
    assert.equal(readsOfClock().length, 0)
    async function changeStatus(status) {
      a.status = status
      a.attached = status !== 'notLoaded'
      a.updatedAt++
      versions.east.revision++
      await page.getByRole('button', { name: '扫描会话', exact: true }).click()
    }

    await changeStatus('notLoaded')
    const time = row.locator('.time time')
    await time.waitFor()
    assert.equal(await time.getAttribute('datetime'), new Date(1700000000 * 1000).toISOString())
    assert.equal(await observing(), 1)
    assert.equal(readsOfClock().length, 1)
    await changeStatus('idle')
    await time.waitFor({ state: 'detached' })
    await row.locator('.time').waitFor()
    assert.equal(await observing(), 0)

    await changeStatus('notLoaded')
    await time.waitFor()
    assert.equal(await observing(), 1)
    assert.equal(readsOfClock().length, 2)
    await statusFilter.selectOption('loaded')
    await row.waitFor({ state: 'detached' })
    assert.equal(await observing(), 0)
    ctx.created.push({
      target: 'west',
      archived: true,
      thread: { ...ctx.row('created-1', '归档时钟'), attached: false },
    })
    await statusFilter.selectOption('archived')
    await sessionRow('归档时钟').locator('.time time').waitFor()
    assert.equal(await observing(), 1)
    assert.equal(reads.filter((path) => path.includes('/west/threads/created-1/message-time')).length, 1)
    assert.equal(ctx.lifecycleWrites.length, 0)
  })
})
