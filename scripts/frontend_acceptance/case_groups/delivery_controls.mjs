import { check } from './check.mjs'

export async function tap(text, stop, input, writes) {
  const [id, turn, count] = { 开始: ['W17-022', null, 1], 补充: ['W17-024', 'fixture-active', 2] }[text]
  const { action, body } = writes.at(-1)
  check(
    id,
    [writes.length, action, body.text, body.expectedTurnId, await stop.isVisible(), await input.inputValue()],
    [count, 'message', text, turn, true, ''],
  )
}
export async function phone(modal, writes) {
  await modal.waitFor()
  check('W17-171', [await modal.isVisible(), writes.map((e) => e.action)], [true, ['message', 'message']])
}
export async function cancel(modal, stop, writes) {
  check('W17-198', [await modal.count(), await stop.isEnabled(), writes.length], [0, true, 2])
}
export async function confirm(modal, stop, writes) {
  check(
    'W17-207',
    [
      await modal.count(),
      await stop.count(),
      writes.length,
      writes.at(-1).action,
      writes.at(-1).body.expectedTurnId,
    ],
    [0, 0, 3, 'interrupt', 'fixture-active'],
  )
}
export async function chat(page, writes) {
  const stop = page.locator('.composer-stop:enabled')
  await stop.press('Escape')
  const modal = page.getByRole('dialog', { name: '停止当前任务？' })
  await modal.waitFor()
  check('W17-173', [await modal.isVisible(), writes.length], [true, 0])
  await modal.getByRole('button', { name: '取消' }).click()
  await modal.waitFor({ state: 'hidden' })
}
export async function blocked(page, writes) {
  check(
    'W17-169',
    [await page.locator('.composer-stop').isDisabled(), writes.map((x) => x.action)],
    [true, ['interrupt', 'interrupt']],
  )
}
export async function ignored(page, writes) {
  check(
    'W17-177',
    [await page.getByRole('dialog', { name: '停止当前任务？' }).count(), writes.length],
    [0, 2],
  )
  check(
    'W17-212',
    [
      await page.getByRole('button', { name: '核对操作', exact: true }).isVisible(),
      await page.locator('.composer-stop').isDisabled(),
      writes.at(-1).body.expectedTurnId,
      writes.length,
    ],
    [true, true, 'task', 2],
  )
}
export function enter(writes) {
  check(
    'W17-208',
    [
      writes.map((x) => [x.action, x.body.expectedTurnId]),
      new Set(writes.map((x) => x.body.operationId)).size,
    ],
    [
      [
        ['interrupt', 'task'],
        ['interrupt', 'task'],
      ],
      2,
    ],
  )
}
export function versions(writes, revised) {
  const [first, second] = writes.map((e) => e.body)
  check(
    'W17-061',
    [first.expectedTurnId, first.inputVersion === revised.inputVersion, first.followCurrent, first.text],
    ['task', true, true, '同轮次追加'],
  )
  check(
    'W17-165',
    [
      second.expectedTurnId,
      second.inputVersion === revised.inputVersion,
      second.followCurrent,
      second.operationId !== first.operationId,
      second.text,
    ],
    ['task', true, undefined, true, '同轮次追加'],
  )
}

export async function sending(page, marker, send, style) {
  const reduced = await style(marker)
  try {
    await page.emulateMedia({ reducedMotion: 'no-preference' })
    await page.waitForFunction(() => !matchMedia('(prefers-reduced-motion: reduce)').matches)
    check(
      'W17-129',
      [reduced, await style(marker), await send.isDisabled(), await send.getAttribute('aria-busy')],
      [['none', 'dotted'], ['scan-spin', 'solid'], true, 'true'],
    )
  } finally {
    await page.emulateMedia({ reducedMotion: 'reduce' })
  }
}
export async function wait(marker, send, style, records) {
  check(
    'W17-130',
    [
      await marker.isVisible(),
      await style(marker),
      await send.getAttribute('aria-busy'),
      records.at(-1).state,
    ],
    [true, ['none', 'dotted'], 'false', 'awaiting_confirmation'],
  )
}
export async function key(page, methods, reviewed, record, writes) {
  check(
    'W17-139',
    [methods, record.operationId === writes[0].body.operationId, record.reviewed, writes.length],
    [['GET'], true, true, 1],
  )
  check(
    'W17-144',
    [record.state, await reviewed.isVisible(), await page.getByRole('button', { name: '重新发送' }).count()],
    ['unknown', true, 0],
  )
}
export async function resolved(methods, record, bubble, reviewed, writes) {
  check(
    'W17-140',
    [methods, record.operationId === writes[0].body.operationId, record.state, writes.length],
    [['GET'], true, 'confirmed', 1],
  )
  check(
    'W17-143',
    [await reviewed.count(), await bubble.isVisible(), await bubble.locator('.message-delivery').count()],
    [0, true, 0],
  )
}
export async function lost(page, code, text, writes) {
  if (code !== 403) return
  check(
    'W17-125',
    [
      await page.getByText(text, { exact: true }).count(),
      await page.getByRole('button', { name: '发送失败', exact: true }).count(),
      writes.length,
    ],
    [0, 0, 1],
  )
}
export async function hold(page, loads, writes) {
  check(
    'W17-128',
    [loads, await page.getByRole('button', { name: '发送失败', exact: true }).count(), writes.length],
    [0, 1, 1],
  )
}
export async function selected(stop, input, writes) {
  check('W17-213', [await stop.isVisible(), await input.inputValue(), writes], [true, '历史输入 A', []])
}
export function late(states) {
  check(
    'W17-216',
    [states.seen.slice(0, 2), states.pending],
    [
      [
        ['message', 'awaiting_confirmation', 'before'],
        ['message', 'awaiting_confirmation', 'before'],
      ],
      1,
    ],
  )
  check(
    'W17-217',
    [states.seen.at(-1), states.after],
    [
      ['message', 'rejected', 'before'],
      [0, '', []],
    ],
  )
}
export async function pending(method, page, upload, writes) {
  const id = { desktop: 'W17-218', phone: 'W17-219', keyboard: 'W17-220' }[method]
  check(
    id,
    [
      await upload.progress.isVisible(),
      await page.locator('button.send').getAttribute('aria-busy'),
      writes.length,
    ],
    [true, 'true', 0],
  )
}
export async function delivered(method, upload, input, writes, oneFile) {
  const id = { desktop: 'W17-218', phone: 'W17-219', keyboard: 'W17-220' }[method]
  check(
    id,
    [
      writes.map((x) => [x.body.text, x.body.images, x.body.files]),
      upload.outgoing,
      await upload.progress.count(),
      await upload.done.count(),
      await input.inputValue(),
    ],
    [[['单独传输', undefined, undefined]], oneFile, 0, 0, ''],
  )
}
export async function retry(page, modal, input, note, writes) {
  check(
    'W17-221',
    [
      await modal.count(),
      await input.inputValue(),
      await note.isVisible(),
      await page.getByRole('button', { name: '发送失败' }).count(),
      writes.map((x) => x.body.text),
    ],
    [0, '其他草稿', true, 1, ['待核对原稿']],
  )
}
