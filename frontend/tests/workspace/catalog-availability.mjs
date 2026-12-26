import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'
import {
  assertDelayedConfirmation,
  assertForegroundScopeChange,
  assertIndependentReadRetry,
} from './multi-device.mjs'
import {
  assertAccessLost,
  assertAnswerDraft,
  assertHistoryPressure,
  assertLateIndexFailure,
  assertPersistentPressure,
  assertTransientPressure,
} from './read-pressure.mjs'

test('MD0: phone confirmation preserves the desktop draft and other approval', assertDelayedConfirmation)
test('A8: cancelling mobile history does not cancel the desktop Retry-After', assertIndependentReadRetry)
for (const width of [375, 1280])
  for (const change of ['revocation', 'epoch'])
    test(`A7: foreground ${change} discards stale reads and isolates drafts ${width}`, () =>
      assertForegroundScopeChange(width, change))

test('catalog pressure: pending retry respects the delay and disables approval until verified', () =>
  loggedIn(assertTransientPressure))
test('catalog pressure: repeated failures name the device and live recovery clears the warning', () =>
  loggedIn(assertPersistentPressure))
test('catalog pressure: a late catalog error cannot undo a newer verified index', () =>
  loggedIn(assertLateIndexFailure))
test('catalog pressure: throttled history retains active rows and already loaded pages', () =>
  loggedIn(assertHistoryPressure))
test('catalog pressure: question details retry and unsent text survives an index outage', () =>
  loggedIn(assertAnswerDraft))
test('catalog pressure: access denial removes the affected target and its pending actions', () =>
  loggedIn(assertAccessLost))

test('catalog: active rows and paginated saved rows remain distinct', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites, deviceFilter, statusFilter }) => {
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    await sessionRow('历史项目').waitFor()
    await sessionRow('历史项目').locator('.avatar-status.cold').waitFor()
    await statusFilter.selectOption('loaded')
    await sessionRow('历史项目').waitFor({ state: 'detached' })
    await sessionRow('项目 A').waitFor()
    await sessionRow('项目 B').waitFor()
    await deviceFilter.selectOption('east')
    await sessionRow('项目 B').waitFor({ state: 'detached' })
    await deviceFilter.selectOption('')
    await sessionRow('项目 B').waitFor()
    await sessionRow('历史项目').waitFor()
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('catalog: visible unloaded rows show authoritative message time without resuming', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites, reads }) => {
    await page.getByLabel('会话排序', { exact: true }).selectOption('message-recent')
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    const cold = sessionRow('历史项目')
    await cold.waitFor()
    await cold.scrollIntoViewIfNeeded()
    const clock = cold.locator('.time time')
    await clock.waitFor()
    assert.equal(await clock.getAttribute('datetime'), new Date(1700000000 * 1000).toISOString())
    await cold.locator('.avatar-status.cold').waitFor()
    await page.setViewportSize({ width: 390, height: 844 })
    await cold.scrollIntoViewIfNeeded()
    await clock.waitFor()
    assert.equal(await clock.getAttribute('datetime'), new Date(1700000000 * 1000).toISOString())
    assert.equal(lifecycleWrites.length, 0)
    assert.equal(reads.filter((path) => path.includes('/older-id/message-time')).length, 1)
    assert.equal(reads.filter((path) => path.includes('/older-id/transcript')).length, 0)
  })
})

