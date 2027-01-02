import assert from 'node:assert/strict'
import { api, narrow, button, pair, check } from './registry_fixture.mjs'
import { client, latest, open, cleared, peersAgree, until, stage } from './interaction_pair.mjs'

const keys = ['pointer', 'Enter', 'Space']
const action = (p, el, key) => (key === 'pointer' ? p.activate(el) : el.press(key))
const active = (el) => el.evaluate((node) => node === document.activeElement)
const main = (p) => p.dock.locator('.interaction-banner-main')
const current = (p) => p.dock.locator('.interaction-banner-copy small')
const previews = (p) => p.page.locator('.interaction-stack-preview')
const caption = (i) => 'Prompt ' + (i + 1) + ' ' + '測'.repeat(75) + '…'
const summary = (i) => (i < 2 ? caption(i) : 'Prompt ' + (i + 1) + '?')
const close = (root) => button(root, '关闭待处理交互')
const inline = (p) => p.page.locator('.reader-inline-interaction .request-card')
const header = (p) => button(p.page, '查看待处理交互')
const noWrites = (a, b) =>
  [a, b].every((p) => !p.outgoing.length && !p.writes.some((url) => url.endsWith('/responses')))
const intact = async (a, b) =>
  noWrites(a, b) && (await a.dot.count()) === 1 && (await b.dot.count()) === 1 && (await a.dock.isVisible())
const badge = (p) => p.row.locator('.quick-key')
const transcript = (p) =>
  p.page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
