import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { openSessionMenu, sessionActionList } from '../session-inspection.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

function gate() {
  let release
  const wait = new Promise((resolve) => (release = resolve))
  return { wait, release }
}

test('personal: a foreground refresh preserves another device’s same-ID mute', async () => {
  const personal = {
    revision: 1,
    settings: { autoInteractionPopup: true, popupExceptions: [], mutedSessions: [] },
  }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const actions = sessionActionList(await openSessionMenu(page))
      const toggle = actions.getByRole('button', { name: '会话勿扰', exact: true })
      await toggle.waitFor()
      const refresh = gate()
      await page.route('**/api/v2/appearance', async (route) => {
        if (route.request().method() === 'GET') await refresh.wait
        await route.fallback()
      })
      const other = { target: 'west', threadId: 'shared' }
      personal.revision++
      personal.settings.mutedSessions = [other]
      const fetched = page.waitForRequest('**/api/v2/appearance')
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await fetched
      const saved = page.waitForResponse(
        (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
      )
      try {
        await toggle.click()
      } finally {
        refresh.release()
      }
      assert.equal((await saved).status(), 200)
      assert.deepEqual(personal.settings.mutedSessions, [other, { target: 'east', threadId: 'shared' }])
      assert.equal(personal.revision, 3)
      await sessionRow('项目 B').getByLabel('已勿扰').waitFor()
      await sessionRow('项目 A').getByLabel('已勿扰').waitFor()
    },
    { personal },
  )
})

async function longChat(ctx, nextCursor = null) {
  const { page, sessionRow, versions } = ctx
  ctx.updateAttention(false, undefined, false)
  await page.route('**/targets/east/threads/shared/transcript?*', (route) =>
    route.fulfill({
      json: {
        targetId: 'east',
        epoch: versions.east.epoch,
        threadId: 'shared',
        nextCursor,
        turns: [
          {
            id: 'long',
            status: 'completed',
            items: [{ type: 'agentMessage', id: 'reply', text: '读到这里。\n\n'.repeat(60) }],
          },
        ],
      },
    }),
  )
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
}

async function move(page, top) {
  await page.locator('.transcript').evaluate((el, y) => {
    // Force the toolbar/viewport resize and the manual scroll into one frame.
    el.style.maxHeight = el.clientHeight - 14 + 'px'
    el.dispatchEvent(new WheelEvent('wheel', { deltaY: -100 }))
    el.scrollTop = y
    el.dispatchEvent(new Event('scroll'))
    if (Math.abs(el.scrollTop - y) > 1) throw new Error('Manual scroll lost during resize')
  }, top)
}

test('personal: delayed disabled sync never sends a reading request or jumps after manual scrolling', async () => {
  const personal = { revision: 2, settings: { syncReading: false } }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const refresh = gate()
      const requests = []
      page.on('request', (r) => {
        if (r.url().includes('/reading?')) requests.push(r.method())
      })
      await page.route('**/api/v2/appearance', async (route) => {
        await refresh.wait
        await route.fallback()
      })
      try {
        await longChat(ctx)
        await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
        await move(page, 420)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.length)
        const received = page.waitForResponse('**/api/v2/appearance')
        refresh.release()
        await received
        await page.waitForTimeout(150)
        assert.deepEqual(requests, [])
        assert.equal(await page.locator('.transcript').evaluate((el) => el.scrollTop), 420)
      } finally {
        refresh.release()
      }
    },
    { personal },
  )
})

async function delayEastAccount(page) {
  const account = gate()
  await page.route('**/targets/east/preferences', async (route) => {
    if (route.request().method() === 'GET') await account.wait
    await route.fallback()
  })
  return account
}

test('personal: a late target account restores a position without blocking the first page', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const account = await delayEastAccount(page)
    await page.route('**/targets/east/threads/shared/reading?*', (route) =>
      route.fulfill({
        json: {
          revision: 2,
          mark: { turn: 'long', item: 'reply', width: 0, block: 8, pages: 1, offset: 0, fraction: 0 },
        },
      }),
    )
    try {
      await longChat(ctx, 'older-messages')
      const earlier = page.getByRole('button', { name: '加载更早消息' })
      // The first DOM tick publishes the page. The next tick releases busy;
      // both must complete well before the old account timeout.
      await earlier.and(page.locator(':enabled')).waitFor({ timeout: 1000 })
      // Cross the old 1.8 s reading request deadline while the account is still unknown.
      await page.waitForTimeout(2050)
      assert.equal(await earlier.isEnabled(), true)
      const reading = page.waitForResponse('**/targets/east/threads/shared/reading?*', { timeout: 4000 })
      account.release()
      await reading
      await page.waitForFunction(
        () => {
          const top = document.querySelector('.transcript')?.scrollTop
          return top > 0 && top < 600
        },
        undefined,
        { timeout: 3000 },
      )
    } finally {
      account.release()
    }
  })
})

