// Always run through the isolated Python parent. The shared request guard accepts
// only the armed response for the displayed request and its matching version.
import assert from 'node:assert/strict'
import { isDeepStrictEqual } from 'node:util'
import { button, check, mode, narrow, pair } from './registry_fixture.mjs'
import {
  client,
  ids,
  one,
  latest,
  open,
  completeIndex,
  cleared,
  submit,
  peersAgree,
  until,
  stage,
} from './interaction_pair.mjs'

const focused = (el) => el.evaluate((element) => document.activeElement === element)
const active = async (el) =>
  (await el.getAttribute('aria-pressed')) === 'true' && (await focused(el)) && (await el.isVisible())
const mark = (el) => el.locator('.option-indicator').innerText()
const answerCount = (peer) => peer.writes.filter((url) => url.endsWith('/responses')).length
const unique = (a, b, n) =>
  ids.size === n && a.outgoing.length + b.outgoing.length === n && answerCount(a) + answerCount(b) === n
const seen = new Set()
async function current(a, b, match) {
  const [left, right] = await Promise.all(
    [a, b].map(async (peer) => {
      const view = await latest(peer, (entry) => match(entry) && !seen.has(entry.key))
      assert.equal(view.epoch, peer.epoch)
      await peer.dot.waitFor({ state: 'attached' })
      await peer.dock.waitFor()
      return one(view.pending)
    }),
  )
  assert.ok(peersAgree(left, right))
  seen.add(left.key)
  return [left, right]
}
const approval = (request) => request.method === 'item/commandExecution/requestApproval'
const batch = (request) => request.method === 'item/tool/requestUserInput' && request.questions?.length === 2

async function decisions(a, b) {
  async function decline(id, expanded, key) {
    const [request] = await current(b, a, approval)
    const negative = button(b.dock, '拒绝')
    await negative.waitFor()
    if (id === 42)
      check(
        'W18-280',
        request.options.includes('decline') &&
          request.options.includes('cancel') &&
          (await negative.isEnabled()) &&
          !(await button(b.dock, '拒绝并中断').count()) &&
          unique(a, b, 0),
        '合成命令既允许拒绝也允许中断时，紧凑栏只显示普通拒绝，未发送任何决定',
      )
    if (expanded) {
      const banner = b.dock.locator('.interaction-banner-main')
      if (key === 'Enter') await banner.press('Enter')
      else await b.activate(banner)
      await b.dock.locator('.request-card').waitFor()
      const initial = b.dock.locator('.option.chosen')
      if (key !== 'Space') {
        await until(() => focused(initial))
        const ready = (await active(initial)) && (await initial.isEnabled()) && unique(a, b, id - 42)
        if (key === 'Enter') check('W18-287', ready, '第二端回车展开合成审批，已选可用项获焦，等待明确操作')
        else check('W18-286', ready, '第二端指针展开合成审批，已选可用项获焦，等待明确操作')
      }
      await negative.focus()
      assert.ok(await active(negative))
      if (!key)
        check(
          'W18-328',
          (await mark(negative)) === '›' &&
            (await negative.locator('.keycap').innerText()) === '↵' &&
            (await b.dock.locator('.option.chosen').count()) === 1 &&
            unique(a, b, 0),
          '聚焦明确拒绝时唯一候选、箭头和回车键帽同步，不自动响应',
        )
    }
    const sent = await submit(b, request, { choice: 'decline' }, () =>
      key ? negative.press(key) : b.activate(negative),
    )
    await cleared(a, b)
    await stage('declined-' + id)
    return sent && b.outgoing.at(-1).data.choice === 'decline' && !a.outgoing.length && unique(a, b, id - 41)
  }
  check('W18-077', await decline(42, true, null), '第二端点击浮窗详情拒绝，合成目标仅收到第 42 号的 decline')
  check(
    'W18-078',
    await decline(43, true, 'Enter'),
    '第二端在已选拒绝上回车，合成目标仅新增第 43 号的 decline',
  )
  check(
    'W18-079',
    await decline(44, true, 'Space'),
    '第二端在已选拒绝上按空格，合成目标仅新增第 44 号的 decline',
  )
  check(
    'W18-219',
    await decline(45, false, 'Enter'),
    '第二端在紧凑拒绝上回车，合成目标仅新增第 45 号的 decline',
  )
  check(
    'W18-220',
    await decline(46, false, 'Space'),
    '第二端在紧凑拒绝上按空格，合成目标仅新增第 46 号的 decline',
  )
}

