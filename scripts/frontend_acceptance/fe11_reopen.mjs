// Recheck the lifetime of a draft across mobile navigation and of a rejected
// message when the target goes offline. Both tests use synthetic events only.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { swipe } from '../../frontend/tests/workspace/touch.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const control = '**/targets/east/threads/shared/control'
const mobile = {
  hasTouch: true,
  viewport: { width: 390, height: 820 },
  holdVersions: () => true,
}

// Fence this GET only. A late answer to an earlier request cannot satisfy the gate.
async function holdRead(page, path) {
  const gate = Promise.withResolvers()
  const requests = new Set()
  const statuses = []
  page.on('response', (response) => {
    if (requests.has(response.request())) statuses.push(response.status())
  })
  await page.route(path, async (route) => {
    const request = route.request()
    if (request.method() === 'GET') {
      requests.add(request)
      await gate.promise
    }
    await route.fallback()
  })
  return {
    release: gate.resolve,
    check(expected) {
      assert.equal(requests.size, 1)
      assert.deepEqual(statuses, expected)
    },
  }
}

async function enter(ctx) {
  const { page, sessionRow } = ctx
  page.setDefaultTimeout(5000)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const row = sessionRow('项目 A').locator('.thread-row')
  await row.click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  return { row, input: page.getByLabel('会话消息输入', { exact: true }) }
}

test('mobile return hides the editor during verification and restores the exact draft without sending', () =>
  reopen(false))
test('W07-040/092 reopening after multitouch and the menu restores the draft only after H086', () =>
  reopen(true))

function reopen(preview) {
  return withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      const { row, input } = await enter(ctx)
      const text = '返回列表前的合成草稿'
      await input.fill(text)
      await input.blur()
      await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
      const prior = await page.evaluate(() => history.state.codexRcOpenSession)
      // W07-092/040. Cancelling a preview and visiting the menu both precede return.
      const header = page.locator('.chat-header')
      const frame = page.locator('.workspace[data-swipe]')
      if (!preview) {
        await page.locator('.chat .transcript').evaluate((node) => {
          for (const [type, x, timeStamp] of [
            ['touchstart', 80, 5],
            ['touchmove', 170, 65],
            ['touchend', 260, 125],
          ]) {
            const e = new Event(type, { bubbles: true, cancelable: true })
            const points = [{ identifier: 8, clientX: x, clientY: 180 }]
            Object.defineProperties(e, {
              touches: { value: type === 'touchend' ? [] : points },
              changedTouches: { value: points },
              timeStamp: { value: timeStamp },
            })
            node.dispatchEvent(e)
          }
        })
      } else {
        await swipe(header, 240, -170, 0, 'hold')
        await frame.waitFor()
        await header.evaluate((node) => {
          const event = new Event('touchmove', { bubbles: true, cancelable: true })
          Object.defineProperty(event, 'touches', { value: [{ identifier: 7 }, { identifier: 10 }] })
          node.dispatchEvent(event)
        })
        await frame.waitFor({ state: 'hidden' })
        assert.equal(await page.locator('.session-menu-scrim').count(), 0)
        assert.deepEqual(await page.evaluate(() => history.state.codexRcOpenSession), prior)
        assert.equal(await input.inputValue(), text)
        await swipe(header, 240, -160)
        await ctx.menu.waitFor()
        assert.equal(await ctx.menu.locator('.menu-context h2').innerText(), '项目 A')
        assert.deepEqual(await page.evaluate(() => history.state.codexRcOpenSession), prior)
        await swipe(ctx.menu, 90, 180)
        await ctx.menu.waitFor({ state: 'hidden' })
        assert.equal(await input.inputValue(), text)
        // W07-037. Verify the held preview before committing the return to the list.
        const chat = page.locator('.chat .transcript')
        await swipe(chat, 80, 180, 0, 'hold')
        await frame.waitFor()
        assert.equal(await frame.getAttribute('data-swipe'), 'back')
        assert.ok(Number(await frame.evaluate((el) => el.style.getPropertyValue('--swipe'))) > 0)
        assert.deepEqual(await page.evaluate(() => history.state.codexRcOpenSession), prior)
        await chat.evaluate((node) => {
          const event = new Event('touchend', { bubbles: true, cancelable: true })
          Object.defineProperties(event, {
            touches: { value: [] },
            changedTouches: { value: [{ identifier: 7, clientX: 260, clientY: 200 }] },
          })
          node.dispatchEvent(event)
        })
      }
      await page.locator('.workspace.mobile-chat').waitFor({ state: 'hidden' })
      assert.equal(await page.evaluate(() => history.state?.codexRcOpenSession), null)
      await frame.waitFor({ state: 'hidden' })
      assert.equal(
        await page.locator('.workspace').evaluate((el) => el.style.getPropertyValue('--swipe')),
        '',
      )
      assert.equal(commandWrites.length, 0)
      const gate = await holdRead(page, control)
      try {
        await Promise.all([page.waitForRequest(control), row.click()])
        await page.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
        assert.equal(await input.inputValue(), '')
        assert.ok(await input.isDisabled())
        assert.equal(commandWrites.length, 0)
        gate.check([])
      } finally {
        gate.release()
      }
      await page.locator('.composer textarea:enabled').first().waitFor()
      assert.equal(await input.inputValue(), text)
      assert.deepEqual(await page.evaluate(() => history.state.codexRcOpenSession), prior)
      assert.equal(commandWrites.length, 0)
      gate.check([200])
    },
    preview ? { ...mobile, personal: { revision: 1, settings: { chatSwipeLeft: 'menu' } } } : mobile,
  )
}

