// Use an independent ID and a single explicit activation for each native answer.
import assert from 'node:assert/strict'
import { check, button, narrow, pair } from './registry_fixture.mjs'
import { client, latest, cleared, open, peersAgree, stage, submit, one } from './interaction_pair.mjs'
import { observe, switchInline, pace, inline, noExtra } from './interaction_approvals_pair.mjs'

const inside = process.env.RC_TEST_ANSWER_PANEL === 'inline'
const surface = inside ? '内嵌' : '浮窗'
const id = (number) => 'W18-' + number
const modifiers = ['Shift', 'Control', 'Alt', 'Meta']
const focused = (element) => element.evaluate((el) => document.activeElement === el)
const seed = '独立聊天草稿'
const seen = new Set()

function* inputs() {
  const first = inside ? 370 : 356
  const keys = ['pointer', 'Enter', 'Space']
  for (const [i, key] of keys.entries()) yield [first + i, 'choice', key]
  for (const [i, key] of ['input', ...keys].entries()) yield [first + 3 + i, 'text', key]
  for (const [i, mod] of modifiers.entries()) {
    yield [(inside ? 910 : 878) + i, 'text', mod + '+Enter', i]
    yield [(inside ? 934 : 902) + i, 'choice', mod + '+Enter', i]
    yield [(inside ? 938 : 906) + i, 'choice', mod + '+Space', i]
  }
  if (inside) for (const [i, key] of ['input', ...keys].entries()) yield [420 + i, 'batch', key]
}

async function exerciseKey(peer, control, key) {
  // Keep only the final key for this particular activation. Never collect typed text.
  await control.evaluate((el) => {
    window.actionKey = null
    const watch = (event) => {
      if (['Alt', 'Meta', 'Shift', 'Control'].includes(event.key)) return
      window.removeEventListener('keydown', watch, true)
      window.actionKey = { event, matched: el === event.target, bubbled: false }
    }
    window.addEventListener('keydown', watch, true)
    if (!window.markBubbled) {
      window.markBubbled = true
      window.addEventListener('keydown', (e) => {
        if (window.actionKey?.event === e) window.actionKey.bubbled = true
      })
    }
  })
  await control.press(key)
  return consumed(peer, key)
}
async function consumed(peer, key) {
  return peer.page.evaluate((key) => {
    const { event, matched, bubbled } = window.actionKey
    const [modifier, name] = key.split('+')
    const result =
      matched &&
      event.isTrusted &&
      event.getModifierState(modifier) &&
      event.key === (name === 'Space' ? ' ' : name) &&
      event.defaultPrevented &&
      !bubbled
    window.actionKey = null
    return result
  }, key)
}

async function activate(a, b, area, kind, key, i, n, done) {
  const silent = () => noExtra(a, b, done)
  const answers = {}
  const choice = area.locator('.question .option')
  const entry = area.locator('.question input')
  let control
  if (kind !== 'text') {
    await choice.first().waitFor()
    const last = kind === 'batch' || (i !== undefined && key.endsWith('Enter'))
    control = last ? choice.last() : choice.first()
    answers.value = [last ? 'Second' : 'First']
    if (kind === 'batch') {
      await b.activate(control)
      await b.activate(button(area.filter({ hasText: 'Which value?' }), '确认本题'))
      await area.filter({ hasText: 'Which value?' }).waitFor({ state: 'detached' })
      await entry.waitFor()
      assert.ok(silent())
    } else if (last) {
      const mod = modifiers[i]
      const down = await exerciseKey(b, area.locator('.option-list'), mod + '+ArrowDown')
      check(
        id((inside ? 926 : 894) + i),
        down && (await focused(choice.first())) && silent(),
        surface + mod + '+↓ 只移动到首项，未答复',
      )
      const up = await exerciseKey(b, choice.first(), mod + '+ArrowUp')
      check(
        id((inside ? 930 : 898) + i),
        up && (await focused(choice.last())) && silent(),
        surface + mod + '+↑ 从首项回绕至末项，无答复',
      )
    }
  }
  if (kind !== 'choice') {
    if (i !== undefined) {
      await entry.fill('    ')
      const blocked = await exerciseKey(b, entry, key)
      check(
        id((inside ? 914 : 882) + i),
        blocked && (await entry.inputValue()) === '    ' && silent(),
        surface + key + ' 仅空白时消费按键，未发出答案',
      )
    }
    const value = '  reply ' + id(n) + '  '
    await entry.fill(value)
    answers.note = [value]
    control =
      key === 'input' || i !== undefined
        ? entry
        : button(area, kind === 'batch' ? '提交全部答案' : '提交答案')
  }
  await control.waitFor()
  assert.ok(silent())
  let keyOk = true
  const trigger = async () => {
    if (key === 'pointer') await b.activate(control)
    else if (i !== undefined) keyOk = await exerciseKey(b, control, key)
    else await control.press(key === 'input' ? 'Enter' : key)
  }
  return { answers, trigger, accepted: () => keyOk }
}

async function verify(a, b) {
  const limits = [a, b].map(pace)
  check(
    'FE7-answers-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      a.target === b.target &&
      peersAgree(a.first, b.first) &&
      noExtra(a, b, 0),
    '两个设备进入同一合成会话，均未回复初始审批',
  )
  await open(a)
  await stage('ready')
  await cleared(a, b)
  if (inside) await switchInline(b)
  else await open(b)
  const draft = b.page.getByLabel('会话消息输入', { exact: true })
  await draft.fill(seed)
  let done = 0
  for (const [number, kind, key, i] of inputs()) {
    await Promise.all(limits.map((wait) => wait()))
    await stage(id(number))
    const [left, right] = await Promise.all(
      [a, b].map(async (peer) => {
        const view = await latest(peer, (r) => r.method === 'item/tool/requestUserInput' && !seen.has(r.key))
        assert.equal(view.epoch, peer.epoch)
        return one(view.pending)
      }),
    )
    assert.ok(peersAgree(left, right) && right.questions.length === (kind === 'batch' ? 2 : 1))
    seen.add(right.key)
    await a.dock.waitFor()
    if (!inside) await b.activate(b.dock.locator('.interaction-banner-main'))
    const area = inside ? inline(b) : b.dock.locator('.request-card')
    await area.first().waitFor()
    const action = await activate(a, b, area, kind, key, i, number, done)
    const close = observe(b, right)
    const receipt = await submit(b, right, { answers: action.answers }, action.trigger)
    const reads = await close()
    await cleared(a, b)
    await inline(b).first().waitFor({ state: 'detached' })
    await stage('next')
    done++
    check(
      id(number),
      reads &&
        receipt &&
        action.accepted() &&
        seen.size === done &&
        noExtra(a, b, done) &&
        (await draft.inputValue()) === seed,
      surface +
        { text: '自填', choice: '候选', batch: '整批' }[kind] +
        ' ' +
        (key === 'input' ? '输入框回车' : key) +
        '。复核 H091、H086、H067、H045 后一次 H092，目标逐题验收原编号及单项原文，另一端未代答，聊天草稿未变',
    )
  }
  await stage('final')
  check(
    'FE7-answers-final',
    noExtra(a, b, inside ? 23 : 19),
    '所有答复已与合成目标的完整记录逐条核对，未出现额外答复',
  )
}
await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