const choice = 'Which value?'
const note = 'Add a note?'
const cardOf = (peer, title) => peer.dock.locator('.request-card').filter({ hasText: title })
const preview = (peer, title) => peer.page.locator('.interaction-stack-preview').filter({ hasText: title })
const progress = async (card, n, total = 2) =>
  (await card.locator('.question-progress span').innerText()) ===
  '已确认 ' + n + '/' + total + ' · 答完一起提交'
async function show(peer, title) {
  const card = cardOf(peer, title)
  if (!(await card.isVisible())) {
    const primary = peer.dock.locator('.interaction-banner-copy').filter({ hasText: title })
    await primary.or(preview(peer, title)).first().waitFor()
    if (await preview(peer, title).isVisible()) await peer.activate(preview(peer, title))
    await primary.waitFor()
    await peer.activate(peer.dock.locator('.interaction-banner-main'))
  }
  await card.waitFor()
  return card
}
const confirm = (card) => button(card, '确认本题')
const amend = (card) => button(card, '修改已确认答案')
const finish = (card) => button(card, '提交全部答案')
const field = (card) => card.locator('.question input')
const item = (card, n) => card.locator('.question button.option').nth(n)
const heading = async (card, n, total = 2) =>
  (await card.locator('.request-heading strong').innerText()).endsWith(' · ' + n + '/' + total)
const local = async (a, b, card) => unique(a, b, 5) && (await card.isVisible()) && (await progress(card, 0))

// A DOM dispatch represents a specific editor/IME condition, not a physical input device.
function guarded(el, options) {
  return el.evaluate((target, options) => {
    const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Enter', ...options })
    if (!Object.keys(options).every((key) => event[key] === options[key]))
      throw Error('missing keyboard condition')
    return !target.dispatchEvent(event)
  }, options)
}
async function keyboard(a, b, card) {
  const group = card.getByRole('group', { name: choice, exact: true })
  const first = item(card, 0),
    second = item(card, 1)
  check(
    'W18-342',
    (await card.locator('.question .option').count()) === 2 &&
      (await first.innerText()).includes('First') &&
      (await first.locator('small').innerText()) === 'Option 1' &&
      (await second.innerText()).includes('Second') &&
      (await second.locator('small').innerText()) === 'Option 2' &&
      !(await field(card).count()) &&
      (await card.getByText('此问题仅支持所列选项。').isVisible()),
    '固定选项按原顺序带说明展示，只有两个选项，没有输入框',
  )
  await group.press('Enter')
  check(
    'W18-332',
    !(await group.locator('.chosen').count()) &&
      (await confirm(card).isDisabled()) &&
      (await local(a, b, card)),
    '未选候选时组回车保持空题，确认按钮仍禁用',
  )
  await group.press('ArrowDown')
  check(
    'W18-324',
    (await active(first)) && (await confirm(card).isDisabled()) && (await local(a, b, card)),
    '首次向下选中并聚焦第一项，没有填写答案',
  )
  check(
    'W18-329',
    (await mark(first)) === '›' &&
      (await first.locator('.keycap').innerText()) === '↵' &&
      (await group.getByText('↑ ↓ 选择 · Enter 确认').isVisible()) &&
      (await local(a, b, card)),
    '问题候选以箭头和键帽显示，保留方向键与回车提示',
  )
  await first.press('ArrowUp')
  check(
    'W18-327',
    (await active(second)) && (await confirm(card).isDisabled()) && (await local(a, b, card)),
    '从第一项向上回绕末项，移动焦点未确认',
  )
  await second.press('ArrowDown')
  check(
    'W18-326',
    (await active(first)) && (await confirm(card).isDisabled()) && (await local(a, b, card)),
    '从末项向下回绕首项，移动焦点未确认',
  )
  await first.press('Tab')
  check(
    'W18-321',
    (await active(second)) && (await mark(first)) === '' && (await local(a, b, card)),
    'Tab 前进到下一项并高亮，前一项撤下箭头',
  )
  await second.press('Shift+Tab')
  check(
    'W18-322',
    (await active(first)) && (await mark(second)) === '' && (await local(a, b, card)),
    'Shift+Tab 退回第一项并高亮，下一项撤下箭头',
  )
  await group.press('Space')
  check(
    'W18-333',
    (await focused(group)) &&
      (await confirm(card).isDisabled()) &&
      (await mark(first)) === '›' &&
      (await local(a, b, card)),
    '组容器空格未确认当前候选',
  )
  await second.focus()
  check(
    'W18-323',
    (await active(second)) &&
      (await mark(second)) === '›' &&
      (await confirm(card).isDisabled()) &&
      (await local(a, b, card)),
    '单独聚焦第二项后高亮同步，没有代填',
  )
  const blocked = async (options) =>
    (await guarded(second, options)) &&
    (await active(second)) &&
    (await confirm(card).isDisabled()) &&
    (await local(a, b, card))
  check('W18-334', await blocked({ repeat: true }), '重复 Enter 键事件被消费，未确认候选')
  check('W18-335', await blocked({ key: ' ', repeat: true }), '重复空格键事件被消费，未确认候选')
  check('W18-336', await blocked({ isComposing: true }), '组字中 Enter 键事件被消费，未确认候选')
  check('W18-337', await blocked({ keyCode: 229 }), '键码 229 的 Enter 被消费，未确认候选')
  await second.press('Enter')
  check(
    'W18-394',
    (await mark(second)) === '✓' && (await confirm(card).isEnabled()) && (await local(a, b, card)),
    '回车只在第二项标勾，未推进题号或派发',
  )
  await first.focus()
  check(
    'W18-330',
    (await active(first)) &&
      (await mark(first)) === '›' &&
      (await mark(second)) === '✓' &&
      (await local(a, b, card)),
    '第一项焦点与第二项已填答案同时可辨',
  )
  await first.press('Space')
  check(
    'W18-395',
    (await mark(first)) === '✓' && (await mark(second)) === '' && (await local(a, b, card)),
    '空格只改选第一项，未推进题号或派发',
  )
  await b.activate(second)
  check(
    'W18-393',
    (await mark(second)) === '✓' && (await mark(first)) === '' && (await local(a, b, card)),
    '点击只改选第二项，未推进题号或派发',
  )
}

