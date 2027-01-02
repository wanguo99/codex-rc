import assert from 'node:assert/strict'
import { button, check, narrow, pair } from './registry_fixture.mjs'
import { client, open, latest, until, cleared, peersAgree, stage } from './interaction_pair.mjs'
import { inline, noExtra, observe } from './interaction_approvals_pair.mjs'
import { switchInline } from './interaction_stack_pair.mjs'

const main = (peer) => peer.dock.locator('.interaction-banner-main')
const answer = (peer) => peer.page.getByPlaceholder('输入其他操作或答案')
const hidden = (peer) => button(peer.page, '关闭待处理交互')
const title = (peer) => button(peer.page, '查看待处理交互')
const row = (peer) => peer.row.locator('.quick-key')
const side = (peer) => peer.page.locator('.reader-pending').filter({ hasText: 'alpha current' })
const keys = narrow ? ['tap'] : ['click', 'Enter', 'Space']
const read = (p) => latest(p, (r) => r.questions?.[0]?.question === 'Which value?')
const w = (n) => 'W18-' + n

async function hide(p, area = p.dock) {
  await p.activate(hidden(p))
  await area.waitFor({ state: 'detached' })
}

async function filter(p, query) {
  const input = p.page.getByRole('textbox', { name: '搜索会话', exact: true })
  if (!(await input.isVisible())) await p.activate(button(p.page, '搜索会话'))
  // Wait through the catalogue change, including the unfiltered second read.
  // The initial filtered row can be replaced while the target is preparing.
  const pages = (query ? [query.split(' ')[0], ''] : ['']).map((term) =>
    p.page.waitForResponse((response) => {
      const url = new URL(response.url())
      return (
        response.ok() &&
        url.origin + url.pathname === p.base + '/threads' &&
        url.searchParams.get('search') === term
      )
    }),
  )
  await input.fill(query)
  await input.press('Enter')
  await Promise.all(pages)
  if (query) {
    await side(p).waitFor()
    assert.equal(await p.row.count(), 0)
  } else await row(p).waitFor()
}

async function verify(a, b) {
  check(
    'FE7-entry-devices',
    a.device !== b.device &&
      peersAgree(a.first, b.first) &&
      a.target === b.target &&
      a.epoch === b.epoch &&
      a.thread === b.thread,
    '两台设备连接同一临时会话',
  )
  await open(a)
  await stage('ready')
  await cleared(a, b)
  await stage('question')
  const [left, right] = await Promise.all([read(a), read(b)])
  assert.ok(peersAgree(left.pending[0], right.pending[0]))
  const retained = async () =>
    noExtra(a, b, 0) &&
    (await main(a).isVisible()) &&
    (await read(b)).pending[0].key === right.pending[0].key &&
    (await read(a)).pending[0].key === left.pending[0].key
  await main(b).waitFor()
  await b.activate(main(b))
  const draft = '本题草稿'
  await answer(b).fill(draft)
  await hide(b)
  let first = true
  for (const [base, trigger, label] of [
    [668, row, '会话行'],
    [672, side, '列表外待办'],
    [676, title, '会话标题'],
  ]) {
    if (base === 672) await filter(b, 'unmatched entry view')
    if (base === 676) {
      await filter(b, '')
      await open(b)
    }
    for (const [index, key] of keys.entries()) {
      const link = trigger(b)
      await link.waitFor()
      if (base === 672) assert.equal(await b.row.count(), 0)
      const n = b.details.length
      const complete = observe(b, right.pending[0], 0)
      const control = b.page.waitForResponse(b.path + '/control')
      if (key === 'tap' || key === 'click') await b.activate(link)
      else await link.press(key)
      await main(b).waitFor()
      await until(() => b.details.length > n)
      assert.ok((await control).ok())
      await b.dock.getByText('Which value?', { exact: true }).waitFor()
      assert.ok(await retained())
      assert.ok(await link.isVisible())
      check(
        w(base + (narrow ? 3 : index)),
        (await complete()) && !(await inline(b).count()) && (base !== 672 || !(await b.row.count())),
        label + ' ' + key + ' 重读 H091、H086、H067、H045，原题在浮窗可见，入口仍在原处，未答复',
      )
      await b.activate(main(b))
      await answer(b).waitFor()
      assert.equal(await answer(b).inputValue(), draft)
      if (first) {
        check(
          'W18-680',
          (await row(b).isVisible()) &&
            (await retained()) &&
            !(await b.page.locator('.chat .transcript').count()),
          '会话行直接重开浮窗并恢复同版本输入，未进入聊天或提交',
        )
        first = false
      }
      await hide(b)
    }
  }
  await switchInline(b)
  await inline(b).waitFor()
  await answer(b).fill(draft)
  await hide(b, inline(b))
  if (narrow) await b.activate(button(b.page, '返回会话列表'))
  const n = b.details.length
  const complete = observe(b, right.pending[0], 0)
  await b.activate(row(b))
  await inline(b).waitFor()
  await until(() => b.details.length > n)
  check(
    'W18-681',
    (await complete()) &&
      (await answer(b).inputValue()) === draft &&
      (await retained()) &&
      !(await title(b).count()) &&
      !(await b.dock.count()),
    '切到内嵌模式，隐藏后经会话行重开，原输入保留，无浮窗或答复',
  )
  await stage('cancel')
  await cleared(a, b)
  await inline(b).waitFor({ state: 'detached' })
  await stage('final')
  check('FE7-entry-final', noExtra(a, b, 0), '合成端取消后双方移除原待办，整轮无回答')
}
await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