test('personal: switching sessions before the account arrives restores only the new session', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    const account = await delayEastAccount(page)
    const reads = []
    page.on('request', (request) => {
      const match = new URL(request.url()).pathname.match(/\/targets\/east\/threads\/([^/]+)\/reading$/)
      if (match) reads.push([request.method(), match[1]])
    })
    try {
      await longChat(ctx)
      await sessionRow('辅助项目').locator('.thread-row').click()
      const header = page.locator('.chat-header').filter({ hasText: '辅助项目' })
      await header.waitFor()
      await page.getByRole('button', { name: '加载更早消息' }).waitFor()
      assert.deepEqual(reads, [])
      const reading = page.waitForResponse('**/targets/east/threads/auxiliary-id/reading?*', {
        timeout: 4000,
      })
      account.release()
      await (await reading).finished()
      await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
      assert.deepEqual(reads, [['GET', 'auxiliary-id']])
      assert.equal(await header.isVisible(), true)
    } finally {
      account.release()
    }
  })
})

test('transcript: invalid current activity requests one reset, never appends across a gap', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const frame = (text, delta = false) => [
      {
        id: 'turn',
        status: 'inProgress',
        items: [{ type: 'agentMessage', id: 'stream', [delta ? 'delta' : 'text']: text }],
      },
    ]
    const start = controls.liveSelection.subscription
    sendLiveFrame(controls, true, frame('text-A'))
    await page.getByText('text-A', { exact: true }).waitFor()
    const bad = { turnId: 'turn', items: [{}] }
    sendLiveFrame(controls, false, frame('B', true), bad, start - 1)
    sendLiveFrame(controls, false, frame('B', true), bad, start)
    sendLiveFrame(controls, false, frame('C', true), undefined, start)
    for (let i = 0; i < 40 && controls.liveSelection.subscription === start; i++)
      await page.waitForTimeout(30)
    assert.equal(controls.liveSelection.subscription, start + 1)
    sendLiveFrame(controls, false, frame('D', true))
    sendLiveFrame(controls, true, frame('broken'), bad)
    await page.waitForTimeout(120)
    assert.equal(controls.liveSelection.subscription, start + 1)
    assert.equal(await page.getByText(/text-A[CD]/).count(), 0)
    const snapshot = frame('text-ABCD')
    snapshot[0].items[0].delta = null
    sendLiveFrame(controls, true, snapshot)
    await page.getByText('text-ABCD', { exact: true }).waitFor()
    const suffix = frame('E', true)
    suffix[0].items[0].text = null
    sendLiveFrame(controls, false, suffix)
    await page.getByText('text-ABCDE', { exact: true }).waitFor()
    assert.equal(controls.liveSelection.subscription, start + 1)
    assert.equal(ctx.controls.mostSockets, 1)
    assert.equal(ctx.commandWrites.length, 0)
  })
})

test('personal: opening settings during a mute save preserves both mutes', async () => {
  const west = { target: 'west', threadId: 'shared' }
  const personal = {
    revision: 1,
    settings: { autoInteractionPopup: true, popupExceptions: [], mutedSessions: [west] },
  }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const menu = await openSessionMenu(page)
      const actions = sessionActionList(menu)
      const saving = gate()
      const writes = []
      await page.route('**/api/v2/appearance', async (route) => {
        if (route.request().method() === 'PUT') {
          writes.push(route.request().postDataJSON())
          await saving.wait
        }
        await route.fallback()
      })
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      try {
        const sent = page.waitForRequest((r) => r.url().endsWith('/appearance') && r.method() === 'PUT')
        await actions.getByRole('button', { name: '会话勿扰', exact: true }).click()
        await sent
        await menu.getByRole('button', { name: '关闭会话管理' }).click()
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        await dialog.waitFor()
      } finally {
        saving.release()
      }
      await dialog.getByRole('slider').fill('67')
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      const east = { target: 'east', threadId: 'shared' }
      assert.deepEqual(
        writes.map((body) => [body.revision, body.settings.mutedSessions]),
        [
          [1, [west, east]],
          [2, [west, east]],
        ],
      )
      assert.equal(personal.settings.chatWidth, 67)
      await sessionRow('项目 B').getByLabel('已勿扰').waitFor()
    },
    { personal },
  )
})