async function partial(a, b) {
  const first = await show(a, choice)
  const group = first.getByRole('group', { name: choice, exact: true })
  await group.press('ArrowUp')
  check(
    'W18-325',
    (await active(item(first, 1))) && (await confirm(first).isDisabled()) && (await local(a, b, first)),
    '首端独立空题首次向上，从未选中移到末项，无回答',
  )
  await group.press('Enter')
  check(
    'W18-331',
    (await focused(group)) && (await mark(item(first, 1))) === '✓' && (await local(a, b, first)),
    '首端选项组回车确认可见的当前候选，批量回答仍在本页',
  )
  await a.activate(item(first, 0))
  await a.activate(button(a.dock, '关闭待处理交互'))
  const second = await show(a, note)
  check(
    'W18-387',
    !(await preview(a, choice).count()) && (await a.dot.isVisible()) && (await local(a, b, second)),
    '首端暂时关闭已填的第一题，只剩第二题，红点仍在且没有写入',
  )
  await field(second).fill('peer draft')
  await field(second).press('Enter')
  const back = await show(a, choice)
  check(
    'W18-388',
    (await progress(back, 1)) &&
      (await mark(item(back, 0))) === '✓' &&
      (await finish(back).isEnabled()) &&
      unique(a, b, 5),
    '首端确认第二题后只余曾隐藏的第一题，自动恢复且仍保留原选项',
  )
  await a.activate(button(a.dock, '关闭待处理交互'))
  await a.dock.waitFor({ state: 'detached' })
  const restore = button(a.page, '快捷处理 alpha current')
  const hidden = (await restore.isVisible()) && (await a.dot.isVisible()) && (await b.dock.isVisible())
  await a.activate(restore)
  const pending = await show(a, choice)
  check(
    'W18-389',
    hidden &&
      (await progress(pending, 1)) &&
      (await mark(item(pending, 0))) === '✓' &&
      (await finish(pending).isEnabled()) &&
      unique(a, b, 5),
    '首端本地关闭最后可见题，仍能通过会话快捷处理恢复已选值及进度，第二端面板未关闭',
  )
  return pending
}

