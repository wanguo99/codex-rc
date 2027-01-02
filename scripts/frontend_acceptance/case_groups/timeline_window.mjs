import { check } from './check.mjs'

export async function fold(p) {
  const paused = 'W12-182',
    merged = 'W12-181',
    restored = 'W12-184'
  const omitted = p.getByText('历史较长，已暂停自动加载。', { exact: true })
  const old = p.getByRole('button', { name: '加载更早消息', exact: true })
  const reload = p.getByRole('button', { name: '重新加载已收起的记录', exact: true })
  const chat = p.locator('.transcript')
  const anchor = chat.locator('[data-message-key]').filter({ hasText: '0 / 12' }).first()
  const offset = () =>
    anchor.evaluate(
      (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
    )
  const read = () => p.evaluate(() => window.pageReads.slice(5))
  const state = () =>
    p.evaluate(() => [
      window.reader.transcript.value.turns.map((t) => t.id),
      window.reader.historyLimited.value,
      window.reader.trimmedTop.value,
      window.reader.trimmedGaps.value.size,
    ])
  await p.evaluate(async () => {
    const r = window.reader,
      scope = r.selected.value
    r.reset()
    r.clearCache()
    await r.load(scope, 'open')
    for (let i = 0; i < 3; i++) await r.load(scope, 'older')
    const v = r.chat.value
    v.dispatchEvent(new WheelEvent('wheel'))
    v.scrollTop -= 70
    v.dispatchEvent(new Event('scroll'))
    getSelection().selectAllChildren(v.querySelector('[data-message-key*=\'"t0"\'] .bubble'))
    await r.load(scope, 'older')
  })
  await omitted.waitFor()
  check(
    paused,
    [await read(), await state(), await old.isEnabled(), await p.evaluate(() => !getSelection().isCollapsed)],
    [[0, 1, 2, 3, 4], [['t4', 't3', 't2', 't1', 't0'], true, false, 0], true, true],
  )
  await p.evaluate(() => getSelection().removeAllRanges())
  const top = await offset()
  await old.evaluate((el) => el.click())
  await reload.waitFor()
  const [kept, limited, head, gaps] = await state()
  check(
    merged,
    [
      kept.length,
      kept[0],
      kept.at(-1),
      limited,
      head,
      gaps,
      await reload.count(),
      await omitted.count(),
      await p.getByRole('button', { name: /尚未同步/ }).count(),
    ],
    [4, 't5', 't0', false, false, 1, 1, 0, 0],
  )
  const missing = [1, 2, 3, 4].filter((n) => !kept.includes('t' + n))
  check(merged, missing[1] - missing[0], 1)
  await reload.evaluate((el) => el.click())
  await p.waitForFunction(() => !window.reader.busy.value)
  check(
    restored,
    [
      await read(),
      (await state())[0].includes('t' + missing[0]),
      Math.abs((await offset()) - top) < 3,
      await reload.count(),
    ],
    [[0, 1, 2, 3, 4, 5, missing[0]], true, true, 1],
  )
}
