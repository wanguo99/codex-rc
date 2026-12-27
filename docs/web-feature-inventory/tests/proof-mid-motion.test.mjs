import { assert, button, test } from './harness.mjs'
import { workbench, gone, phone, tick } from './workbench.mjs'

async function openLong({ page: p, open }) {
  const reads = []
  await p.route('**/targets/east/threads/shared/transcript*', (r) => {
    reads.push(new URL(r.request().url()).searchParams.get('cursor'))
    return r.fulfill({
      json: {
        targetId: 'east',
        threadId: 'shared',
        epoch: 'east-epoch',
        nextCursor: null,
        turns: [
          {
            id: 'first',
            status: 'completed',
            items: [
              {
                id: 'reply',
                type: 'agentMessage',
                text: Array.from({ length: 150 }, (_, i) => '阅读内容 ' + i).join('\n\n'),
              },
            ],
          },
        ],
      },
    })
  })
  await open()
  await p.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 1200)
  await p.evaluate(() => document.fonts.ready)
  await tick(p)
  return reads
}

test('the focused transcript allows native Arrow, Page, Home, End and Space scrolling', () =>
  workbench(async (ctx) => {
    const { page: p, chat } = ctx
    await openLong(ctx)
    await chat.focus()
    for (const [key, direction] of [
      ['Home', -1],
      ['PageDown', 1],
      ['ArrowDown', 1],
      ['ArrowUp', -1],
      ['Space', 1],
      ['PageUp', -1],
      ['End', 1],
    ]) {
      const before = await chat.evaluate((el) => {
        window.ended = false
        el.addEventListener('scrollend', () => (window.ended = true), { once: true })
        return el.scrollTop
      })
      await p.keyboard.press(key)
      await p.waitForFunction(() => window.ended)
      const after = await chat.evaluate((el) => [
        el.scrollTop,
        el.scrollHeight - el.clientHeight,
        el.classList.contains('follow-latest'),
      ])
      // CHECK proof-mid-scroll-keys
      assert.equal(Math.sign(after[0] - before), direction, key)
      if (key === 'Home') assert.deepEqual([after[0], after[2]], [0, false])
      if (key === 'End') assert.deepEqual([after[1] - after[0], after[2]], [0, true])
    }
  }))

test('pointer seek ignores secondary presses and stops immediately on loss of capture', () =>
  workbench(async (ctx) => {
    const { page: p, chat } = ctx
    await openLong(ctx)
    await chat.hover()
    await p.mouse.wheel(0, -400)
    const slider = p.getByRole('slider', { name: '当前回复阅读进度' })
    await slider.waitFor()
    await slider.evaluate((el) =>
      el.addEventListener('pointerdown', (e) => {
        window.trackId = e.pointerId
      }),
    )
    const box = await slider.boundingBox()
    const x = box.x + box.width / 2
    const y = (fraction) => box.y + 7 + (box.height - 14) * fraction
    const progress = async () => Number(await slider.getAttribute('aria-valuenow'))
    const dragging = p.locator('.transcript-jumps.dragging')
    const before = await progress()
    await slider.dispatchEvent('pointerdown', { isPrimary: false, pointerId: 41, button: 0, clientY: y(0.6) })
    await slider.dispatchEvent('pointerdown', { isPrimary: true, pointerId: 42, button: 2, clientY: y(0.5) })
    assert.equal(await dragging.count(), 0)
    assert.equal(await progress(), before)
    await p.mouse.move(x, y(0.32))
    await p.mouse.down()
    try {
      await dragging.waitFor()
      await tick(p)
      // CHECK proof-mid-scrub-start
      assert.ok(Math.abs((await progress()) - 32) <= 1)
      assert.equal(await slider.evaluate((el) => el.hasPointerCapture(window.trackId)), true)
      await slider.evaluate((el) => el.releasePointerCapture(window.trackId))
      await p.mouse.move(x, y(0.8))
      await gone(dragging)
      await tick(p)
      // CHECK proof-mid-scrub-loss
      assert.equal(await slider.evaluate((el) => el.hasPointerCapture(window.trackId)), false)
      assert.ok(Math.abs((await progress()) - 32) <= 1)
    } finally {
      await p.mouse.up()
    }
  }))

test('a single touch seeks to the tapped progress and the latest button restores follow', () =>
  workbench(async (ctx) => {
    const { page: p, chat } = ctx
    const reads = await openLong(ctx)
    await chat.evaluate((el) => {
      el.dispatchEvent(new TouchEvent('touchmove'))
      el.scrollTop -= 500
      el.dispatchEvent(new Event('scroll'))
    })
    const slider = p.getByRole('slider', { name: '当前回复阅读进度' })
    await slider.waitFor()
    const rect = await slider.boundingBox()
    await p.touchscreen.tap(rect.x + rect.width / 2, rect.y + 7 + (rect.height - 14) * 0.38)
    await tick(p)
    // CHECK proof-mid-scrub-tap
    assert.ok(Math.abs(Number(await slider.getAttribute('aria-valuenow')) - 38) <= 1)
    assert.equal(await p.locator('.transcript-jumps.dragging').count(), 0)
    const latest = button(p, '跳到最新消息')
    const count = reads.length
    const refreshed = p.waitForResponse('**/threads/shared/transcript*')
    await latest.tap()
    await refreshed
    await gone(latest)
    // CHECK proof-mid-latest-tap
    assert.deepEqual(reads.slice(count), [null])
    assert.ok(
      await chat.evaluate(
        (el) =>
          el.classList.contains('follow-latest') &&
          Math.abs(el.scrollHeight - el.clientHeight - el.scrollTop) < 2,
      ),
    )
  }, phone))

test('retrying after leaving the end clears the bookmark without discarding an intervening draft', () =>
  workbench(async (ctx) => {
    const { page: p, input, controls, chat, commandWrites } = ctx
    await openLong(ctx)
    controls.rejectNext = true
    await input.fill('重发保留')
    await p.locator('button.send:enabled').waitFor()
    await input.press('Enter')
    const failed = button(p, '发送失败')
    await failed.waitFor()
    await input.fill('独立草稿')
    await p.locator('button.send:enabled').waitFor()
    await chat.evaluate((el) => {
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: -700 }))
      el.scrollTop = 400
      el.dispatchEvent(new Event('scroll'))
      window.dispatchEvent(new Event('pagehide'))
    })
    await p.waitForFunction(() =>
      history.state?.codexRcReadingPositions?.some((item) => item.mark?.turn === 'first'),
    )
    // Activate without an automatic focus scroll to the off-screen failed item.
    await failed.evaluate((el) => el.click())
    const retry = button(p, '重新发送')
    await retry.waitFor()
    assert.ok(await chat.evaluate((el) => !el.classList.contains('follow-latest')))
    await retry.click()
    await p.locator('.composer-stop:enabled').waitFor()
    await tick(p)
    // CHECK proof-mid-retry-follow
    assert.deepEqual(
      commandWrites.map((c) => c.body.text),
      ['重发保留', '重发保留'],
    )
    assert.equal(await input.inputValue(), '独立草稿')
    assert.ok(
      await chat.evaluate(
        (el) =>
          el.classList.contains('follow-latest') &&
          Math.abs(el.scrollHeight - el.clientHeight - el.scrollTop) < 2,
      ),
    )
    assert.ok(await p.evaluate(() => history.state.codexRcReadingPositions.every((item) => !item.mark)))
  }))
