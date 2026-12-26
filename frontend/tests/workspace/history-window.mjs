import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

// Generate a large conversation lazily. Each opaque continuation represents two
// complete turns. Keep each synthetic response below the real 256 KiB limit.
// RC_TIMELINE_FULL_HISTORY=1 exercises 220 HTTP pages with over 35 MiB of text.
const totalPages = 220
const fill = '合成历史记录。'.repeat(280)
const payloadBytes = 30 * Buffer.byteLength(fill)
const fittingPages = Math.floor((4 * 1024 * 1024) / payloadBytes)
const cursor = (page) => 'history/' + page
const latest = {
  id: 'latest',
  status: 'completed',
  items: [{ id: 'marker', type: 'agentMessage', text: '阅读定位点\n\n' + '继续阅读。\n\n'.repeat(40) }],
}
function chunk(n) {
  return [0, 1].map((part) => ({
    id: 'page-' + n + '-' + part,
    status: 'completed',
    items: Array.from({ length: 15 }, (_, i) => ({
      id: 'item-' + i,
      type: 'userMessage',
      text: '合成消息 ' + n + ' / ' + part + ' / ' + i + '\n' + fill,
    })),
  }))
}

async function paint(page) {
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  )
}

test('history window: a >35 MiB conversation retains the reading anchor and explicit reloads across trims', (t) =>
  withWorkspaceFixture(
    async (ctx) => {
      assert.ok(totalPages * payloadBytes > 35 * 1024 * 1024)
      const { page, controls, sessionRow, versions } = ctx
      page.setDefaultTimeout(12000)
      ctx.updateAttention(false, undefined, false)
      const requests = []
      const endpoint = '**/targets/east/threads/shared/transcript*'
      await page.route(endpoint, async (route) => {
        const next = new URL(route.request().url()).searchParams.get('cursor')
        const n = next ? Number(next.slice('history/'.length)) : 0
        assert.ok(n >= 0 && n <= totalPages && (!next || cursor(n) === next))
        requests.push(n)
        const body = JSON.stringify({
          targetId: 'east',
          epoch: versions.east.epoch,
          threadId: 'shared',
          turns: n ? chunk(n) : [latest],
          nextCursor: n < totalPages ? cursor(n + 1) : null,
          prefetchOlder: n === 0,
        })
        assert.ok(Buffer.byteLength(body) <= 256 * 1024)
        await route.fulfill({ contentType: 'application/json', body })
      })
      const open = async (name) => {
        await ctx.showSessionList()
        await sessionRow(name).locator('.thread-row').click()
      }
      await loginWorkspace(ctx)
      await open('项目 A')
      await controls.waitForLiveSelection('east', 'shared')
      const pane = page.locator('.transcript')
      const firstPage = (n) => pane.locator('[data-message-key*="page-' + n + '-0"]').first()
      const marker = pane.locator('[data-message-key*="latest"]')
      const earlier = pane.locator('.transcript-content > button:enabled')
      const reload = pane.getByRole('button', { name: '重新加载已收起的记录', exact: true })
      const limited = pane.getByText('历史较长，已暂停自动加载。', { exact: true })
      const offset = () =>
        marker.evaluate(
          (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
        )
      async function load(button) {
        const response = page.waitForResponse(endpoint)
        await button.evaluate((el) => el.click())
        await response
        await earlier.waitFor()
        await paint(page)
      }
      await firstPage(1).waitFor()
      sendLiveFrame(controls, true, [latest])
      await paint(page)
      assert.deepEqual(requests, [0, 1])
      await marker.evaluate((el) => {
        const chat = el.closest('.transcript')
        chat.dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))
        chat.scrollTop += el.getBoundingClientRect().top - chat.getBoundingClientRect().top - 48
        chat.dispatchEvent(new Event('scroll'))
      })
      await paint(page)
      const start = await offset()
      assert.ok(Math.abs(start - 48) <= 3)
      const capacity = fittingPages + 1
      for (let n = 2; n < capacity; n++) await load(earlier)
      // A live text selection inside the viewport must survive an oversized read.
      await marker.evaluate((el) => {
        const selection = window.getSelection()
        selection.selectAllChildren(el.querySelector('.bubble'))
      })
      await load(earlier)
      await limited.waitFor()
      assert.equal(await page.evaluate(() => window.getSelection().toString().includes('阅读定位点')), true)
      assert.equal(requests.at(-1), capacity)
      await page.evaluate(() => window.getSelection().removeAllRanges())
      const lastPage = process.env.RC_TIMELINE_FULL_HISTORY === '1' ? totalPages - 1 : capacity + 1
      const maxBlocks = 2 * fittingPages + 1
      for (let n = capacity + 1; n <= lastPage; n++) {
        await load(earlier)
        assert.ok((await pane.locator('.turn').count()) <= maxBlocks, 'exceeded view budget at page ' + n)
      }
      await limited.waitFor({ state: 'detached' })
      await reload.first().waitFor()
      await firstPage(lastPage).waitFor()
      // Two wrappers per complete older page, plus the latest single turn.
      t.diagnostic(
        JSON.stringify({
          pages: requests.length,
          textBytes: payloadBytes * lastPage,
          retainedTurns: await pane.locator('.turn').count(),
        }),
      )
      assert.ok(Math.abs((await offset()) - start) <= 3)
      assert.deepEqual(
        requests,
        Array.from({ length: lastPage + 1 }, (_, i) => i),
      )
      await load(reload.first())
      const reloaded = requests.at(-1)
      assert.ok(reloaded > 1 && reloaded < lastPage)
      await firstPage(reloaded).waitFor()
      assert.ok(Math.abs((await offset()) - start) <= 3)
      const beforeLive = requests.length
      const reply = {
        id: 'new',
        status: 'inProgress',
        items: [{ id: 'a', type: 'agentMessage', text: '新回复' }],
      }
      sendLiveFrame(controls, true, [latest, reply])
      sendLiveFrame(controls, false, [
        { ...reply, items: [{ id: 'a', type: 'agentMessage', delta: '继续' }] },
      ])
      await pane.getByText('新回复继续', { exact: true }).waitFor()
      await paint(page)
      assert.equal(requests.length, beforeLive)
      assert.ok(Math.abs((await offset()) - start) <= 3)
      await open('项目 B')
      await pane.getByText('项目 B 最近消息', { exact: true }).waitFor()
      assert.equal(await marker.count(), 0)
      await open('项目 A')
      await reload.first().waitFor()
      await marker.waitFor()
      assert.equal(await pane.getByRole('button', { name: /尚未同步/ }).count(), 0)
      // A parked projection must still know which complete pages are safe to
      // release. Confirm another explicit read fits after restoring this view.
      await earlier.waitFor()
      const response = page.waitForResponse(endpoint)
      await earlier.evaluate((el) => el.click())
      await response
      const afterSwitch = requests.at(-1)
      assert.ok(afterSwitch > 0 && afterSwitch <= totalPages)
      await firstPage(afterSwitch).waitFor()
      await paint(page)
      assert.equal(await limited.count(), 0)
      assert.ok((await pane.locator('.turn').count()) <= maxBlocks + 1)
      assert.ok(Math.abs((await offset()) - start) <= 3)
      assert.equal(ctx.commandWrites.length, 0)
    },
    {
      assets: process.env.CODEX_RC_TIMELINE_ASSETS,
      viewport: { width: 390, height: 844 },
      hasTouch: true,
      // Keep every retained message mounted so assertions can distinguish
      // memory eviction from the separate DOM placeholder optimization.
      personal: { revision: 1, settings: { renderAllMessages: true } },
    },
  ))
