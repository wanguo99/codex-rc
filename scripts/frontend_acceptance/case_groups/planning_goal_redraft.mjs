import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const field = (p) => p.getByLabel('目标内容', { exact: true })
const replace = (p) => button(p, '确认替换目标')
const restore = (p) => button(p, '还原原文')
const earlier = '待核对的目标'
const change = (p) => p.evaluate(() => window.sample.changes)
const editCommand = { change: 'edit', expectedUpdatedAt: 31, expectedRevision: 'b'.repeat(64) }
const redraft = { ...editCommand, replaceIfIdle: true }
const actions = async (p) => [await restore(p).isDisabled(), await replace(p).isDisabled()]
export async function available(p) {
  const id = 'W19-541',
    unknown = 'W19-542'
  check(
    id,
    [
      await button(p, '重新制定目标').isEnabled(),
      await button(p, '编辑目标').count(),
      await button(p, '暂停目标').isEnabled(),
      await button(p, '清除目标').isEnabled(),
    ],
    [true, 0, true, true],
  )
  check(
    unknown,
    [
      await p.evaluate(() => [window.props.thread.collaborationMode, window.props.thread.modeRevision]),
      await button(p, '重新制定目标').isEnabled(),
      await change(p),
    ],
    [[null, null], true, []],
  )
}
export async function instead(p, patch) {
  const id = patch.collaborationMode ? 'W19-545' : 'W19-544'
  check(
    id,
    [await button(p, '编辑目标').isEnabled(), await button(p, '重新制定目标').count(), await change(p)],
    [true, 0, []],
  )
}
export async function initial(p, text) {
  const id = 'W19-549',
    unchanged = 'W19-551'
  check(
    id,
    [
      await field(p).inputValue(),
      await field(p).evaluate((el) => el.rows),
      await button(p, '填入示例').count(),
      await button(p, '仅创建目标').count(),
    ],
    [text, 6, 0, 0],
  )
  check(unchanged, [await actions(p), await change(p)], [[true, true], []])
}
export async function show(p, key, open, source, text) {
  const ids = {
    click: ['W19-555', 'W19-556'],
    tap: ['W19-557', 'W19-558'],
    Enter: ['W19-559', 'W19-560'],
    Space: ['W19-561', 'W19-562'],
  }
  const id = ids[key][open ? 0 : 1]
  check(
    id,
    [await source.isVisible(), await source.textContent(), await field(p).inputValue(), await change(p)],
    [open, text, '修改稿', []],
  )
}
export async function original(p, source, text, selected) {
  const scroll = 'W19-563',
    select = 'W19-564'
  check(
    scroll,
    await source.evaluate((el) => [
      el.scrollHeight > el.clientHeight,
      parseFloat(getComputedStyle(el).maxHeight),
      el.scrollTop,
    ]),
    [true, Math.min(p.viewportSize().height * 0.26, 180), 80],
  )
  check(select, [selected, await field(p).inputValue(), await change(p)], [['text', 80, text], '修改稿', []])
}
export async function newline(p, content) {
  const id = 'W19-550'
  check(
    id,
    [await content.inputValue(), await replace(p).isEnabled(), await change(p)],
    ['修改稿\n', true, []],
  )
}
export async function phone(p, text, progress) {
  const cancel = 'W19-567',
    open = 'W19-548',
    reset = 'W19-554',
    close = 'W19-568',
    short = 'W19-579'
  const action = button(p, '重新制定目标')
  await action.click()
  check(cancel, [await field(p).inputValue(), await actions(p), await change(p)], [text, [true, true], []])
  await progress(p, { goal: { attachment: 'file', objective: text } })
  await button(p, '展开完整目标').tap()
  await action.tap()
  check(
    open,
    [
      await field(p).inputValue(),
      await field(p).evaluate((el) => el.rows),
      await p.getByText(/已带入原文/).isVisible(),
      await change(p),
    ],
    [text, 6, true, []],
  )
  await field(p).fill('手机上独立输入的修改')
  await restore(p).tap()
  check(reset, [await field(p).inputValue(), await actions(p), await change(p)], [text, [true, true], []])
  await field(p).fill('不提交的内容')
  await button(p, '取消').tap()
  check(close, [await field(p).count(), await action.isEnabled(), await change(p)], [0, true, []])
  await action.tap()
  check(close, await field(p).inputValue(), text)
  await field(p).fill('短目标')
  await replace(p).tap()
  await action.waitFor()
  check(
    short,
    [await change(p), await p.evaluate(() => window.sample.controls)],
    [[{ ...redraft, objective: '短目标' }], 1],
  )
}
export async function whitespace(p, original) {
  const id = 'W19-552'
  check(
    id,
    [await field(p).inputValue(), await actions(p), await change(p)],
    ['  ' + original + '\n', [false, true], []],
  )
}
export async function length(p) {
  const id = 'W19-573'
  check(
    id,
    [
      await p
        .getByRole('alert')
        .innerText()
        .then((t) => t.includes('30000') && t.includes('已保留')),
      await replace(p).isDisabled(),
      (await field(p).inputValue()).length,
      await change(p),
    ],
    [true, true, 30001, []],
  )
}
export async function attachment(p, objective) {
  const id = 'W19-237'
  check(
    id,
    [
      await field(p).inputValue(),
      await p.getByText(/全文将保存到目标设备的 Codex 附件目录/).isVisible(),
      await replace(p).isEnabled(),
      await change(p),
    ],
    [' ' + objective + ' ', true, true, []],
  )
}
export async function saved(p, changes, objective) {
  const id = 'W19-580'
  check(
    id,
    [
      changes,
      await p.evaluate(() => window.sample.controls),
      await p.locator('.task-card .task-text').textContent(),
    ],
    [[{ ...redraft, objective, useAttachment: true }], 1, objective],
  )
}
export async function edit(p) {
  const id = 'W19-572'
  check(
    id,
    [await change(p), await button(p, '重新制定目标').isEnabled()],
    [[{ ...editCommand, objective: '仍用普通编辑' }], true],
  )
}
export async function possible(p) {
  const id = 'W19-570'
  check(
    id,
    [
      await replace(p).isEnabled(),
      await field(p).inputValue(),
      await p.getByText(/会话状态已变化，草稿已保留/).count(),
      await change(p),
    ],
    [true, '补充验收条件', 0, []],
  )
}
export async function stale(p) {
  const id = 'W19-571'
  check(
    id,
    [
      await replace(p).isDisabled(),
      await p.getByText(/目标已变化，请保留需要的内容/).isVisible(),
      await p.getByText(/会话状态已变化，草稿已保留/).count(),
      await field(p).inputValue(),
      await change(p),
    ],
    [true, true, 0, '补充验收条件', []],
  )
}
export async function denied(p, patch) {
  const id = 'W19-575'
  check(
    id,
    [
      await p.evaluate(() => window.sample.controls),
      await p
        .getByRole('alert')
        .innerText()
        .then((t) => t.includes('未替换目标')),
      await change(p),
      await field(p).inputValue(),
      await p.evaluate(
        (keys) => Object.fromEntries(keys.map((key) => [key, window.sample.control.thread[key]])),
        Object.keys(patch),
      ),
    ],
    [1, true, [], '补充验收条件', patch],
  )
}
export async function busy(p) {
  const id = 'W19-268'
  await replace(p).evaluate((el) => el.click())
  check(
    id,
    [
      await field(p).isDisabled(),
      await restore(p).isDisabled(),
      await replace(p).isDisabled(),
      await p.getByText('正在处理…', { exact: true }).isVisible(),
      await p.evaluate(() => [window.sample.controls, window.sample.changes]),
    ],
    [true, true, true, true, [1, []]],
  )
}
export async function refused(p, state) {
  const review = state === 'unknown'
  const id = review ? 'W19-582' : 'W19-581'
  check(
    id,
    [
      await field(p).inputValue(),
      await replace(p).count(),
      await button(p, review ? '确认编辑目标' : '确认替换目标').isEnabled(),
      await p.evaluate(() => [window.sample.changes.length, window.sample.reviews]),
    ],
    ['补充验收条件', Number(!review), true, [1, review ? ['demo'] : []]],
  )
}
export async function keys(p, key, action) {
  const ids = {
    open: ['W19-691', 'W19-692'],
    reset: ['W19-693', 'W19-694'],
    cancel: ['W19-695', 'W19-696'],
    save: ['W19-697', 'W19-698'],
  }
  const id = ids[action][key === 'Enter' ? 0 : 1]
  if (action === 'open' || action === 'reset') {
    check(id, [await field(p).inputValue(), await actions(p), await change(p)], [earlier, [true, true], []])
  } else {
    check(
      id,
      [await field(p).count(), await button(p, '重新制定目标').isEnabled(), await change(p)],
      [0, true, action === 'save' ? [{ ...redraft, objective: '键盘提交的合成目标' }] : []],
    )
  }
}
export async function padded(p, source) {
  const edit = 'W19-226',
    id = 'W19-769'
  check(
    edit,
    [
      await field(p).evaluate((el) => el.rows),
      await replace(p).count(),
      await restore(p).count(),
      await p.getByText(/将替换原目标/).isVisible(),
    ],
    [5, 0, 0, true],
  )
  check(
    id,
    [await field(p).inputValue(), await button(p, '确认编辑目标').isEnabled(), await change(p)],
    [source, true, []],
  )
}
export async function editing(p, source) {
  const id = 'W19-231'
  check(
    id,
    [
      await field(p).isDisabled(),
      await field(p).inputValue(),
      await button(p, '确认编辑目标').isDisabled(),
      await change(p),
    ],
    [true, source, true, []],
  )
}
export async function cleaned(p, changes, text) {
  const id = 'W19-769'
  check(
    id,
    [changes, await p.locator('.task-card .task-text').innerText()],
    [[{ ...editCommand, objective: text }], text],
  )
}
export async function same(p, value) {
  const id = 'W19-770'
  check(
    id,
    [
      await field(p).inputValue(),
      await button(p, '确认编辑目标').isDisabled(),
      await p.evaluate(() => [window.sample.controls, window.sample.changes]),
    ],
    [value, true, [0, []]],
  )
}
export async function inside(p, changes) {
  const id = 'W19-771'
  check(
    id,
    [changes, await p.locator('.task-card .task-text').innerText()],
    [[{ ...editCommand, objective: '核对 留白' }], '核对 留白'],
  )
}
