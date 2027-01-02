// H094, then H070, through the same device and real read adapter. No browser route rewrites.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  login,
  fixture,
  pair,
  check,
  button,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const { select, permit } = readerAccess()
const rust = mode === 'rust'

async function run(page, _writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = select(base, id)
  const items = path + '/items/'
  const pending = base + '/pending'
  const requests = [],
    responses = []
  const scoped = (r) => r.url().startsWith(items) || r.url() === pending
  page.on('request', (r) => {
    if (scoped(r)) requests.push(r)
  })
  page.on('response', (r) => {
    if (scoped(r)) responses.push(r)
  })
  const reads = (key) => responses.filter((r) => r.url().startsWith(items + key + '?'))
  const result = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
  await activate(row)
  const first = await result
  const data = await first.json()
  const turn = data.turns[0]
  const [essay, answer, photo] = turn.items
  function valid(r, key, offset) {
    const q = new URL(r.url()).searchParams
    return (
      r.request().method() === 'GET' &&
      r.request().headers()['x-rc-device'] === deviceId &&
      r.url().startsWith(items + key + '?') &&
      q.get('turnId') === turn.id &&
      q.get('offset') === String(offset) &&
      q.get('archived') === 'false' &&
      (key === 'photo'
        ? q.get('images') === 'true' && !q.has('field')
        : q.get('field') === 'text' && !q.has('images'))
    )
  }
  async function confirmed(r) {
    const next = responses.slice(responses.indexOf(r) + 1).find((v) => v.url() === pending)
    if (
      !next?.ok() ||
      next.request().headers()['x-rc-device'] !== deviceId ||
      requests.indexOf(next.request()) <= requests.indexOf(r.request())
    )
      return false
    const index = await next.json()
    return index.targetId === target.id && index.epoch === data.epoch
  }
  check(
    'FE5.segments.scope',
    first.ok() &&
      data.targetId === target.id &&
      data.threadId === id &&
      !!data.epoch &&
      turn.id === 'synthetic-turn' &&
      essay.id === 'essay' &&
      essay.truncatedText &&
      photo.id === 'photo' &&
      answer.id === 'answer' &&
      answer.truncatedText &&
      !JSON.stringify(data).includes('data:image/'),
    '同一轮含两条截断文字和一条图片消息，首屏没有图片数据',
  )
  const chat = page.locator('.chat .transcript')
  const box = chat.locator('.message.user .bubble').filter({ hasText: 'caption' })
  const retry = button(box, '图片暂不可用 · 重试')
  const images = box.locator('img')
  await chat.locator('.message.agent .markdown-body').waitFor()
  await box.scrollIntoViewIfNeeded()
  if (rust) {
    check(
      'W13-026.blocked',
      !photo.imageLines &&
        photo.text === 'caption\n[图片]\n[图片]' &&
        (await box.innerText()).includes('[图片]') &&
        !(await images.count()) &&
        !(await retry.count()) &&
        !reads('photo').length,
      'Rust 缺原生图片行号，仅有两个占位，不生成预览重试入口或读取图片',
    )
  } else {
    await retry.waitFor()
    await images.first().waitFor()
    const a = reads('photo')[0]
    const partial = (await a.json()).images
    check(
      'W13-024.partial',
      photo.imageLines.join() === '1,2' &&
        valid(a, 'photo', 0) &&
        a.ok() &&
        (await confirmed(a)) &&
        partial.length === 2 &&
        partial[1] === null &&
        partial[0].startsWith('data:image/jpeg;base64,') &&
        (await images.count()) === 1 &&
        (await images.getAttribute('src')) === partial[0] &&
        (await retry.isEnabled()),
      '两条图片行只返回一项有效 JPEG，保留该预览和重试按钮，核对连接代次',
    )
    await activate(retry)
    await images.nth(1).waitFor()
    await retry.waitFor({ state: 'detached' })
    const b = reads('photo')[1]
    const complete = (await b.json()).images
    check(
      'W13-026',
      reads('photo').length === 2 &&
        valid(b, 'photo', 0) &&
        b.ok() &&
        (await confirmed(b)) &&
        complete.length === 2 &&
        (await images.evaluateAll(async (nodes, urls) => {
          await Promise.all(nodes.map((n) => n.decode()))
          return (
            nodes.length === 2 &&
            nodes.every(
              (n, i) =>
                n.src === urls[i] &&
                n.src.startsWith('data:image/jpeg;base64,') &&
                n.naturalWidth === 16 &&
                n.naturalHeight === 8,
            )
          )
        }, complete)) &&
        !(await retry.count()) &&
        (await box.innerText()).trim() === 'caption',
      '逐条重取原图，两张 JPEG 均可解码，保留图片说明并撤下重试入口',
    )
  }
  for (const [key, role, expected] of [
    ['answer', 'agent', 'A' + 'chunk '.repeat(10000) + 'end'],
    ['essay', 'user', 'excerpt '.repeat(7500) + 'final text'],
  ]) {
    const assistant = role === 'agent'
    const body = chat
      .locator('.message.' + role + ' ' + (assistant ? '.markdown-body p' : '.bubble'))
      .filter({ hasText: expected.slice(0, 16) })
    const section = chat.locator('.message.' + role + ' + .content-truncated')
    const more = button(section, '加载完整文本')
    const error = section.locator('.error')
    await more.scrollIntoViewIfNeeded()
    const prefix = await body.textContent()
    check(
      'FE5.segments.prefix.' + key,
      prefix &&
        expected.startsWith(prefix) &&
        prefix.length < expected.length &&
        !reads(key).length &&
        (await more.isEnabled()),
      '显示节选时没有预先读取原文',
    )
    const offsets = rust ? [0, 0] : assistant ? [0, 30000, 30000, 60000] : [0, 30000, 60000]
    for (const [i, offset] of offsets.entries()) {
      const before = await body.textContent()
      const response = page.waitForResponse((r) => r.url().startsWith(items + key + '?'))
      response.catch(() => undefined)
      await activate(more)
      const r = await response
      const value = await r.json()
      const scopedRead = valid(r, key, offset) && reads(key).length === i + 1
      if (rust || (assistant && i === 1)) {
        await error.waitFor()
        const denied = rust ? r.status() === 422 && value.code === 'NOT_IMPLEMENTED' : r.status() === 404
        check(
          rust
            ? i
              ? 'W13-035.' + key + '.blocked'
              : assistant
                ? 'W13-031.blocked'
                : 'W13-030.blocked'
            : 'W13-033.failed',
          scopedRead &&
            denied &&
            (await body.textContent()) === before &&
            (await more.isEnabled()) &&
            !!(await error.innerText()).trim() &&
            (await page.locator('.chat-header').getByText('alpha current', { exact: true }).isVisible()),
          (rust ? 'Rust H094 拒绝偏移 0 的' + (i ? '再次' : '首次') + '请求' : '助手第二段 404') +
            '，错误留在对应节选下，保留原文与所选会话，未发起自动续读',
        )
        if (!rust) {
          check(
            'W12-096.item',
            r.status() === 404 &&
              valid(r, key, 30000) &&
              !!(await error.innerText()).trim() &&
              (await body.textContent()) === before &&
              (await page.locator('.chat-header').getByText('alpha current', { exact: true }).isVisible()) &&
              !(await page.locator('.chat .history-error').count()),
            '原文单项 404 保留会话和已读取段落，未误判为历史失效',
          )
        }
        continue
      }
      const next = offset === 60000 ? null : offset + 30000
      if (next === null) await more.waitFor({ state: 'detached' })
      else await section.locator('button:enabled').waitFor()
      const ok =
        scopedRead &&
        r.ok() &&
        (await confirmed(r)) &&
        value.text === expected.slice(offset, offset + 30000) &&
        value.nextOffset === next &&
        value.totalLength === expected.length &&
        (await body.textContent()) === expected.slice(0, offset + 30000) &&
        !(await error.count()) &&
        (next !== null || !(await more.count()))
      if (assistant && i === 2) {
        check(
          'W13-035',
          ok && reads(key)[1].url() === r.url(),
          '助手第二段重试精确沿用 30000 偏移，成功核对代次后按顺序拼接并撤下错误',
        )
      }
      check(
        offset ? (assistant ? 'W13-033.' : 'W13-032.') + offset : assistant ? 'W13-031' : 'W13-030',
        ok,
        (assistant ? '助手' : '用户') +
          '正文从偏移 ' +
          offset +
          ' 读取一次，按实际页长核对正文与同设备 H070 代次，' +
          (next === null ? '末页撤下入口' : '保留下一段入口'),
      )
    }
  }
  check(
    'FE5.segments.end',
    reads('photo').length === (rust ? 0 : 2) &&
      requests.filter((r) => r.url().startsWith(items)).length === (rust ? 4 : 9),
    '仅访问原会话的图片和文字入口，无重复读取',
  )
}
await pair(() => fixture(narrow, run, permit))