for (const delayed of ['appearance', 'preferences']) {
  test('personal: a manual reading position survives a late ' + delayed + ' response', async () => {
    const personal = { revision: 2, settings: { syncReading: true } }
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow } = ctx
        const waiting = gate()
        const requests = []
        const path = '**/targets/east/threads/shared/reading?*'
        let server = {
          revision: 5,
          mark: { turn: 'long', item: 'reply', width: 0, block: 26, pages: 1, offset: 0, fraction: 0 },
        }
        await page.route(path, async (route) => {
          const req = route.request()
          requests.push(req.method())
          if (req.method() === 'PATCH') {
            const body = req.postDataJSON()
            if (body.revision !== server.revision)
              return route.fulfill({ status: 409, json: { code: 'READING_POSITION_CHANGED' } })
            server = { revision: server.revision + 1, mark: body.mark }
          }
          return route.fulfill({ json: server })
        })
        const setting = delayed === 'appearance' ? '**/api/v2/appearance' : '**/targets/east/preferences'
        await page.route(setting, async (route) => {
          if (route.request().method() === 'GET') await waiting.wait
          await route.fallback()
        })
        try {
          await longChat(ctx)
          await move(page, 420)
          await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.mark, undefined, {
            timeout: 4500,
          })
          const mark = await page.evaluate(() => history.state.codexRcReadingPositions[0].mark)
          assert.notEqual(mark.block, server.mark.block)
          assert.deepEqual(requests, [])
          const saved = page.waitForResponse(
            (r) => r.url().includes('/threads/shared/reading?') && r.request().method() === 'PATCH' && r.ok(),
            { timeout: 4500 },
          )
          waiting.release()
          await saved
          assert.deepEqual(server.mark, mark)
          assert.equal(await page.locator('.transcript').evaluate((el) => el.scrollTop), 420)
          await sessionRow('辅助项目').locator('.thread-row').click()
          await page.locator('.chat-header').filter({ hasText: '辅助项目' }).waitFor()
          await sessionRow('项目 A').locator('.thread-row').click()
          await page.waitForFunction(
            () => Math.abs(document.querySelector('.transcript')?.scrollTop - 420) < 2,
            undefined,
            { timeout: 3500 },
          )
        } finally {
          waiting.release()
        }
      },
      { personal },
    )
  })
}

test('personal: a late disabled reading receipt cannot undo an explicit re-enable on the next mute save', async () => {
  const personal = {
    revision: 1,
    settings: { syncReading: true, autoInteractionPopup: true, popupExceptions: [], mutedSessions: [] },
  }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const delayed = gate()
      const reading = '**/targets/east/threads/shared/reading?*'
      let held = false
      await page.route(reading, async (route) => {
        if (route.request().method() !== 'PATCH' || held) return route.fallback()
        held = true
        await delayed.wait
        await route.fulfill({ status: 409, json: { code: 'READING_SYNC_DISABLED' } })
      })
      try {
        await longChat(ctx)
        // Another device disables sync. The rejection is still in transit when we turn it back on.
        personal.revision++
        personal.settings.syncReading = false
        const patch = page.waitForRequest(
          (r) => r.method() === 'PATCH' && r.url().includes('/threads/shared/reading?'),
          { timeout: 4500 },
        )
        await move(page, 420)
        const request = await patch
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '系统设置' })
        await dialog.getByRole('tab', { name: '交互' }).click()
        const sync = dialog.getByRole('switch', { name: '跨设备同步阅读进度' })
        assert.equal(await sync.isChecked(), false)
        await sync.check()
        const [enabled] = await Promise.all([
          page.waitForResponse((r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT'),
          dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor(),
          dialog.getByRole('button', { name: '保存设置' }).click(),
        ])
        assert.equal(enabled.status(), 200)
        assert.equal(enabled.request().postDataJSON().settings.syncReading, true)
        await dialog.getByRole('button', { name: '关闭设置' }).click()
        assert.equal(personal.revision, 3)
        assert.equal(personal.settings.syncReading, true)

        // This second scroll belongs to the new settings, while the first PATCH is still in flight.
        await move(page, 260)
        await page.waitForFunction(
          (block) => {
            const latest = history.state?.codexRcReadingPositions?.[0]
            return latest?.pending && latest.mark && latest.mark.block !== block
          },
          request.postDataJSON().mark.block,
          { timeout: 4500 },
        )
        const mark = await page.evaluate(() => history.state.codexRcReadingPositions[0].mark)
        const synced = page.waitForResponse(
          (r) => r.request().method() === 'PATCH' && r.url().includes('/threads/shared/reading?') && r.ok(),
          { timeout: 4500 },
        )
        delayed.release()
        const rejected = await request.response()
        assert.equal(rejected?.status(), 409)
        await rejected.finished()
        assert.deepEqual((await synced).request().postDataJSON().mark, mark)

        const actions = sessionActionList(await openSessionMenu(page))
        const saved = page.waitForResponse(
          (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
        )
        await actions.getByRole('button', { name: '会话勿扰', exact: true }).click()
        assert.equal((await saved).status(), 200)
        assert.deepEqual(personal.settings.mutedSessions, [{ target: 'east', threadId: 'shared' }])
        assert.equal(personal.settings.syncReading, true)
      } finally {
        delayed.release()
      }
    },
    { personal },
  )
})