async function textInput(a, b, card) {
  const input = field(card)
  const current = async () => (await card.isVisible()) && (await progress(card, 1)) && unique(a, b, 5)
  check(
    'W18-344',
    (await card.locator('.option').count()) === 2 &&
      (await input.getAttribute('aria-label')) === 'Note：其他操作或答案' &&
      (await input.getAttribute('autocomplete')) === 'off' &&
      (await input.getAttribute('type')) === 'text' &&
      (await input.inputValue()) === '' &&
      (await current()),
    '同题两个预设和自填文本共存，题头标识输入框且关闭自动填充，未带入首端草稿',
  )
  await input.fill('Second')
  check(
    'W18-346',
    (await item(card, 1).getAttribute('aria-pressed')) === 'true' &&
      (await mark(item(card, 1))) === '✓' &&
      (await current()),
    '输入完整标签后只高亮匹配项，没有提交',
  )
  await input.fill('Second ')
  check(
    'W18-347',
    !(await card.locator('.option.chosen').count()) &&
      (await mark(item(card, 1))) === '' &&
      (await current()),
    '标签后多一个空格即取消旧候选高亮，不把自填文本当作原选项',
  )
  await input.fill('   ')
  check(
    'W18-348',
    (await guarded(input, {})) && (await finish(card).isDisabled()) && (await current()),
    '纯空白末题回车被消费，禁用整批提交且没有 HTTP 写入',
  )
  await input.fill('x'.repeat(7998) + '🟣y')
  check(
    'W18-349',
    (await input.getAttribute('maxlength')) === '8000' &&
      (await input.inputValue()) === 'x'.repeat(7998) + '🟣' &&
      (await current()),
    '浏览器填入超过 8000 个 UTF-16 单元时保留完整末尾双单元字符，超出部分被截断。未绕过控件上限',
  )
  await input.fill('  editor reply  ')
  await input.dispatchEvent('compositionstart')
  check(
    'W18-351',
    !(await guarded(input, {})) && (await finish(card).isEnabled()) && (await current()),
    '触发本题 compositionstart 后，普通 Enter 事件仍不执行确认',
  )
  await input.dispatchEvent('compositionend')
  check(
    'W18-353',
    !(await guarded(input, { isComposing: true })) && (await current()),
    '即使分题组字已结束，带 isComposing 的 Enter 仍被忽略',
  )
  check(
    'W18-354',
    !(await guarded(input, { keyCode: 229 })) && (await current()),
    '末题有效时，键码 229 仍不触发发送',
  )
  check(
    'W18-355',
    !(await guarded(input, { repeat: true })) && (await current()),
    '末题有效时，重复 Enter 仍不触发发送',
  )
}
async function deliver(a, b, request, name, action) {
  const count = ids.size
  const body = { answers: { value: ['Second'], note: ['  ' + name + ' reply  '] } }
  const sent = await submit(b, request, body, action)
  await cleared(a, b)
  await stage('answered-' + name)
  return (
    sent &&
    unique(a, b, count + 1) &&
    !a.outgoing.length &&
    JSON.stringify(b.outgoing.at(-1).data) === JSON.stringify(body)
  )
}
async function gestures(a, b) {
  const reply = b.page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
  const front = (title) => b.dock.locator('.interaction-banner-copy').filter({ hasText: title })
  const plain = async () =>
    !(await b.page.locator('.workspace.chat-fullscreen').count()) &&
    (await reply.isVisible()) &&
    unique(a, b, 5)
  await front(choice).waitFor()
  await preview(b, note).waitFor()
  await b.activate(reply)
  await front(note).waitFor()
  const next = !(await preview(b, choice).count()) && (await preview(a, note).isVisible()) && (await plain())
  if (narrow) check('W18-948', next, '手机轻点正文只收起第一题，第二题置前，首端仍显示两题，未切换全屏')
  else check('W18-946', next, '桌面点击正文只收起第一题，第二题置前，首端仍显示两题，未切换全屏')
  await b.activate(reply)
  await b.dock.waitFor({ state: 'detached' })
  const pending = button(b.page, '查看待处理交互')
  const folded = (await pending.isVisible()) && (await plain())
  await b.activate(pending)
  await preview(b, note).or(preview(b, choice)).first().waitFor()
  const restored =
    folded &&
    (await b.dock.isVisible()) &&
    (await b.page.locator('.interaction-stack-preview').count()) === 1 &&
    (await front(choice).or(preview(b, choice)).isVisible()) &&
    (await front(note).or(preview(b, note)).isVisible()) &&
    (await plain())
  if (narrow) check('W18-949', restored, '手机轻点正文收起最后一题，从标题待办恢复两题，未切换全屏')
  else check('W18-947', restored, '桌面点击正文收起最后一题，从标题待办恢复两题，未切换全屏')
}

