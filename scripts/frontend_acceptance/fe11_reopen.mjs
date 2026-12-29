// Recheck the lifetime of a draft across mobile navigation and of a rejected
// message when the target goes offline. Both tests use synthetic events only.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const control = '**/targets/east/threads/shared/control'
const mobile = { hasTouch: true, viewport: { width: 390, height: 820 }, holdVersions: () => true }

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
  withWorkspaceFixture(async (ctx) => {
    const { page, commandWrites } = ctx
    const { row, input } = await enter(ctx)
    const text = '返回列表前的合成草稿'
    await input.fill(text)
    await input.blur()
    await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
    const prior = await page.evaluate(() => history.state.codexRcOpenSession)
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
    await page.locator('.workspace.mobile-chat').waitFor({ state: 'hidden' })
    assert.equal(await page.evaluate(() => history.state?.codexRcOpenSession), null)
    const gate = Promise.withResolvers()
    await page.route(control, async (route) => {
      await gate.promise
      await route.fallback()
    })
    try {
      await Promise.all([page.waitForRequest(control), row.click()])
      await page.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
      assert.equal(await input.inputValue(), '')
      assert.ok(await input.isDisabled())
      assert.equal(commandWrites.length, 0)
    } finally {
      gate.resolve()
    }
    await page.locator('.composer textarea:enabled').first().waitFor()
    assert.equal(await input.inputValue(), text)
    assert.deepEqual(await page.evaluate(() => history.state.codexRcOpenSession), prior)
    assert.equal(commandWrites.length, 0)
  }, mobile))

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
    const gate = Promise.withResolvers()
    const pref = '**/targets/east/preferences'
    await page.route(pref, async (route) => {
      await gate.promise
      return route.fallback()
    })
    const revision = ++east.configRevision
    try {
      await Promise.all([
        page.waitForResponse('**/api/v2/targets'),
        page.waitForRequest(pref),
        page.getByRole('button', { name: '扫描会话', exact: true }).click(),
      ])
      await page.waitForFunction((v) => history.state?.codexRcOpenSession?.revision === v, revision)
      assert.deepEqual(await state(), { ...before, revision, account: null })
    } finally {
      gate.resolve()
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
    assert.equal(commandWrites.length, 0)
  }))