for (const scenario of ['untouched', 'scrolled', 'switched', 'changed account', 'disabled']) {
  test('personal: a successful refresh after a failed appearance read · ' + scenario, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, preferences, versions, publish } = ctx
      const reads = []
      let available = false
      await page.route('**/api/v2/appearance', (route) =>
        available
          ? route.fulfill({ json: { revision: 2, settings: { syncReading: scenario !== 'disabled' } } })
          : route.fulfill({ status: 429, json: { detail: 'busy' } }),
      )
      await page.route('**/targets/east/threads/*/reading?*', (route) => {
        const request = route.request()
        reads.push([request.method(), new URL(request.url()).pathname.split('/').at(-2)])
        return route.fulfill({
          json: {
            revision: 5,
            mark: { turn: 'long', item: 'reply', width: 0, block: 8, pages: 1, offset: 0, fraction: 0 },
          },
        })
      })
      await longChat(ctx, 'earlier')
      const error = page.getByText('个人设置同步失败，正在沿用本机设置。', { exact: true })
      await error.waitFor({ state: 'attached' })
      await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
      const older = page.getByRole('button', { name: '加载更早消息' })
      await older.and(page.locator(':enabled')).waitFor()
      if (scenario === 'scrolled') {
        await move(page, 420)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.mark)
      } else if (scenario === 'switched') {
        await sessionRow('辅助项目').locator('.thread-row').click()
        await page.locator('.chat-header').filter({ hasText: '辅助项目' }).waitFor()
        await older.and(page.locator(':enabled')).waitFor()
      } else if (scenario === 'changed account') {
        preferences.east.scope = 'c'.repeat(64)
        versions.east.preferencesRevision = 1
        publish()
        await page.waitForFunction(
          (account) => history.state?.codexRcOpenSession?.account === account,
          preferences.east.scope,
        )
      }
      assert.deepEqual(reads, [])
      available = true
      const refresh = async () => {
        const response = page.waitForResponse('**/api/v2/appearance')
        await page.evaluate(() => window.dispatchEvent(new Event('focus')))
        await (await response).finished()
        await error.waitFor({ state: 'detached' })
        await older.and(page.locator(':enabled')).waitFor()
      }
      await refresh()
      if (scenario === 'untouched') {
        await page.waitForFunction(
          () => {
            const top = document.querySelector('.transcript')?.scrollTop
            return top > 0 && top < 600
          },
          undefined,
          { timeout: 2500 },
        )
        await refresh()
        assert.deepEqual(reads, [['GET', 'shared']])
      } else if (scenario === 'switched') {
        await page.waitForFunction(
          () => history.state?.codexRcReadingPositions?.[0]?.version === 5,
          undefined,
          { timeout: 2500 },
        )
        assert.deepEqual(reads, [['GET', 'auxiliary-id']])
      } else {
        assert.deepEqual(reads, [])
        const top = await page.locator('.transcript').evaluate((el) => el.scrollTop)
        if (scenario === 'scrolled') assert.equal(top, 420)
        else assert.ok(top > 600)
      }
    })
  })
}