async function editor(a, b) {
  await stage('editor')
  const [l, r] = await current(a, b, batch)
  const before = await completeIndex(a, (index) => one(index.items)?.pendingKeys?.[0] === l.key)
  await gestures(a, b)
  const first = await show(b, choice)
  check(
    'W18-384',
    (await heading(first, 1)) &&
      (await preview(b, note).isVisible()) &&
      (await progress(first, 0)) &&
      r.questions.map((q) => q.id).join() === 'value,note' &&
      one(before.items).pendingCount === 1 &&
      one(one(before.items).pendingKeys) === r.key,
    '两题仅对应一个原始请求键，首题序号和下一题预览按原序展示，总进度以两题计算',
  )
  const named = await first.locator('.question').getByText('Example', { exact: true }).isVisible()
  await keyboard(a, b, first)
  const peer = await partial(a, b)
  await b.activate(confirm(first))
  const last = await show(b, note)
  check(
    'W18-386',
    !(await first.count()) &&
      !(await preview(b, choice).count()) &&
      (await progress(last, 1)) &&
      (await b.dot.count()) === 1 &&
      unique(a, b, 5),
    '确认第一题后撤下其主卡和预览，第二题可见，服务端待办标志保留',
  )
  check(
    'W18-390',
    (await heading(last, 2)) &&
      (await field(last).inputValue()) === '' &&
      (await finish(last).isDisabled()) &&
      unique(a, b, 5),
    '末题仍为空时不能发送已确认的部分答案。只验证可见控件和零写入',
  )
  const noteHeader = await last.locator('.question').getByText('Note', { exact: true }).isVisible()
  await textInput(a, b, last)
  const other =
    (await peer.isVisible()) &&
    (await progress(peer, 1)) &&
    (await mark(item(peer, 0))) === '✓' &&
    (await finish(peer).isEnabled())
  const sent = await deliver(a, b, r, 'editor', () => field(last).press('Enter'))
  check('W18-403', sent, '末题文本回车只发一份原始请求，按题号交付 Second 和含首尾空格的自填原文')
  check('W18-352', sent && (await last.count()) === 0, '本题组字结束后首次非合成单次回车成功提交整组并退场')
  check(
    'W18-340',
    sent &&
      named &&
      noteHeader &&
      r.questions[0].header === 'Example' &&
      r.questions[0].question === choice &&
      r.questions[1].header === 'Note' &&
      r.questions[1].question === note &&
      one(before.items).pendingCount === 1,
    '一次阻塞提问保留完整两题题头和题干，原生端只收到合并后的两份分题值',
  )
  const after = await completeIndex(a, (index) => index.items.length === 0)
  check(
    'FE7-peer-partial',
    other &&
      after.revision > before.revision &&
      !a.outgoing.length &&
      !(await peer.count()) &&
      !(await a.dot.count()),
    '首端仍有不同的预选和已确认答案，第二端提交后首端完整索引清空，移走自己的草稿卡片且零应答',
  )
}