const entries = new Set()
async function pending(a, b, name, n) {
  await stage(name)
  const [left, right] = await Promise.all(
    [a, b].map(async (p) => {
      const view = await latest(p, (r) => !entries.has(r.key))
      assert.equal(view.epoch, p.epoch)
      const r = view.pending[0]
      assert.equal(r.questions?.length ?? 0, n)
      await p.dot.waitFor({ state: 'attached' })
      return r
    }),
  )
  assert.ok(peersAgree(left, right))
  entries.add(right.key)
  await main(a).waitFor()
  return right
}
async function retired(a, b, name) {
  await stage(name)
  await cleared(a, b)
  await inline(b).first().waitFor({ state: 'detached' })
  assert.ok(noWrites(a, b))
}
async function reopen(p, ready) {
  const n = p.details.length
  await p.activate(header(p))
  await main(p).waitFor()
  if (ready) {
    await until(() => p.details.length > n)
    await ready(p.dock)
  }
  await until(() => p.details.length > n && active(main(p)))
  return (await active(main(p))) && (await main(p).getAttribute('aria-expanded')) === 'false'
}
async function turn(p, expanded) {
  if (!expanded) return p.dock
  await p.activate(main(p))
  await p.dock.locator('.request-card').waitFor()
  return p.dock
}
async function hide(p, area, key) {
  const el = close(area)
  await el.waitFor()
  if (key === 'Escape') {
    await el.focus()
    await el.evaluate((node) => {
      window.consumedEscape = false
      node.addEventListener(
        'keydown',
        (event) => {
          window.consumedEscape = event
        },
        { once: true },
      )
    })
  }
  const old = await el.elementHandle()
  await action(p, el, key)
  await until(() => old.evaluate((node) => !node.isConnected && document.activeElement !== node))
  await old.dispose()
  if (key === 'Escape')
    assert.ok(
      await p.page.evaluate(
        () => window.consumedEscape.key === 'Escape' && window.consumedEscape.defaultPrevented,
      ),
    )
}
async function approval(a, b, ready) {
  for (const [expanded, ids] of [
    [false, [427, 428, 429]],
    [true, [444, 445, 446]],
  ]) {
    for (const [index, key] of keys.entries()) {
      await hide(b, await turn(b, expanded), key)
      await b.dock.waitFor({ state: 'detached' })
      check(
        w(ids[index]),
        (await intact(a, b)) && (await header(b).isVisible()) && (await button(a.dock, '拒绝').isEnabled()),
        (expanded ? '展开' : '紧凑') +
          ' ' +
          key +
          ' 隐藏合成审批，原控件已卸载，另一端仍可处理，同一请求保留两端提醒',
      )
      const fresh = await reopen(b, ready)
      if (!expanded && index === 0)
        check(
          'W18-565',
          fresh && (await intact(a, b)) && (await latest(b)).pending[0].key === b.first.key,
          ready
            ? '手工重开审批，先聚焦同意本次，再按 Shift+Tab 回到摘要，两个设备仍是原请求'
            : '手工打开重读原审批，展开按钮获焦，未回答',
        )
    }
  }
  const root = b.page.locator('.unified-reader')
  const full = () => root.evaluate((el) => el.classList.contains('chat-fullscreen'))
  const previous = await full()
  await b.activate(transcript(b))
  await b.dock.waitFor({ state: 'detached' })
  check(
    narrow ? 'W18-572' : 'W18-571',
    previous === (await full()) && (await intact(a, b)) && (await transcript(b).isVisible()),
    '点当前合成正文只隐藏最前审批，保留会话和全屏状态，未答复',
  )
  await retired(a, b, 'ready')
}
const w = (n) => 'W18-' + String(n).padStart(3, '0')
async function stack(a, b) {
  const r = await pending(a, b, 'stack', 4)
  const preview = previews(b)
  await current(b).waitFor()
  await preview.nth(1).waitFor()
  const titles = () => preview.locator('strong').allInnerTexts()
  const captioned = async (i) => {
    const el = preview.nth(i)
    const aria = await el.getAttribute('aria-label')
    return aria === '显示 ' + (await el.locator('strong').innerText()) + ' · alpha current · alpha'
  }
  const label = await b.dock.getAttribute('aria-label')
  check(
    'W18-546',
    (await b.dock.count()) === 1 &&
      label.includes('1/4') &&
      label.includes('alpha current · alpha') &&
      (await current(b).innerText()) === summary(0),
    '四题只渲染当前第一卡，区域标签含题序、会话及环境',
  )
  check(
    'W18-547',
    (await preview.count()) === 2 &&
      (await captioned(0)) &&
      (await captioned(1)) &&
      (await titles()).join() === [summary(1), summary(2)].join(),
    '两条后续预览顺序、可访问名称、来源会话及环境',
  )
  check(
    'W18-548',
    !(await preview.first().locator('.interaction-stack-more').count()) &&
      (await preview.last().locator('.interaction-stack-more').innerText()) === '另有 1 项',
    '仅最后预览标明其余一题',
  )
  check(
    'W18-550',
    (await titles())[0] === summary(1) && r.questions[1].question.length > 256,
    '后续文字题采用合并空白、截断至 84 字并附省略号的摘要',
  )
  let index = 0
  async function openQuestion(i, key, id) {
    const text = i === 1
    const banner = main(b)
    const related = await banner.evaluate(
      (el) =>
        document.getElementById(el.getAttribute('aria-describedby'))?.querySelector('small')?.textContent,
    )
    assert.equal(related, summary(i))
    if (key === 'pointer')
      check(
        text ? 'W18-274' : 'W18-275',
        (await banner.innerText()) === (text ? '输入' : '查看') &&
          related === summary(i) &&
          r.questions[i].question.length > 256,
        '合成长题干保留摘要关联，空白合并后截断为 84 字并附省略号，按钮区分输入与查看',
      )
    await action(b, banner, key)
    const area = b.dock.locator('.request-card')
    const field = area.locator(text ? '.question input' : '.option-list')
    await until(() => active(field))
    const enabled =
      (await field.isVisible()) && (await active(field)) && !(await area.locator('.option.chosen').count())
    check(
      w(id),
      enabled && (await intact(a, b)),
      key + ' 展开合成' + (text ? '文本题，文本框' : '固定题，选项组') + '获焦，无已选答案，无提交',
    )
    return field
  }
  async function compact() {
    await b.activate(button(b.dock, '收起交互面板'))
    await main(b).waitFor()
  }
  for (const [i, key] of keys.entries()) {
    await openQuestion(0, key, [290, 576, 577][i])
    if (i < 2) await compact()
  }
  async function swap(slot, key, id) {
    const next = (index + slot + 1) % 4
    const el = preview.nth(slot)
    const source = await el.locator('strong').innerText()
    assert.equal(source, summary(next))
    await action(b, slot && key === 'pointer' ? el.locator('.interaction-stack-more') : el, key)
    await current(b).waitFor()
    await until(() => active(b.dock))
    const selected =
      (await current(b).innerText()) === source &&
      (await b.dock.count()) === 1 &&
      (await titles()).join() === [summary((next + 1) % 4), summary((next + 2) % 4)].join()
    check(
      w(id),
      selected && (await intact(a, b)) && (await active(b.dock)) && (await main(b).isVisible()),
      key + ' 激活第 ' + (slot + 1) + ' 条预览，切至目标题，焦点给紧凑卡容器，后续两条循环排列，无答复',
    )
    index = next
  }
  await swap(0, 'pointer', 555)
  check(
    'W18-549',
    !(await b.dock.locator('.request-card').count()) &&
      (await main(b).getAttribute('aria-expanded')) === 'false',
    '展开的固定题经预览切换至文字题，恢复紧凑态',
  )
  for (const [i, key] of keys.entries()) {
    const field = await openQuestion(1, key, [288, 574, 575][i])
    if (i === 2) await field.fill('private synthetic draft')
    await compact()
  }
  await swap(0, 'Enter', 556)
  await swap(0, 'Space', 557)
  await swap(1, 'pointer', 558)
  await swap(1, 'Enter', 559)
  await swap(1, 'Space', 560)
  assert.equal(index, 1)
  await b.activate(main(b))
  check(
    'FE7-stack-draft',
    (await b.dock.locator('.question input').inputValue()) === 'private synthetic draft' &&
      (await intact(a, b)),
    '多次预览切换后文字题保留同版本的本地输入，未提交',
  )
  await retired(a, b, 'cancel')
}