// The server omits offline targets from the event. The older fixture also
// models a same-epoch revision where the directory is the first offline proof.
for (const change of ['removed', 'revision', 'retry before refresh']) {
  test('offline retires the rejected message and open retry dialog · ' + change, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, commandWrites, versions, targets } = ctx
      await page.addInitScript(() => {
        const waits = new Map()
        window.untilTarget = (value) => new Promise((resolve) => waits.set(value, resolve))
        window.WebSocket = class extends WebSocket {
          constructor(...args) {
            super(...args)
            this.addEventListener('message', ({ data }) => {
              const event = JSON.parse(data)
              if (event.type === 'targets.changed') {
                window.lastEast = event.targets.east?.revision ?? null
                waits.get(window.lastEast)?.(true)
              }
            })
          }
        }
      })
      await page.clock.install()
      const { input } = await enter(ctx)
      controls.rejectNext = true
      await input.fill('合成失败消息')
      const send = page.locator('button.send:enabled')
      await Promise.all([page.waitForResponse('**/targets/east/threads?*'), send.click()])
      const failed = page.getByRole('button', { name: '发送失败', exact: true })
      await failed.click()
      const retry = page.getByRole('dialog', { name: '重新发送消息？' })
      await retry.waitFor()
      await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 500)
      const read = page.waitForResponse(
        async (response) =>
          new URL(response.url()).pathname === '/api/v2/targets' &&
          (await response.json()).items.find((x) => x.id === 'east').connectionState === 'offline',
      )
      const east = versions.east
      const target = targets.find((t) => t.id === 'east')
      if (change === 'retry before refresh') {
        // The directory is offline before the next WebSocket update.
        // Let H086 still report attached as a stale independent response.
        const gate = Promise.withResolvers()
        await page.route('**/api/v2/targets', async (route) => {
          await gate.promise
          return route.fallback()
        })
        try {
          const [previous] = await Promise.all([
            page.waitForResponse(control),
            retry.getByRole('button', { name: '重新发送', exact: true }).click(),
          ])
          assert.equal(previous.status(), 200)
          const body = await previous.json()
          assert.deepEqual(
            [body.targetId, body.epoch, body.thread.id, body.thread.attached],
            ['east', east.epoch, ctx.a.id, true],
          )
          assert.equal(commandWrites.length, 1)
          target.connectionState = 'offline'
        } finally {
          gate.resolve()
        }
      } else {
        target.connectionState = 'offline'
        if (change === 'removed') delete versions.east
        else versions.east.revision++
        ctx.publish()
        versions.east = east
        await page.waitForFunction(
          (value) => (window.lastEast === value ? true : window.untilTarget(value)),
          change === 'removed' ? null : east.revision,
        )
        await page.clock.runFor(change === 'removed' ? 350 : 6250)
      }
      const [result] = await Promise.all([read, retry.waitFor({ state: 'hidden' })])
      assert.equal((await result.json()).items.find((x) => x.id === 'east').connectionState, 'offline')
      await failed.waitFor({ state: 'hidden' })
      assert.equal(await page.getByRole('button', { name: '重新发送', exact: true }).count(), 0)
      assert.equal(commandWrites.length, 1)
    }),
  )
}

test('W07-070/071 new target revision waits for its account and leaves an unrelated saved row alone', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, targets, commandWrites } = ctx
    await enter(ctx)
    const state = () => page.evaluate(() => history.state.codexRcOpenSession)
    await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
    const before = await state()
    const east = targets.find((t) => t.id === 'east')
    const pref = '**/targets/east/preferences'
    const gate = await holdRead(page, pref)
    const revision = ++east.configRevision
    try {
      await Promise.all([
        page.waitForResponse('**/api/v2/targets'),
        page.waitForRequest(pref),
        page.getByRole('button', { name: '扫描会话', exact: true }).click(),
      ])
      await page.waitForFunction((v) => history.state?.codexRcOpenSession?.revision === v, revision)
      assert.deepEqual(await state(), { ...before, revision, account: null })
      gate.check([])
    } finally {
      gate.release()
    }
    await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
    assert.deepEqual(await state(), { ...before, revision })
    await page.evaluate(() =>
      history.replaceState(
        {
          ...history.state,
          codexRcOpenSession: {
            ...history.state.codexRcOpenSession,
            threadId: 'unrelated',
          },
        },
        '',
      ),
    )
    const changed = await state()
    await page.getByRole('button', { name: '窗口内全屏', exact: true }).click()
    await page.locator('.workspace.chat-fullscreen').waitFor()
    assert.deepEqual(await state(), changed)
    gate.check([200])
    assert.equal(commandWrites.length, 0)
  }))