async function edit(a, b, name, key, count) {
  const act = (el) => (key ? el.press(key) : b.activate(el))
  await stage(name)
  const [, request] = await current(a, b, batch)
  const first = await show(b, choice)
  await b.activate(item(first, 0))
  await act(confirm(first))
  const last = await show(b, note)
  const confirmed =
    (await progress(last, 1)) && (await heading(last, 2)) && !(await first.count()) && unique(a, b, count)
  if (!key) check('W18-397', confirmed, '点击确认本题，进度变为 1/2，剩余末题，无派发')
  if (key === 'Enter') check('W18-398', confirmed, '在确认本题按钮上回车，进度变为 1/2，剩余末题，无派发')
  if (key === 'Space') check('W18-399', confirmed, '在确认本题按钮上按空格，进度变为 1/2，剩余末题，无派发')
  const value = '  ' + name + ' reply  '
  await field(last).fill(value)
  await act(amend(last))
  const draft =
    (await progress(last, 0)) && (await field(last).inputValue()) === value && !(await amend(last).count())
  await show(b, choice)
  const retained =
    draft && (await progress(first, 0)) && (await mark(item(first, 0))) === '✓' && unique(a, b, count)
  if (!key) check('W18-400', retained, '点击修改撤回确认，首题预选和末题原文仍在')
  if (key === 'Enter') check('W18-401', retained, '回车修改撤回确认，首题预选和末题原文仍在')
  if (key === 'Space') check('W18-402', retained, '空格修改撤回确认，首题预选和末题原文仍在')
  await b.activate(item(first, 1))
  await act(confirm(first))
  await show(b, note)
  assert.ok((await progress(last, 1)) && (await field(last).inputValue()) === value && unique(a, b, count))
  return deliver(a, b, request, name, () => act(finish(last)))
}
const prior = (r) => r.questions?.length === 3 && r.questions[1].question === 'Original?'
const changed = (r) => r.questions?.length === 3 && r.questions[1].question === 'Updated?'
const recover = (card) => button(card, '找回之前的答案')
async function prepareRevision(a, b) {
  await stage('original')
  const original = await current(a, b, prior)
  const peer = await show(a, note)
  await a.activate(item(peer, 0))
  const first = await show(b, note)
  await field(first).fill('retained reply')
  await field(first).press('Enter')
  const second = await show(b, 'Original?')
  check(
    'W18-396',
    (await progress(second, 1, 3)) &&
      !(await first.count()) &&
      !(await preview(b, note).count()) &&
      (await heading(second, 2, 3)) &&
      unique(a, b, 9),
    '自填第一题按回车只在第二端推进到 1/3，剩余第二、三题，未拆单发送',
  )
  const input = field(second)
  check(
    'W18-343',
    !(await second.locator('.option').count()) &&
      (await input.getAttribute('type')) === 'text' &&
      (await input.getAttribute('autocomplete')) === 'off' &&
      (await input.getAttribute('aria-label')) === 'Extra：其他操作或答案',
    '无候选题只显示普通文本输入框，保留题头并禁用自动填充',
  )
  await input.fill('old reply')
  await b.activate(confirm(second))
  const last = await show(b, 'Last?')
  await b.activate(item(last, 1))
  assert.ok(await finish(last).isEnabled())
  return { last, original }
}

// The two additional GETs are test-only inspection of the same authenticated
// device. The interaction details below come from the application's own reads.
async function scopeEvidence(peer, request) {
  const [index, control] = await peer.page.evaluate(
    async ({ urls, device }) =>
      Promise.all(
        urls.map(async (url) => {
          if (new URL(url).origin !== location.origin) throw Error('unexpected scope')
          const result = await fetch(url, {
            credentials: 'same-origin',
            headers: { 'X-RC-Device': device },
            redirect: 'error',
            cache: 'no-store',
          })
          if (!result.ok) throw Error('scope inspection unavailable')
          return result.json()
        }),
      ),
    { urls: [peer.base + '/pending', peer.path + '/control'], device: peer.device },
  )
  assert.ok(
    index.targetId === peer.target &&
      index.epoch === peer.epoch &&
      index.complete &&
      one(index.items)?.threadId === peer.thread &&
      one(one(index.items).pendingKeys) === request.key,
  )
  assert.ok(
    control.targetId === peer.target &&
      control.epoch === peer.epoch &&
      control.inputVersion &&
      one(control.thread?.pendingKeys) === request.key,
  )
  const ws = peer.streams.at(-1)
  await until(() => ws.versions?.[peer.target]?.revision >= index.revision)
  assert.ok(
    !ws.closed &&
      ws.versions[peer.target].epoch === peer.epoch &&
      ws.versions[peer.target].revision === index.revision,
  )
  return { ws, index, control, version: ws.versions[peer.target] }
}
async function unchangedRust(a, b, original) {
  // The tested backend ignores a new request carrying an existing native ID.
  // Never try the old submit button. Each read must follow the preceding one.
  const clients = [a, b]
  const before = await Promise.all(clients.map((peer, i) => scopeEvidence(peer, original[i])))
  await stage('revision')
  const observe = async (peer, i) => {
    const previous = peer.details.length
    await until(() => peer.details.length > previous)
    const view = await latest(peer)
    assert.equal(view.epoch, peer.epoch)
    const request = one(view.pending)
    const after = await scopeEvidence(peer, request)
    const base = before[i]
    return {
      sameRequest: prior(request) && isDeepStrictEqual(request, original[i]),
      sameIndex: isDeepStrictEqual(after.index, base.index),
      sameControl: isDeepStrictEqual(after.control, base.control),
      sameVersion: after.ws === base.ws && !base.ws.closed && isDeepStrictEqual(after.version, base.version),
    }
  }
  const reads = [...(await Promise.all(clients.map(observe))), ...(await Promise.all(clients.map(observe)))]
  check(
    'FE7-forms-RUST-BLOCKED-same-id',
    reads.every((r) => r.sameRequest) &&
      (await preview(a, 'Original?').isVisible()) &&
      (await progress(cardOf(b, 'Last?'), 2, 3)) &&
      (await finish(cardOf(b, 'Last?')).isEnabled()) &&
      unique(a, b, 9),
    'BLOCKED 同号换题后每端两次详情仍含旧题和旧版本，第二端保留旧进度和可用按钮。未触发提交，直接取消原生请求',
  )
  check(
    'FE7-forms-RUST-BLOCKED-versions',
    reads.every((r) => r.sameVersion && r.sameIndex && r.sameControl) && unique(a, b, 9),
    'BLOCKED 两端各两轮比对原 WSS 目标版本、完整待办索引及会话控制与输入版本，均未变化。额外 GET 只用于隔离验收，未获得可供前端辨认换题的信号',
  )
}