for (const [source, status] of [
  ['pending', 403],
  ['pending', 404],
  ['active-threads', 403],
  ['active-threads', 404],
  ['membership', 200],
  ['switch', 200],
]) {
  test(`W08-035 W12-217/228 a debounced bookmark follows current access · ${source} ${status}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, versions, sessionRow } = ctx
        page.setDefaultTimeout(9000)
        const writes = []
        await page.route('**/targets/east/threads/shared/reading?*', (route) => {
          const request = route.request()
          if (request.method() === 'PATCH') {
            const body = request.postDataJSON()
            writes.push(body)
            return route.fulfill({ json: { revision: 4, mark: body.mark } })
          }
          return route.fulfill({ json: { revision: 3, mark: null } })
        })
        await longChat(ctx)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
        await controls.waitForLiveSelection('east', 'shared')
        if (source === 'switch') {
          const stored = page.waitForResponse(
            (r) => r.request().method() === 'PATCH' && r.url().includes('/east/threads/shared/reading?'),
          )
          await move(page, 420)
          await sessionRow('辅助项目').locator('.thread-row').click()
          await stored
          await controls.waitForLiveSelection('east', 'auxiliary-id')
          assert.deepEqual(
            writes.map(({ revision, mark }) => [revision, mark.turn, mark.item]),
            [[3, 'long', 'reply']],
          )
          return
        }

        const membership = source === 'membership'
        const endpoint = membership ? '**/api/v2/targets' : '**/targets/east/' + source + '*'
        const hold = gate()
        // A queued catalogue refresh can enter the route while page.route itself is awaiting.
        const requested = page.waitForRequest(endpoint)
        await page.route(endpoint, async (route) => {
          await hold.wait
          if (membership)
            return route.fulfill({ json: { items: ctx.targets.filter((item) => item.id !== 'east') } })
          return route.fulfill({ status, json: { detail: 'denied' } })
        })
        try {
          if (source === 'pending') versions.east.revision++
          else versions.west.epoch = 'west-two'
          ctx.publish()
          assert.equal((await requested).method(), 'GET')
          const refused = page.waitForResponse(endpoint)
          await move(page, 420)
          hold.release()
          assert.equal((await refused).status(), status)
          await page.waitForFunction(() => !history.state?.codexRcOpenSession)
          await sessionRow('项目 A').waitFor({ state: 'detached' })
          await sessionRow('项目 B').waitFor()
          await page.waitForTimeout(1100) // Include the original one-second scroll debounce.
          assert.deepEqual(writes, [])
          assert.equal(controls.liveSelection?.scope ?? null, null)
        } finally {
          hold.release()
        }
      },
      { personal: { revision: 1, settings: { syncReading: true } } },
    ))
}

test('W08-035 W12-228 a throttled History update cannot revive revoked scrolls on reconnect', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, versions } = ctx
      page.setDefaultTimeout(9000)
      const writes = []
      const path = '**/targets/east/threads/shared/reading?*'
      await page.route(path, (route) => {
        const request = route.request()
        if (request.method() === 'PATCH') {
          const body = request.postDataJSON()
          writes.push(body)
          return route.fulfill({ json: { revision: 4, mark: body.mark } })
        }
        return route.fulfill({ json: { revision: 3, mark: null } })
      })
      await longChat(ctx)
      await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
      await page.evaluate(() => {
        const replace = history.replaceState
        window.blocked = 0
        history.replaceState = function (state, ...args) {
          const pending = history.state?.codexRcReadingPositions?.[0]
          const next = state?.codexRcReadingPositions?.[0]
          if (pending?.pending && next?.change === pending.change && !next.pending) {
            window.blocked++
            throw new DOMException('throttled', 'SecurityError')
          }
          return replace.call(this, state, ...args)
        }
        window.restoreHistory = () => {
          history.replaceState = replace
        }
      })
      await move(page, 420)
      await page.waitForFunction(() => window.blocked > 0)
      const retired = await page.evaluate(() => history.state.codexRcReadingPositions[0].mark)
      const endpoint = '**/targets/east/pending*'
      await page.route(endpoint, (route) => route.fulfill({ status: 403, json: { detail: 'denied' } }))
      const denial = page.waitForResponse(endpoint)
      versions.east.revision++
      ctx.publish()
      assert.equal((await denial).status(), 403)
      await sessionRow('项目 A').waitFor({ state: 'detached' })
      await page.waitForFunction(() => window.blocked > 1)
      await page.unroute(endpoint)
      const repaired = await page.evaluate(() => {
        window.restoreHistory()
        window.dispatchEvent(new Event('online'))
        return history.state.codexRcReadingPositions[0]
      })
      assert.equal(repaired.pending, false)
      assert.equal(repaired.version, null)
      assert.deepEqual(repaired.mark, retired)
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
      await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
      assert.deepEqual(writes, [])
      const sent = page.waitForResponse(
        (r) => r.request().method() === 'PATCH' && r.url().includes('/threads/shared/reading?'),
      )
      await move(page, 230)
      assert.equal((await sent).status(), 200)
      assert.equal(writes.length, 1)
      assert.equal(writes[0].revision, 3)
      assert.notDeepEqual(writes[0].mark, retired)
    },
    { personal: { revision: 1, settings: { syncReading: true } } },
  ))

for (const revoked of [true, false]) {
  test(`W08-035 W12-228 a full reload handles a throttled pending scroll · revoked=${revoked}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, versions } = ctx
        const key = 'codex-rc.retired-reading.v1'
        const writes = []
        await page.route('**/targets/east/threads/shared/reading?*', (route) => {
          const request = route.request()
          if (request.method() === 'GET') return route.fulfill({ json: { revision: 3, mark: null } })
          const body = request.postDataJSON()
          writes.push(body)
          return route.fulfill({ json: { revision: 4, mark: body.mark } })
        })
        await longChat(ctx)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
        await page.evaluate(() => {
          sessionStorage.setItem('unrelated', 'kept')
          const replace = history.replaceState
          window.blocked = 0
          history.replaceState = function (state, ...args) {
            const current = history.state?.codexRcReadingPositions?.[0]
            const next = state?.codexRcReadingPositions?.[0]
            if (current?.pending && next?.change === current.change && !next.pending) {
              window.blocked++
              throw new DOMException('throttled', 'SecurityError')
            }
            return replace.call(this, state, ...args)
          }
        })
        await move(page, 420)
        await page.waitForFunction(() => window.blocked > 0)
        const { mark, change } = await page.evaluate(() => history.state.codexRcReadingPositions[0])
        if (revoked) {
          const endpoint = '**/targets/east/pending*'
          await page.route(endpoint, (route) => route.fulfill({ status: 403, json: { detail: 'denied' } }))
          const denial = page.waitForResponse(endpoint)
          versions.east.revision++
          ctx.publish()
          assert.equal((await denial).status(), 403)
          await sessionRow('项目 A').waitFor({ state: 'detached' })
          await page.waitForFunction(() => window.blocked > 1)
          await page.unroute(endpoint)
        }
        const storage = () =>
          page.evaluate(
            (name) => [
              JSON.parse(sessionStorage.getItem(name)),
              localStorage.getItem(name),
              sessionStorage.getItem('unrelated'),
            ],
            key,
          )
        assert.deepEqual(await storage(), [revoked ? [change] : null, null, 'kept'])
        assert.deepEqual(writes, [])
        const read = page.waitForResponse(
          (r) => r.request().method() === 'GET' && r.url().includes('/threads/shared/reading?'),
        )
        await page.reload()
        if (revoked) await sessionRow('项目 A').locator('.thread-row').click()
        await (await read).finished()
        await page.waitForFunction(
          (version) => history.state?.codexRcReadingPositions?.[0]?.version === version,
          revoked ? 3 : 4,
        )
        assert.deepEqual(await storage(), [null, null, 'kept'])
        if (!revoked) {
          assert.deepEqual(
            writes.map((w) => [w.revision, w.mark]),
            [[3, mark]],
          )
          return
        }
        await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
        assert.deepEqual(writes, [])
        const sent = page.waitForResponse(
          (r) => r.request().method() === 'PATCH' && r.url().includes('/threads/shared/reading?'),
        )
        await move(page, 230)
        assert.equal((await sent).status(), 200)
        assert.equal(writes.length, 1)
        assert.equal(writes[0].revision, 3)
        assert.notDeepEqual(writes[0].mark, mark)
      },
      { personal: { revision: 1, settings: { syncReading: true } } },
    ))
}