async function split(a, b) {
  const r = await pending(a, b, 'batch', 2)
  const restored = async () => {
    await current(b).waitFor()
    await previews(b).first().waitFor()
    return (
      (await current(b).innerText()) === r.questions[0].question &&
      (await previews(b).locator('strong').innerText()) === r.questions[1].question &&
      (await intact(a, b))
    )
  }
  assert.ok(await restored())
  const origin = await header(b).elementHandle()
  for (const [expanded, ids] of [
    [false, [430, 431, 432, 443]],
    [true, [447, 448, 449, 460]],
  ]) {
    for (const [index, key] of [...keys, 'Escape'].entries()) {
      await hide(b, await turn(b, expanded), key)
      await current(b).waitFor()
      assert.ok(
        (await current(b).innerText()) === r.questions[1].question && (await previews(b).count()) === 0,
      )
      if (!expanded && key === 'Enter')
        check(
          'W18-563',
          (await active(b.dock)) && (await intact(a, b)),
          '键盘隐藏首题后，焦点到下一张仍可见的紧凑卡',
        )
      await hide(b, await turn(b, expanded), key)
      await b.dock.waitFor({ state: 'detached' })
      if (!expanded && key === 'Enter') {
        await b.page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
        const same = await origin.evaluate(
          (el) =>
            el === document.activeElement &&
            el.isConnected &&
            el.getClientRects().length > 0 &&
            !el.closest('[inert]') &&
            getComputedStyle(el).visibility === 'visible',
        )
        check(
          'W18-561',
          same && (await intact(a, b)),
          '原打开按钮仍连接、可见且不在 inert 区域，两题先后关闭后可恢复到原节点',
        )
        check(
          'W18-562',
          (await active(header(b))) && (await intact(a, b)),
          '最后一题关闭后回到前次手工打开的同一入口，下一卡承接来源',
        )
      }
      assert.ok((await intact(a, b)) && (await reopen(b)))
      check(
        w(ids[index]),
        (await restored()) && (await latest(b)).pending[0].key === r.key,
        (expanded ? '展开' : '紧凑') +
          ' ' +
          key +
          ' 逐题隐藏，末题隐藏全组，手工打开恢复两道未确认题。未向另一设备或服务端作答',
      )
    }
  }
  await origin.dispose()
  await retired(a, b, 'retire')
}

