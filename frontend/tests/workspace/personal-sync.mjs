import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { openSessionMenu } from '../session-inspection.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

function gate() {
  let release
  const wait = new Promise((resolve) => (release = resolve))
  return { wait, release }
}

for (const [field, label, feature] of [
  ['popupExceptions', '忽略此会话弹窗', 'popup exception'],
  ['mutedSessions', '会话勿扰', 'mute'],
]) {
  test('personal: a foreground refresh preserves another device’s same-ID ' + feature, async () => {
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
        const menu = await openSessionMenu(page)
        const toggle = menu.getByRole('switch', { name: label, exact: true })
        await toggle.waitFor()
        const refresh = gate()
        await page.route('**/api/v2/appearance', async (route) => {
          if (route.request().method() === 'GET') await refresh.wait
          await route.fallback()
        })
        const other = { target: 'west', threadId: 'shared' }
        personal.revision++
        personal.settings[field] = [other]
        const unrelated = field === 'mutedSessions' ? 'popupExceptions' : 'mutedSessions'
        personal.settings[unrelated] = [other]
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
        assert.deepEqual(personal.settings[field], [other, { target: 'east', threadId: 'shared' }])
        assert.deepEqual(personal.settings[unrelated], [other])
        assert.equal(personal.revision, 3)
        await sessionRow('项目 B').getByLabel('已勿扰').waitFor()
        if (field === 'mutedSessions') await sessionRow('项目 A').getByLabel('已勿扰').waitFor()
        else assert.equal(await sessionRow('项目 A').getByLabel('已勿扰').count(), 0)
      },
      { personal },
    )
  })
}

test('personal: a double click during a changed popup default applies the visible intent once', async () => {
  const personal = {
    revision: 3,
    settings: { autoInteractionPopup: true, popupExceptions: [], mutedSessions: [] },
  }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const menu = await openSessionMenu(page)
      const toggle = menu.getByRole('switch', { name: '忽略此会话弹窗' })
      await toggle.waitFor()
      const refresh = gate()
      const writes = []
      await page.route('**/api/v2/appearance', async (route) => {
        const req = route.request()
        if (req.method() === 'GET') await refresh.wait
        if (req.method() === 'PUT') writes.push(req.postDataJSON())
        await route.fallback()
      })
      const west = { target: 'west', threadId: 'shared' }
      personal.revision++
      personal.settings = {
        autoInteractionPopup: false,
        mutedSessions: [],
        popupExceptions: [west, { target: 'east', threadId: 'shared' }],
      }
      const fetched = page.waitForRequest('**/api/v2/appearance')
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await fetched
      try {
        await toggle.dblclick()
        assert.ok(await toggle.isDisabled())
      } finally {
        refresh.release()
      }
      const updated = menu.getByRole('switch', { name: '允许此会话弹窗' })
      await updated.waitFor()
      await updated.and(page.locator(':enabled')).waitFor()
      assert.equal(await updated.isChecked(), false)
      assert.deepEqual(
        writes.map((body) => body.revision),
        [4],
      )
      assert.equal(personal.revision, 5)
      assert.equal(personal.settings.autoInteractionPopup, false)
      assert.deepEqual(personal.settings.popupExceptions, [west])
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

test('personal: opening settings during a popup save preserves the new exception', async () => {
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
        await menu.getByRole('switch', { name: '忽略此会话弹窗' }).click()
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
        writes.map((body) => [body.revision, body.settings.popupExceptions]),
        [
          [1, [east]],
          [2, [east]],
        ],
      )
      assert.deepEqual(
        writes.map((body) => body.settings.mutedSessions),
        [[west], [west]],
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

test('personal: a late disabled reading receipt cannot undo an explicit re-enable on the next popup save', async () => {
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

        const menu = await openSessionMenu(page)
        const saved = page.waitForResponse(
          (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
        )
        await menu.getByRole('switch', { name: '忽略此会话弹窗' }).click()
        assert.equal((await saved).status(), 200)
        assert.deepEqual(personal.settings.popupExceptions, [{ target: 'east', threadId: 'shared' }])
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