test('catalog: offscreen paginated history joins both input and message orders on mobile and desktop', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, row, versions, a, a2, b, lifecycleWrites, reads } = ctx
    ctx.updateAttention(false, undefined, false)
    const base = 1700000000
    const times = (input, message) => ({ lastInputAt: base + input, lastMessageAt: base + message })
    Object.assign(a, times(40, 60))
    Object.assign(a2, times(10, 20))
    Object.assign(b, times(30, 70))
    await loginWorkspace(ctx)
    await page.setViewportSize({ width: 390, height: 690 })
    const scope = { targetId: 'west', epoch: versions.west.epoch }
    let lastReply = 80
    const history = (id, title, extra = {}) => ({
      ...row(id, title),
      attached: false,
      status: 'notLoaded',
      cwd: '/fixture/archive',
      ...extra,
    })
    await page.route('**/targets/west/threads?*', (route) => {
      if (new URL(route.request().url()).searchParams.get('cursor') !== 'older') return route.fallback()
      return route.fulfill({
        json: {
          ...scope,
          loadedIds: [],
          loadedComplete: true,
          nextCursor: null,
          threads: [
            ...Array.from({ length: 12 }, (_, i) => history('f' + i, '合成记录 ' + i, times(5, 15))),
            history('indexed', '目录索引', { recencyAt: base + 1 }),
            history('missing', '时间未知', { updatedAt: base + 1000 }),
            history('saved', '历史项目', { updatedAt: base + lastReply }),
          ],
        },
      })
    })
    const lookedUp = []
    await page.route('**/targets/west/threads/*/message-time?*', (route) => {
      const threadId = new URL(route.request().url()).pathname.split('/').at(-2)
      lookedUp.push(threadId)
      const stamps = {
        saved: times(20, lastReply),
        indexed: times(1, 90),
        missing: { lastInputAt: null, lastMessageAt: null },
      }
      return route.fulfill({ json: { ...scope, threadId, ...stamps[threadId] } })
    })
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    const order = async (expected) => {
      await page.waitForFunction((titles) => {
        const names = [...document.querySelectorAll('.thread-entry .session-title-text')]
          .map((el) => el.textContent)
          .filter((name) => !name.startsWith('合成记录'))
        return JSON.stringify(names) === JSON.stringify(titles)
      }, expected)
    }
    const sort = page.getByLabel('会话排序', { exact: true })
    await order(['项目 A', '项目 B', '历史项目', '辅助项目', '目录索引', '时间未知'])
    const checkClock = async (title, offset, label) => {
      const clock = sessionRow(title).locator('.time')
      assert.equal(
        await clock.locator('time').getAttribute('datetime'),
        new Date((base + offset) * 1000).toISOString(),
      )
      assert.ok((await clock.getAttribute('aria-label')).startsWith(label))
    }
    await checkClock('项目 A', 40, '最后输入')
    await checkClock('历史项目', 20, '最后输入')
    await checkClock('目录索引', 1, '输入排序参考')
    assert.equal(lookedUp.includes('indexed'), false, 'indexed input requires no offscreen read')
    await sort.selectOption('message-recent')
    await order(['目录索引', '历史项目', '项目 B', '项目 A', '辅助项目', '时间未知'])
    assert.equal(
      await sessionRow('目录索引').locator('time').getAttribute('datetime'),
      new Date((base + 90) * 1000).toISOString(),
    )
    await page.setViewportSize({ width: 1280, height: 820 })
    await sort.selectOption('message-oldest')
    await order(['辅助项目', '项目 A', '项目 B', '历史项目', '目录索引', '时间未知'])
    await checkClock('项目 A', 60, '最后消息')
    await sort.selectOption('oldest')
    await order(['目录索引', '辅助项目', '历史项目', '项目 B', '项目 A', '时间未知'])
    await checkClock('项目 A', 40, '最后输入')
    await sort.selectOption('directory')
    // /fixture/archive precedes /fixture/project in a single, ungrouped list.
    const directoryOrder = await page.locator('.thread-entry .session-title-text').allTextContents()
    assert.equal(directoryOrder.length, 18)
    assert.deepEqual(directoryOrder.slice(-3), ['项目 A', '项目 B', '辅助项目'])
    assert.equal(await page.locator('.folder-section, .folder-header').count(), 0)
    await checkClock('项目 A', 40, '最后输入')
    await sort.selectOption('message-recent')
    await page.locator('.thread-entry').first().getByText('目录索引', { exact: true }).waitFor()
    assert.deepEqual(lookedUp.sort(), ['indexed', 'missing', 'saved'])
    assert.equal(await sessionRow('时间未知').locator('.time').innerText(), '—')
    lastReply = 100
    versions.west.revision++
    ctx.publish()
    await page.locator('.thread-entry').first().getByText('历史项目', { exact: true }).waitFor()
    assert.equal(await page.locator('.thread-entry').count(), 18)
    assert.deepEqual(lookedUp.sort(), ['indexed', 'missing', 'saved', 'saved'])
    assert.equal(lifecycleWrites.length, 0)
    assert.equal(reads.filter((path) => /\/(saved|indexed|missing)\/transcript/.test(path)).length, 0)
  })
})
