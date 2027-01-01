import { check } from './check.mjs'

const nested = (blocks) =>
  blocks.evaluateAll((rows) => rows.map((r) => r.querySelectorAll('.message').length))
const size = (row) => row.evaluate((el) => el.getBoundingClientRect().height)
export async function blocks(p, blocks) {
  const split = 'W12-150',
    active = 'W12-151',
    short = 'W12-154'
  const counts = await nested(blocks)
  check(split, counts, [...Array(8).fill(15), 0])
  check(
    active,
    [counts.at(-1), await p.evaluate(() => window.reader.transcript.value.turns.map((t) => t.id))],
    [0, ['turn']],
  )
  check(
    short,
    [
      await p.locator('.message').count(),
      await p.locator('.turn-placeholder').count(),
      await p.evaluate(() => window.reads.value),
    ],
    [120, 0, 1],
  )
  await p.evaluate(() => (window.originalTail = document.querySelectorAll('.turn')[7]))
}
export async function fallback(p, blocks) {
  const id = 'W12-156',
    split = 'W12-150'
  check(
    id,
    [
      await nested(blocks),
      await p.evaluate(() => [typeof IntersectionObserver, window.reads.value]),
      await p.locator('.turn-placeholder').count(),
    ],
    [[...Array(8).fill(15), 1, 0], ['undefined', 1], 0],
  )
  check(split, await blocks.nth(8).evaluate((el) => el === window.originalTail), true)
}
export async function long(p, live) {
  const virtual = 'W12-153',
    match = 'W12-163'
  const slot = await p
    .locator('.turn')
    .evaluateAll((rows) => rows.findIndex((el) => el.classList.contains('turn-placeholder')))
  const block = p.locator('.turn').nth(slot)
  check(
    virtual,
    [
      slot > 0,
      await block.getAttribute('aria-hidden'),
      (await size(block)) > 0,
      await block.locator('.message').count(),
      await live.getAttribute('aria-checked'),
    ],
    [true, 'true', true, 0, 'true'],
  )
  const index = slot * 15
  await p.evaluate((i) => {
    window.match.value = { turnId: 'turn', itemId: 'm' + i, key: JSON.stringify(['turn', 'm' + i]) }
  }, index)
  const node = block.locator('.message-match')
  await node.waitFor({ state: 'attached' })
  check(
    match,
    [
      await node.getAttribute('data-message-key'),
      await block.getAttribute('aria-hidden'),
      await p.evaluate(() => window.reader.chat.value.scrollTop),
    ],
    [JSON.stringify(['turn', 'm' + index]), null, 0],
  )
  await p.evaluate(() => (window.match.value = null))
  await node.waitFor({ state: 'detached' })
  check(
    match,
    [await block.getAttribute('aria-hidden'), await p.evaluate(() => window.reader.extraPins.value.size)],
    ['true', 0],
  )
}
export async function focused(row, target) {
  const id = 'W12-158'
  check(
    id,
    [await target.evaluate((el) => el === document.activeElement), await row.getAttribute('aria-hidden')],
    [true, null],
  )
}
export async function copy(row, target) {
  const id = 'W12-159'
  check(
    id,
    [
      await target.evaluate((el) => getSelection().toString() === el.textContent),
      await row.getAttribute('aria-hidden'),
    ],
    [true, null],
  )
}
export async function hidden(row, before) {
  const id = 'W12-157'
  check(
    id,
    [await size(row), await row.getAttribute('aria-hidden'), await row.locator('button').count()],
    [before, 'true', 0],
  )
}
export async function changed(row, before) {
  const id = 'W12-161'
  check(id, [(await size(row)) > before, await row.getAttribute('aria-hidden')], [true, 'true'])
}
export async function narrow(row, longer) {
  const id = 'W12-160'
  check(
    id,
    [
      (await size(row)) > longer,
      await row.evaluate((el) => el.clientWidth),
      await row.getAttribute('aria-hidden'),
    ],
    [true, 180, 'true'],
  )
}
export async function shown(row, target) {
  const id = 'W12-157'
  check(
    id,
    [
      await row.getAttribute('aria-hidden'),
      await target.textContent(),
      await row.evaluate((el) => el.style.height),
    ],
    [null, '测试行'.repeat(40), ''],
  )
}
export async function pins(p, protectedKeys) {
  const activity = 'W12-176',
    sending = 'W12-177',
    echo = 'W12-178',
    match = 'W12-175'
  check(
    activity,
    protectedKeys.filter((k) => k.startsWith('["turn"')),
    ['["turn","m15"]'],
  )
  check(sending, [protectedKeys.includes('prior'), protectedKeys.includes('ignored')], [true, false])
  check(echo, protectedKeys.includes('echo'), true)
  check(match, [protectedKeys.includes('matched'), await p.locator('.message-match').count()], [true, 1])
  await p.evaluate(() => (window.outgoing.value[0].state = 'confirmed'))
  const remaining = await p.evaluate(() => [...window.reader.extraPins.value])
  check(sending, remaining.includes('prior'), false)
  check(echo, remaining.includes('echo'), false)
}
export async function expanded(p) {
  const original = 'W12-174',
    match = 'W12-175',
    activity = 'W12-176'
  const pins = () => p.evaluate(() => [...window.reader.extraPins.value])
  const key = '["turn","m30"]'
  check(
    original,
    [(await pins()).includes(key), await p.getByText('合成展开文字', { exact: true }).isVisible()],
    [true, true],
  )
  await p.evaluate(() => (window.match.value = null))
  check(match, [(await pins()).includes('matched'), (await pins()).includes(key)], [false, true])
  await p.evaluate(() => window.app.unmount())
  check(activity, await pins(), [])
  check(original, (await pins()).includes(key), false)
}
export async function trimmed(p, info) {
  const unmeasured = 'W12-168',
    hidden = 'W12-169',
    anchor = 'W12-170',
    loaded = 'W12-171',
    visible = 'W12-172',
    focused = 'W12-173'
  check(unmeasured, [info.zero, info.stillLarge], [true, false])
  check(hidden, [info.hidden, info.kept.length], [true, 6])
  check(anchor, [info.kept.includes('t1'), info.kept.includes('t4')], [true, false])
  check(loaded, [info.kept.includes('t3'), info.kept.includes('t5')], [true, false])
  check(visible, [info.kept[0], info.kept.includes('t6')], ['t0', false])
  check(
    focused,
    [
      await p.evaluate(() => document.activeElement.dataset.messageKey),
      info.kept.includes('t2'),
      info.kept.includes('t7'),
    ],
    ['["t2","row"]', true, false],
  )
}
export async function cleanup(p, records) {
  const rebind = 'W12-254',
    dispose = 'W12-255'
  check(
    rebind,
    [records[0], records[1].map((record) => record[0])],
    [
      [true, false],
      [true, false, false],
    ],
  )
  check(
    dispose,
    [records[1].map((record) => record.slice(1)), await p.locator('.turn').count()],
    [Array(3).fill(['交叉', '宽度']), 0],
  )
}
