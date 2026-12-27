import { check } from './check.mjs'

export async function hover(p, item, target) {
  const id = item === '跳到回复开头' ? 'W12-259' : 'W12-260'
  const read = () =>
    target.evaluate((el) => {
      const box = document.createElement('div')
      box.style.backgroundColor = 'var(--floating-bg)'
      el.parentElement.appendChild(box)
      const style = getComputedStyle(el),
        result = [
          style.opacity,
          style.backgroundColor === getComputedStyle(box).backgroundColor,
          scrollX,
          scrollY,
        ]
      box.remove()
      return result
    })
  const [opacity, floating, x, y] = await read()
  check(id, [opacity, floating], ['1', true])
  await p.mouse.move(0, 0)
  check(id, await read(), ['0.68', false, x, y])
}
export async function escape(p, input, query, writes) {
  const id = 'W12-265'
  check(
    id,
    [
      await input.isVisible(),
      await input.inputValue(),
      await query.isVisible(),
      await p.locator('.workspace.chat-reading').count(),
      await p.locator('.chat-header').isVisible(),
      writes.length,
    ],
    [true, '查找不提交草稿', false, 0, true, 0],
  )
}

export async function failed(cursors, retry, earlier, message) {
  const id = 'W12-107'
  check(
    id,
    [cursors, await retry.isEnabled(), await message(earlier).count()],
    [[null, null, 'gap', 'earlier'], true, 0],
  )
}
export async function retried(cursors, retry, earlier, message, gaps) {
  const id = 'W12-107'
  check(
    id,
    [cursors, await retry.count(), await message(earlier).count(), await gaps.count()],
    [[null, null, 'gap', 'earlier', 'earlier'], 0, 1, 1],
  )
}
export async function stopped(chat, cursors, older, retry) {
  const blocked = 'W12-276',
    warning = 'W12-099'
  const alert = chat.getByRole('alert'),
    details = alert.locator('summary')
  check(
    blocked,
    [
      cursors,
      await older.isEnabled(),
      await retry.isEnabled(),
      (await chat.innerText()).includes('首屏仍可阅读。'),
    ],
    [[null, 'older'], true, true, true],
  )
  await details.click()
  check(
    warning,
    [
      (await alert.innerText()).includes('更早记录暂未加载'),
      (await alert.innerText()).includes('合成历史读取失败'),
      await older.isEnabled(),
    ],
    [true, true, true],
  )
  await details.click()
}
export async function previous(chat, cursors, older, retry) {
  const id = 'W12-077'
  check(
    id,
    [
      cursors,
      await retry.count(),
      await older.count(),
      await chat.getByText('手动取回的旧页', { exact: true }).count(),
      (await chat.innerText()).includes('首屏仍可阅读。'),
    ],
    [[null, 'older', 'older'], 0, 0, 1, true],
  )
}
export async function anchor(p) {
  const location = 'W12-080',
    follow = 'W12-084',
    busy = 'W12-099'
  const offset = await p.evaluate(async () => {
    const r = window.reader,
      v = r.chat.value
    const page = (name, count, cursor) => ({
      turns: [
        {
          id: name,
          status: 'completed',
          items: Array.from({ length: count }, (_, i) => ({
            id: name + i,
            type: 'agentMessage',
            text: name + i,
          })),
        },
      ],
      nextCursor: cursor,
    })
    v.style.overflowAnchor = 'auto'
    window.bookmark = null
    void window.load('open')
    await window.finish(page('recent', 52, 'cursor'))
    const tail = () => Math.abs(v.scrollHeight - v.clientHeight - v.scrollTop) < 1
    const followed = [r.following.value, tail()]
    v.style.height = '209px'
    const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    await frames()
    followed.push(r.following.value, tail())
    r.following.value = false
    v.scrollTop = 183
    const top = v.getBoundingClientRect().top
    const anchor = () =>
      Array.from(v.querySelectorAll('p')).find((row) => row.getBoundingClientRect().bottom > top)
    const start = [anchor().textContent, anchor().getBoundingClientRect().top, v.scrollTop]
    void window.load('older')
    await window.finish(429)
    const failure = [
      r.error.value,
      r.historyDetail.value,
      r.transcript.value.turns.map((t) => t.id),
      typeof r.retryHistory.value,
    ]
    const writes = []
    const observer = new MutationObserver(() => writes.push(v.style.overflowAnchor))
    observer.observe(v, { attributes: true, attributeFilter: ['style'] })
    r.retryHistory.value()
    const busy = r.busy.value
    await window.finish(page('past', 24, null))
    observer.disconnect()
    const position = [
      anchor().textContent === start[0],
      Math.abs(anchor().getBoundingClientRect().top - start[1]) < 1,
      v.scrollTop > start[2],
      writes.includes('none'),
      v.style.overflowAnchor,
    ]
    const after = v.scrollTop
    v.style.height = '258px'
    await frames()
    followed.push(r.following.value, v.scrollTop === after)
    return { followed, position, failure, busy, cursor: window.requests.at(-1).q.cursor }
  })
  check(location, offset.position, [true, true, true, true, 'auto'])
  check(follow, offset.followed, [true, true, true, true, false, true])
  check(busy, offset.failure, ['更早记录暂未加载', '模拟拒绝', ['recent'], 'function'])
  check('W12-107', [offset.cursor, offset.busy], ['cursor', true])
}