async function revisePython(a, b, last, [left, right]) {
  // Pause only the read-only preflight. Never arm the POST for this answer.
  const url = b.path + '/interactions'
  let held
  const release = Promise.withResolvers()
  const pause = async (route) => {
    if (route.request().method() === 'GET' && !held && !(await b.dock.isVisible())) {
      held = route.request()
      await release.promise
    }
    await route.fallback()
  }
  await b.page.route(url, pause)
  try {
    await b.activate(finish(last))
    await until(() => held)
    const hidden = !(await b.dock.count()) && unique(a, b, 9)
    await stage('revision')
    const peer = one((await latest(a, changed)).pending)
    assert.ok(peer.key === left.key && peer.contextVersion !== left.contextVersion)
    const readback = b.page.waitForResponse((r) => r.request() === held)
    release.resolve()
    const fresh = one((await (await readback).json()).pending)
    const message = b.dock.getByText('本次操作未发送，请按最新内容操作。', { exact: true })
    await message.waitFor()
    check(
      'W18-760',
      hidden &&
        peersAgree(peer, fresh) &&
        changed(fresh) &&
        fresh.key === right.key &&
        fresh.contextVersion !== right.contextVersion &&
        (await message.isVisible()) &&
        unique(a, b, 9),
      '第二端点击后暂停真实只读核对，首端先看到同号换题，再释放核对。新版本显示未发送提示，没有新增答复请求',
    )
  } finally {
    release.resolve()
    await b.page.unroute(url, pause)
  }

  await preview(a, 'Updated?').waitFor()
  await preview(b, 'Updated?').waitFor()
  const notice = b.dock.getByText('本次操作未发送，请按最新内容操作。', { exact: true })
  const compact =
    (await b.dock.locator('.interaction-banner').isVisible()) &&
    (await notice.getAttribute('role')) === 'status'
  const untouched = await show(a, note)
  const finalChoice = await show(b, 'Last?')
  const empty = async (card) =>
    (await field(card).inputValue()) === '' &&
    !(await recover(card).count()) &&
    (await progress(card, 0, 3)) &&
    (await confirm(card).isDisabled())
  const noReuse = (await empty(untouched)) && (await empty(finalChoice))
  const revised = await show(b, 'Updated?')
  check(
    'FE7-forms-reset',
    noReuse && (await empty(revised)) && unique(a, b, 9),
    '同号换题重置本地确认进度，首端预设、第二端预设与变化题的旧值均未带入且没有找回入口',
  )
  const original = await show(b, note)
  check(
    'W18-632',
    compact &&
      (await notice.isVisible()) &&
      (await notice.getAttribute('role')) === 'status' &&
      !(await b.dock.getByRole('alert').count()) &&
      (await recover(original).isVisible()) &&
      unique(a, b, 9),
    '通知在紧凑栏和展开卡均以状态呈现，仍可手动找回可复核的旧文本，没有重发',
  )

  const input = field(original)
  const restore = async (key) => {
    await recover(original).waitFor()
    assert.ok((await input.inputValue()) === '' && (await confirm(original).isDisabled()))
    if (key) await recover(original).press(key)
    else await b.activate(recover(original))
    return (
      (await input.inputValue()) === 'retained reply' &&
      !(await recover(original).count()) &&
      (await confirm(original).isEnabled()) &&
      (await progress(original, 0, 3)) &&
      unique(a, b, 9)
    )
  }
  check('W18-407', await restore(), '手动点击只找回未变题目的旧自填原文，仍须逐题确认')
  await input.fill('')
  check('W18-408', await restore('Enter'), '清空后回车找回原文，未沿用旧确认或提交')
  await input.fill('')
  check('W18-409', await restore('Space'), '再次清空后空格找回原文，未沿用旧确认或提交')
}