for (const status of [403, 404]) {
  test(`W08-035 W12-228 a denied intermediate epoch retires the original bookmark · ${status}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, versions } = ctx
        const writes = []
        await page.route('**/targets/east/threads/shared/reading?*', (route) => {
          const request = route.request()
          if (request.method() === 'GET') return route.fulfill({ json: { revision: 3, mark: null } })
          const body = request.postDataJSON()
          writes.push(body)
          return route.fulfill({ json: { revision: 4, mark: body.mark } })
        })
        await longChat(ctx)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
        await page.evaluate(() => {
          const replace = history.replaceState
          history.replaceState = function (state, ...args) {
            if (
              history.state?.codexRcReadingPositions?.[0]?.pending &&
              !state.codexRcReadingPositions?.[0]?.pending
            ) {
              history.replaceState = replace
              throw new DOMException('throttled', 'SecurityError')
            }
            return replace.call(this, state, ...args)
          }
        })
        await move(page, 420)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.pending)
        const endpoint = '**/targets/east/threads/shared/transcript?*'
        const refuse = (route) => route.fulfill({ status, json: { detail: 'denied' } })
        await page.route(endpoint, refuse)
        const denial = page.waitForResponse(
          (r) => r.url().includes('/shared/transcript?') && r.status() === status,
        )
        versions.east.epoch = 'east-second'
        ctx.publish()
        await denial
        await page.waitForFunction(() => !history.state?.codexRcOpenSession)
        const pending = await page.evaluate(() => history.state.codexRcReadingPositions[0].pending)
        await page.unroute(endpoint, refuse)
        ctx.a.title = '重新授权会话'
        versions.east.epoch = 'east-third'
        ctx.publish()
        await sessionRow(ctx.a.title).locator('.thread-row').click()
        await page.waitForFunction(() => {
          const entry = history.state?.codexRcReadingPositions?.[0]
          return entry?.epoch === 'east-third' && entry.pending === false && Number.isInteger(entry.version)
        })
        assert.deepEqual(writes, [])
        assert.equal(pending, false)
        await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 600)
        const sent = page.waitForResponse(
          (r) => r.request().method() === 'PATCH' && r.url().includes('/threads/shared/reading?'),
        )
        await move(page, 230)
        assert.equal((await sent).status(), 200)
        assert.equal(writes.length, 1)
        assert.equal(writes[0].revision, 3)
      },
      { personal: { revision: 1, settings: { syncReading: true } } },
    ))
}

for (const status of [403, 404]) {
  test(`W08-034 W12-228 saved-session search denial retires only its target without rapid retries · ${status}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, versions } = ctx
        const writes = []
        await page.route('**/targets/east/threads/shared/reading?*', (route) => {
          const request = route.request()
          if (request.method() === 'GET') return route.fulfill({ json: { revision: 3, mark: null } })
          const body = request.postDataJSON()
          writes.push(body)
          return route.fulfill({ json: { revision: 4, mark: body.mark } })
        })
        await longChat(ctx)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
        await page.getByLabel('会话消息输入', { exact: true }).fill('撤权前的草稿')
        await page.evaluate(() => {
          const replace = history.replaceState
          history.replaceState = function (state, ...args) {
            if (
              history.state?.codexRcReadingPositions?.[0]?.pending &&
              !state.codexRcReadingPositions?.[0]?.pending
            ) {
              history.replaceState = replace
              throw new DOMException('throttled', 'SecurityError')
            }
            return replace.call(this, state, ...args)
          }
        })
        await move(page, 420)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.pending)
        // The first native page contains a sibling. Looking up the saved ID
        // separately is still a target-level directory request.
        let denied = 0
        await page.route(/\/targets\/east\/(active-threads|threads)(?:\?.*)?$/, (route) => {
          if (versions.east.epoch !== 'east-second') return route.fallback()
          if (denied || new URL(route.request().url()).searchParams.get('search') === 'shared') {
            denied++
            return route.fulfill({ status, json: { detail: 'denied' } })
          }
          return route.fulfill({
            json: {
              targetId: 'east',
              epoch: versions.east.epoch,
              threads: [ctx.a2],
              loadedIds: [ctx.a2.id],
              loadedComplete: true,
              nextCursor: null,
            },
          })
        })
        const response = page.waitForResponse(
          (r) => r.url().includes('search=shared') && r.status() === status,
        )
        versions.east.epoch = 'east-second'
        ctx.publish()
        await response
        await page.waitForFunction(() => !history.state?.codexRcOpenSession)
        // Include four 250 ms scheduler intervals with the rejection still in force.
        await page.waitForTimeout(1150)
        assert.ok(denied > 0 && denied <= 2, 'one locator rejection plus at most one fresh check')
        assert.equal(await sessionRow('辅助项目').count(), 0)
        assert.equal(await sessionRow('项目 B').count(), 1)
        assert.equal(await page.evaluate(() => history.state.codexRcReadingPositions[0].pending), false)
        ctx.a.title = '新的授权'
        versions.east.epoch = 'east-third'
        ctx.publish()
        await sessionRow(ctx.a.title).locator('.thread-row').click()
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.epoch === 'east-third')
        assert.equal(await page.getByRole('button', { name: /恢复.*草稿/ }).count(), 0)
        assert.deepEqual(writes, [])
        assert.deepEqual([ctx.commandWrites, ctx.interactionWrites], [[], []])
      },
      { personal: { revision: 1, settings: { syncReading: true } } },
    ))
}

