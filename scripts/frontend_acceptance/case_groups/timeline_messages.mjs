import { check } from './check.mjs'

export async function hover(type, clock, title) {
  const id = { userMessage: 'W13-012', agentMessage: 'W13-013', search: 'W13-014' }[type]
  check(
    id,
    [
      await clock.getAttribute('aria-label'),
      await clock.getAttribute('aria-expanded'),
      /开始：.*01:02:03/.test(title) && /UTC|GMT/.test(title),
      /完成：.*01:04:05/.test(title),
    ],
    [title, 'false', true, type !== 'userMessage'],
  )
}
export async function clock(p, clock, full, open) {
  const section = await clock.evaluate((el) =>
    el.closest('.user') ? 'user' : el.closest('.agent') ? 'reply' : 'search',
  )
  const [show, hide] = {
    user: ['W13-015', 'W13-018'],
    reply: ['W13-016', 'W13-019'],
    search: ['W13-017', 'W13-020'],
  }[section]
  if (open) {
    const title = await clock.getAttribute('title')
    check(
      show,
      [
        await full.innerText(),
        await clock.getAttribute('aria-expanded'),
        await full.getAttribute('role'),
        /09:04:00.*09:06:00/.test(title),
      ],
      [title, 'true', 'status', true],
    )
  } else {
    check(
      hide,
      [
        await full.count(),
        await clock.getAttribute('aria-expanded'),
        await clock.isEnabled(),
        (await clock.innerText()).includes('09:04'),
      ],
      [0, 'false', true, true],
    )
  }
}
export async function copied(p, copy, user) {
  const id = 'W13-004'
  check(
    id,
    [await p.evaluate(() => window.copies), await copy.innerText(), user.text],
    [[user.text], '已复制', '**按原样**\n[image]'],
  )
}
export async function recovered(p, copy) {
  const id = 'W13-006'
  check(
    id,
    [
      await copy.innerText(),
      await copy.getAttribute('title'),
      await p.getByText('已复制', { exact: true }).count(),
      await p.evaluate(() => window.copies.length),
    ],
    ['复制', '复制消息', 0, 1],
  )
}
export async function model(p) {
  const id = 'W13-003'
  const model = p.getByTitle('该轮重路由模型：fixture-model')
  check(
    id,
    [
      await model.innerText(),
      await model.evaluate((el) => !!el.closest('.agent')),
      await p.locator('.agent strong').innerText(),
    ],
    ['fixture-model', true, '已处理'],
  )
}
export async function pending(p, more) {
  const id = 'W13-034'
  check(id, [await more.isDisabled(), await p.evaluate(() => window.reads)], [true, [['text', 0]]])
}
export async function agent(p, more) {
  const id = 'W13-033'
  check(
    id,
    [
      await p.evaluate(() => window.reads),
      await more.count(),
      await p.locator('.agent .markdown-body p').allTextContents(),
      await p.getByText('合成读取失败').count(),
    ],
    [
      [
        ['text', 0],
        ['text', 8],
        ['text', 8],
      ],
      0,
      ['完整段一', '完整段二'],
      0,
    ],
  )
}
const page = (offset) => ({ turnId: 'turn', field: 'text', archived: 'false', offset })
export async function first(chat, calls, more) {
  const id = 'W13-030'
  check(
    id,
    [
      calls,
      await more.isEnabled(),
      await chat.getByText('用户长文预览', { exact: true }).count(),
      await chat.locator('.user .bubble').innerText(),
    ],
    [[page('0')], true, 0, '用户正文'],
  )
}
export async function last(p, chat, calls, more) {
  const id = 'W13-032'
  check(
    id,
    [
      calls,
      await more.count(),
      await chat.locator('.user .bubble').innerText(),
      await p.evaluate(() => window.copied),
    ],
    [[page('0'), page('4')], 0, '用户正文后段', '用户正文后段'],
  )
}
export async function imageLines(bubble) {
  const id = 'W13-021'
  const raw = await bubble.textContent()
  check(id, [(raw.match(/\[image\]/g) ?? []).length, raw.split('加载图片')[0]], [1, '[image]\n末尾文本'])
}
export async function jpeg(p, bubble, retry) {
  const id = 'W13-024'
  check(
    id,
    [
      await bubble
        .locator('img')
        .evaluateAll((nodes) => nodes.map((el) => el.src.startsWith('data:image/jpeg;base64,'))),
      await retry.isVisible(),
      await p.evaluate(() => window.releases),
    ],
    [[true], true, 0],
  )
}
export async function cancelled(p, bubble) {
  const cancel = 'W13-028',
    watch = 'W13-027'
  check(
    cancel,
    [
      await p.evaluate(() => [window.reads[1].signal.aborted, window.releases]),
      await bubble.locator('img').count(),
    ],
    [[true, 0], 0],
  )
  check(
    watch,
    await p.evaluate(() => [
      window.props.item.clientId,
      window.reads.length,
      window.reads[2].field,
      window.reads[2].offset,
      window.reads[2].signal.aborted,
    ]),
    ['b', 3, 'images', 0, false],
  )
}
export async function loaded(p, bubble) {
  const id = 'W13-027'
  check(id, [await bubble.locator('img').count(), await p.evaluate(() => window.releases)], [2, 1])
}
