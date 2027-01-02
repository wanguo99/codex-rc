// A browser tap produces genuine touch and pointer events, but does not test a physical finger drag.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

test('W19-028 · ' + engine + ' · trusted title touch owns capture, button tap still changes size', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, sessionRow, controls, versions } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      await page.route('**/targets/east/threads/shared/details?*', (route) => {
        assert.equal(route.request().method(), 'GET')
        assert.equal(new URL(route.request().url()).searchParams.get('section'), 'plan')
        return route.fulfill({
          json: {
            targetId: 'east',
            threadId: a.id,
            epoch: versions.east.epoch,
            thread: a,
            lastPlan: { turnId: 'history', steps: [{ step: 'Review previous result', status: 'pending' }] },
          },
        })
      })
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').tap()
      await controls.waitForLiveSelection('east', a.id)
      const editor = page.getByLabel('会话消息输入', { exact: true })
      await editor.fill('Keep my message')
      const button = (root, name) => root.getByRole('button', { name, exact: true })
      const panel = page.getByRole('dialog', { name: '工作计划', exact: true })
      await button(page.locator('.chat-header'), '工作计划').tap()
      await panel.getByText('Review previous result', { exact: true }).waitFor()
      const large = await panel.boundingBox()
      await panel.evaluate((el) => {
        window.touches = []
        window.pointers = []
        document.addEventListener('pointerdown', (e) => {
          if (el.contains(e.target))
            window.pointers.push({
              id: e.pointerId,
              touch: e.pointerType === 'touch',
              trusted: e.isTrusted,
              captured: el.hasPointerCapture(e.pointerId),
            })
        })
        document.addEventListener(
          'touchstart',
          (e) => {
            if (el.contains(e.target))
              window.touches.push({ trusted: e.isTrusted, prevented: e.defaultPrevented })
          },
          { passive: false },
        )
      })
      await panel.locator('.task-title').tap({ position: { x: 6, y: 8 } })
      assert.deepEqual(await panel.boundingBox(), large)
      assert.ok(await panel.evaluate((el) => !el.hasPointerCapture(window.pointers[0].id)))
      await button(panel, '缩小工作计划').tap()
      await button(panel, '放大工作计划').waitFor()
      assert.ok((await panel.boundingBox()).height < large.height)
      await button(panel, '放大工作计划').tap()
      await button(panel, '缩小工作计划').waitFor()
      assert.deepEqual(await panel.boundingBox(), large)
      const events = await panel.evaluate((el) => ({
        touch: window.touches,
        pointer: window.pointers.map(({ id, ...event }) => ({
          ...event,
          released: !el.hasPointerCapture(id),
        })),
      }))
      assert.deepEqual(
        events.touch,
        [true, false, false].map((prevented) => ({ trusted: true, prevented })),
      )
      assert.deepEqual(
        events.pointer,
        [true, false, false].map((captured) => ({ touch: true, trusted: true, captured, released: true })),
      )
      await button(panel, '关闭工作计划').tap()
      await panel.waitFor({ state: 'detached' })
      assert.equal(await editor.inputValue(), 'Keep my message')
      for (const writes of [ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites])
        assert.deepEqual(writes, [])
    },
    { hasTouch: true, viewport: { width: 390, height: 820 } },
  ),
)
