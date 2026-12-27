import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const east = '**/targets/east/threads/shared/'
const control = east + 'control'
const historyPath = east + 'transcript?*'
const cached = '东区原有正文仅限原授权'
const older = '东区上页阅读位置'
const latest = '东区后台核验后的新消息'
const west = '项目 B 最近消息'
const message = (id, text) => ({ id, type: 'userMessage', text })
const turn = (id, items) => ({ id, status: 'completed', hasActivity: false, items })
const previous = turn(
  'earlier',
  Array.from({ length: 12 }, (_, i) => message('older-' + i, older + i)),
)
const current = turn('turn', [
  message('input', cached),
  ...Array.from({ length: 12 }, (_, i) => message('item-' + i, '最近一页内容 ' + i)),
])
const update = turn('update', [message('fresh', latest)])

async function paint(page) {
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  )
}

// Both targets expose the same native thread ID. The second east open has two
// independent gates so neither a cache hit nor an authorization denial can be
// mistaken for a normal network render.
function scenario(mode) {
  return withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, versions, preferences, targets, publish, showSessionList } = ctx
      ctx.updateAttention(false, undefined, false)
      page.setDefaultTimeout(15000)
      const transcript = page.locator('.transcript')
      const exact = (text) => transcript.getByText(text, { exact: true })
      const open = async (title) => {
        await showSessionList()
        await sessionRow(title).locator('.thread-row').click()
      }
      const allowControl = Promise.withResolvers()
      const allowHistory = Promise.withResolvers()
      const controlDenied = mode === 'control denied' || mode === 'control forbidden with fresh history'
      let second = false
      const eastRevision = () => targets.find((item) => item.id === 'east').configRevision
      const newerRevision = mode === 'newer control configuration' ? eastRevision() + 1 : undefined
      // /targets first reports the new revision to readCommandControl. The
      // mismatch schedules a catalog refresh even without a workspace event.
      if (newerRevision !== undefined) {
        await page.route('**/api/v2/targets', (route) => {
          if (!second || route.request().method() !== 'GET') return route.fallback()
          const items = targets.map((target) =>
            target.id === 'east' ? { ...target, configRevision: newerRevision } : target,
          )
          return route.fulfill({ json: { items } })
        })
      }
      let historyReads = 0
      let olderReads = 0
      await page.route(control, async (route) => {
        if (!second) return route.fallback()
        await allowControl.promise
        if (controlDenied) return route.fulfill({ status: 403, json: { detail: 'Synthetic denial' } })
        return route.fallback()
      })
      await page.route(historyPath, async (route) => {
        const cursor = new URL(route.request().url()).searchParams.get('cursor')
        if (cursor) {
          assert.equal(cursor, 'earlier')
          olderReads++
        }
        const returning = second
        if (returning) {
          historyReads++
          await allowHistory.promise
          if (mode.endsWith('denied'))
            return route.fulfill({ status: 403, json: { detail: 'Synthetic denial' } })
        }
        const turns = cursor
          ? [previous]
          : !returning
            ? [current]
            : mode === 'hit'
              ? [current, update]
              : [update]
        return route.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            epoch: versions.east.epoch,
            turns,
            nextCursor: !cursor && (!returning || mode === 'hit') ? 'earlier' : null,
          },
        })
      })
      try {
        await loginWorkspace(ctx)
        await open('项目 A')
        await exact(cached).waitFor()
        await page.locator('.attach-button:enabled').waitFor()
        const bound = (revision = eastRevision()) =>
          page.waitForFunction(
            ({ account, epoch, revision }) => {
              const opened = history.state?.codexRcOpenSession
              return (
                opened?.target === 'east' &&
                opened.threadId === 'shared' &&
                opened.account === account &&
                opened.epoch === epoch &&
                opened.revision === revision
              )
            },
            {
              account: preferences.east.scope,
              epoch: versions.east.epoch,
              revision,
            },
          )
        await bound()
        if (mode === 'hit') {
          await page.getByRole('button', { name: '加载更早消息', exact: true }).evaluate((el) => el.click())
          await exact(older + '3').waitFor()
          await paint(page)
          await transcript.evaluate((el) => {
            el.dispatchEvent(new WheelEvent('wheel', { deltaY: -100 }))
            el.scrollTop = 320
            el.dispatchEvent(new Event('scroll'))
          })
          await page.waitForFunction(() =>
            history.state?.codexRcReadingPositions?.some((entry) => entry.mark?.turn === 'earlier'),
          )
        }
        await open('项目 B')
        await exact(west).waitFor()
        assert.equal(await exact(cached).count(), 0)
        assert.equal(await exact(older + '3').count(), 0)

        let title = '项目 A'
        if (mode === 'reload') {
          assert.equal(
            await page.evaluate(
              (token) => JSON.stringify([history.state, localStorage, sessionStorage]).includes(token),
              cached,
            ),
            false,
          )
          await page.reload()
          await exact(west).waitFor()
        } else if (mode === 'epoch' || mode === 'configuration') {
          if (mode === 'epoch') versions.east.epoch = 'east-next-epoch'
          else targets.find((item) => item.id === 'east').configRevision++
          title = ctx.a.title = '东区新配置'
          versions.east.revision++
          publish()
          await sessionRow(title).waitFor()
        } else if (mode === 'account') {
          const changed = page.waitForResponse(
            (res) => res.url().endsWith('/targets/east/preferences') && res.request().method() === 'GET',
          )
          preferences.east.scope = 'c'.repeat(64)
          versions.east.preferencesRevision = 1
          publish()
          await (await changed).finished()
          await paint(page)
        }
        await page.evaluate((token) => {
          window.cacheLeaks = 0
          const check = () => {
            if (document.querySelector('.transcript')?.textContent.includes(token)) window.cacheLeaks++
          }
          window.cacheObserver = new MutationObserver(check)
          window.cacheObserver.observe(document.body, { childList: true, subtree: true, characterData: true })
        }, cached)
        second = true
        const checking = page.waitForRequest(control)
        await open(title)
        await checking
        await paint(page)
        assert.equal(await exact(west).count(), 0)
        assert.equal(
          await page.evaluate(() => window.cacheLeaks),
          0,
          'history must stay hidden until authorization',
        )
        if (mode === 'hit' || mode === 'history denied')
          await page.evaluate(() => window.cacheObserver.disconnect())
        // The HTTP page may win the race. It authorizes only its own rows.
        const historyFirst = newerRevision !== undefined
        if (historyFirst) {
          allowHistory.resolve()
          await exact(latest).waitFor()
          assert.equal(await page.evaluate(() => window.cacheLeaks), 0)
        }
        const checked = page.waitForResponse(control)
        allowControl.resolve()
        assert.equal((await checked).status(), controlDenied ? 403 : 200)
        if (!controlDenied) {
          await page.locator('.attach-button:enabled').waitFor()
          // The old locator is transient. Check the binding after the refresh
          // and leave the leak observer active throughout the transition.
          await bound(newerRevision)
        }
        const aligned = () =>
          page.waitForFunction(
            () => Math.abs((document.querySelector('.transcript')?.scrollTop ?? 0) - 320) < 3,
          )
        if (mode === 'hit') {
          await exact(cached).waitFor({ timeout: 3000 })
          await exact(older + '3').waitFor()
          await aligned()
          assert.equal(await exact(latest).count(), 0)
          assert.equal(olderReads, 1)
        } else if (mode !== 'history denied') {
          await paint(page)
          assert.equal(await page.evaluate(() => window.cacheLeaks), 0)
        }
        if (mode === 'control denied') {
          allowHistory.resolve()
          await paint(page)
          assert.equal(await page.evaluate(() => window.cacheLeaks), 0)
          return
        }
        if (!historyFirst) {
          const response = page.waitForResponse(historyPath)
          allowHistory.resolve()
          const result = await response
          if (mode === 'history denied') {
            assert.equal(result.status(), 403)
            await page.waitForFunction(() => !history.state?.codexRcOpenSession)
            assert.equal(await exact(cached).count(), 0)
            return
          }
          assert.equal(result.status(), 200)
        }
        await exact(latest).waitFor()
        assert.ok(historyReads >= 1)
        if (mode === 'hit') {
          assert.equal(await exact(cached).count(), 1)
          assert.equal(await exact(older + '3').count(), 1)
          assert.equal(await exact(latest).count(), 1)
          assert.equal(olderReads, 1)
          await aligned()
        } else {
          assert.equal(await page.evaluate(() => window.cacheLeaks), 0)
        }
        assert.equal(ctx.commandWrites.length, 0)
      } finally {
        allowHistory.resolve()
        allowControl.resolve()
      }
    },
    {
      assets: process.env.CODEX_RC_TIMELINE_ASSETS,
      viewport: { width: mode === 'hit' ? 390 : 1280, height: 800 },
    },
  )
}

for (const mode of [
  'hit',
  'control denied',
  'history denied',
  'epoch',
  'account',
  'configuration',
  'reload',
  'control forbidden with fresh history',
  'newer control configuration',
])
  test('timeline cache: scoped A → B → A · ' + mode, () => scenario(mode))