for (const [source, status] of [
  ['active-threads', 403],
  ['threads', 403],
  ['pending', 403],
  ['threads', 503],
]) {
  test(`W08-032/034 W12-228 a stale response preserves the next epoch's draft and bookmark · ${source} ${status}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, versions, sessionRow, controls } = ctx
        const writes = []
        await page.route('**/targets/east/threads/shared/reading?*', (route) => {
          const request = route.request()
          if (request.method() === 'GET') return route.fulfill({ json: { revision: 3, mark: null } })
          const body = request.postDataJSON()
          writes.push([request.method(), new URL(request.url()).searchParams.get('epoch'), body])
          return route.fulfill({ json: { revision: 4, mark: body.mark } })
        })
        await longChat(ctx)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 3)
        const draft = page.getByLabel('会话消息输入', { exact: true })
        await draft.fill('保留已核验的草稿')
        // Keep the first scroll pending across the switch to the other target.
        await page.evaluate(() => {
          const replace = history.replaceState
          history.replaceState = function (state, ...args) {
            const old = history.state?.codexRcReadingPositions?.[0]
            const next = state?.codexRcReadingPositions?.[0]
            if (old?.pending && next?.change === old.change && !next.pending)
              throw new DOMException('throttled', 'SecurityError')
            return replace.call(this, state, ...args)
          }
          window.restoreHistory = () => {
            history.replaceState = replace
          }
        })
        await move(page, 420)
        await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.pending)
        const mark = await page.evaluate(() => history.state.codexRcReadingPositions[0].mark)
        await sessionRow('项目 B').locator('.thread-row').click()
        await controls.waitForLiveSelection('west', 'shared')
        const hold = gate(),
          entered = gate()
        const pattern = '**/targets/east/' + source + '*'
        await page.route(pattern, async (route) => {
          if (versions.east.epoch !== 'east-second') return route.fallback()
          entered.release()
          await hold.wait
          return route.fulfill({ status, json: { detail: 'stale' } })
        })
        try {
          const started = page.waitForRequest(pattern)
          versions.east.epoch = 'east-second'
          ctx.publish()
          const old = await started
          await entered.wait
          // The peer's revision in the same WSS frame proves the third epoch arrived.
          const barrier = page.waitForResponse('**/targets/west/pending*')
          ctx.a.title = '第三代连接'
          versions.east.epoch = 'east-third'
          versions.west.revision++
          ctx.publish()
          await (await barrier).finished()
          hold.release()
          if (source !== 'pending') assert.equal((await old.response()).status(), status)
          await sessionRow(ctx.a.title).waitFor()
          assert.deepEqual(writes, [])
          await page.evaluate(() => window.restoreHistory())
          await sessionRow(ctx.a.title).locator('.thread-row').click()
          await page.waitForFunction(() => history.state?.codexRcOpenSession?.epoch === 'east-third')
          await draft.and(page.locator(':enabled')).waitFor()
          const recover = page.getByRole('button', { name: /恢复.*草稿/ })
          assert.equal(await recover.count(), 1)
          assert.equal(await draft.inputValue(), '')
          const checked = page.waitForResponse(
            (r) => r.request().method() === 'GET' && r.url().endsWith('/east/preferences'),
          )
          await recover.click()
          assert.equal((await checked).status(), 200)
          await page.waitForFunction(
            () => document.querySelector('[aria-label="会话消息输入"]')?.value === '保留已核验的草稿',
          )
          assert.equal(await draft.inputValue(), '保留已核验的草稿')
          await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 4)
          assert.deepEqual(writes, [['PATCH', 'east-third', { revision: 3, mark }]])
          assert.deepEqual([ctx.commandWrites, ctx.interactionWrites], [[], []])
        } finally {
          hold.release()
        }
      },
      { personal: { revision: 1, settings: { syncReading: true } } },
    ))
}