async function switchInline(p) {
  const ok = await p.page.evaluate(() => {
    const keys = Object.keys(localStorage).filter((key) =>
      key.startsWith('codex-rc.workspace.appearance.v1:'),
    )
    if (keys.length !== 1) return false
    const [key] = keys
    localStorage.setItem(
      key,
      JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), autoInteractionPopup: false }),
    )
    return true
  })
  assert.ok(ok)
  const last = p.streams.at(-1)
  const session = p.page.waitForResponse(api + 'auth/session')
  await p.page.reload()
  assert.equal((await (await session).json()).deviceId, p.device)
  await transcript(p).waitFor()
  await until(
    () =>
      p.streams.at(-1) !== last &&
      p.streams.at(-1)?.versions?.[p.target]?.epoch === p.epoch &&
      p.streams.at(-1).selected?.threadId === p.thread,
  )
}
async function reopenInline(p) {
  const before = p.details.length
  if (narrow) await p.activate(button(p.page, '返回会话列表'))
  await p.activate(badge(p))
  await inline(p).first().waitFor()
  await until(() => p.details.length > before)
  assert.equal(await p.dock.count(), 0)
}
async function local(a, b) {
  await switchInline(b)
  const approval = await pending(a, b, 'inline', 0)
  for (const [i, key] of keys.entries()) {
    await hide(b, inline(b), key)
    await inline(b).waitFor({ state: 'detached' })
    assert.ok(await intact(a, b))
    await reopenInline(b)
    check(
      w(461 + i),
      (await inline(b).count()) === 1 &&
        (await intact(a, b)) &&
        (await latest(b)).pending[0].key === approval.key,
      '内嵌 ' + key + ' 只在本页关闭合成审批，原控件已卸载，列表快捷入口重新打开原审批，无决定',
    )
  }
  await retired(a, b, 'done')
  const request = await pending(a, b, 'cards', 2)
  const front = inline(b).filter({ hasText: request.questions[0].question })
  const back = inline(b).filter({ hasText: request.questions[1].question })
  for (const [i, key] of keys.entries()) {
    await hide(b, front, key)
    assert.ok((await back.isVisible()) && !(await front.count()) && (await intact(a, b)))
    await hide(b, back, key)
    await inline(b).first().waitFor({ state: 'detached' })
    await reopenInline(b)
    check(
      w(464 + i),
      (await front.isVisible()) &&
        (await back.isVisible()) &&
        (await intact(a, b)) &&
        (await latest(b)).pending[0].key === request.key,
      '内嵌 ' + key + ' 暂时隐藏一道题，另题保留。隐藏末题并从列表重新打开后，两题均恢复',
    )
  }
  const count = b.indices.length
  await hide(b, back, 'Escape')
  await inline(b).first().waitFor({ state: 'detached' })
  await until(() => b.indices.length > count)
  check(
    'W18-477',
    (await intact(a, b)) &&
      !(await front.count()) &&
      !(await back.count()) &&
      (await transcript(b).isVisible()),
    '内嵌末题控件消耗 Escape，整组隐藏，随后收到新待办索引，未触发中断',
  )
  await retired(a, b, 'final')
}

async function verify(a, b, ready) {
  check(
    'FE7-stack-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '两台设备同一合成审批、目标、代次及会话。全程禁止交互写入',
  )
  entries.add(a.first.key)
  await Promise.all([open(a), open(b)])
  await approval(a, b, ready)
  await stack(a, b)
  await split(a, b)
  await local(a, b)
  check(
    'FE7-stack-final',
    entries.size === 5 && noWrites(a, b),
    '五个合成请求全部由隔离目标撤下，双端未提交任何响应',
  )
}
export { switchInline, verify }
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