async function maskedQuestion(a, b, legacy) {
  await stage('masked')
  const requests = await current(a, b, (r) => r.method === 'item/tool/requestUserInput')
  if (legacy) {
    const blocked = await Promise.all(
      [a, b].map(async (peer, i) => {
        const data = requests[i]
        await peer.activate(peer.dock.locator('.interaction-banner-main'))
        await peer.dock.locator('.request-card').waitFor()
        return (
          data.contextIncomplete === true &&
          data.contextIssue === 'missing' &&
          data.questions?.length === 0 &&
          (await peer.dock.getByText('无法核验此请求，请在原终端处理。', { exact: true }).isVisible()) &&
          !(await peer.dock.locator('.question, input, button.option, .question-list .primary').count())
        )
      }),
    )
    check(
      'FE7-forms-RUST-BLOCKED-W18-345',
      blocked.every(Boolean) && unique(a, b, 9),
      'BLOCKED Rust 将含保密题的整批标记为上下文缺失，两端均为零问题、无输入或提交按钮，提示回原终端处理',
    )
  } else {
    const first = await show(b, 'Masked?')
    const secret = field(first)
    check(
      'W18-345',
      requests.every((r) => r.questions[0].isSecret === true) &&
        (await secret.getAttribute('type')) === 'password' &&
        (await secret.getAttribute('autocomplete')) === 'off' &&
        (await secret.getAttribute('aria-label')) === 'Masked：其他操作或答案' &&
        unique(a, b, 9),
      '两端收到保密标志，第二端使用密码输入类型、关闭自动填充，未交付答案',
    )
  }
  await stage('cancel-masked')
  await cleared(a, b)
  await Promise.all([a, b].map((peer) => completeIndex(peer, (index) => index.items.length === 0)))
}

async function revision(a, b, legacy) {
  const { last, original } = await prepareRevision(a, b)
  if (legacy) await unchangedRust(a, b, original)
  else await revisePython(a, b, last, original)
  await stage('cancel')
  await cleared(a, b)
  await Promise.all([a, b].map((peer) => completeIndex(peer, (index) => index.items.length === 0)))
  await stage('final')
  check(
    'FE7-forms-cancel',
    unique(a, b, 9) &&
      !a.outgoing.length &&
      seen.size === 11 &&
      !(await a.page.locator('.interaction-window-stack').count()) &&
      !(await b.page.locator('.interaction-window-stack').count()),
    '明确取消后两端完整待办索引清空，题卡消失。十一个原始键累计五次合成拒绝、四次完整回答和零次旧版本交付',
  )
}

async function verify(a, b, requireCurrent = false) {
  const legacy = mode === 'rust' && !requireCurrent
  check(
    'FE7-forms-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '首端固定桌面，第二端按报告视口。两个独立设备登录同一目标、代次和原始会话',
  )
  await Promise.all([open(a), open(b)])
  await decisions(a, b)
  await editor(a, b)
  check(
    'W18-404',
    await edit(a, b, 'pointer', null, 6),
    '点击提交全部答案，原请求仅收到一次改选后的 Second 和保留空格的末题原文',
  )
  check(
    'W18-405',
    await edit(a, b, 'enter', 'Enter', 7),
    '回车提交全部答案，原请求仅收到一次改选后的 Second 和保留空格的末题原文',
  )
  check(
    'W18-406',
    await edit(a, b, 'space', 'Space', 8),
    '空格提交全部答案，原请求仅收到一次改选后的 Second 和保留空格的末题原文',
  )
  await maskedQuestion(a, b, legacy)
  await revision(a, b, legacy)
}
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
export { verify }
