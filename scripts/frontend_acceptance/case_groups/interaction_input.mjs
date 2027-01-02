import { check } from './check.mjs'

const calls = (p) => p.evaluate(() => window.calls)
const labels = (p) => p.locator('.question .option span:nth-child(2)').allTextContents()
const field = (input) =>
  input.evaluate((el) => [
    el.type,
    el.getAttribute('autocomplete'),
    el.getAttribute('aria-label'),
    el.maxLength,
  ])
const asyncNote = '异步提问 · Codex 可以继续工作，答案将作为会话消息提交。'

export async function fixed(p) {
  check(
    'W18-342',
    [
      await labels(p),
      await p.locator('.question input').count(),
      await p.locator('.question >small').textContent(),
    ],
    [['甲第一个', '乙第二个'], 0, '此问题仅支持所列选项。'],
  )
}

export async function content(p, input, async) {
  const body = await p.evaluate(() => [
    window.props.request.method,
    document.querySelector('.question .muted').textContent,
    document.querySelector('.question p').textContent,
    document.querySelector('.request-content>p')?.innerText.trim(),
    window.calls,
  ])
  if (async) {
    check('W18-341', body, ['agentMessage/asyncQuestion', '说明', '补充内容', asyncNote, []])
  } else {
    check('W18-340', body, ['item/tool/requestUserInput', '说明', '补充内容', undefined, []])
  }
  check(
    'W18-344',
    [await field(input), await labels(p)],
    [['text', 'off', '说明：其他操作或答案', 8000], ['默认']],
  )
}

export async function changed(p, input, matching) {
  const state = [
    await input.inputValue(),
    await p.locator('.option.chosen[aria-pressed="true"] span:nth-child(2)').allTextContents(),
    await calls(p),
  ]
  if (matching) {
    check('W18-346', state, ['默认', ['默认'], []])
  } else {
    check('W18-347', state, ['  说明  ', [], []])
  }
}

export async function secret(input) {
  check('W18-345', await field(input), ['password', 'off', '说明：其他操作或答案', 8000])
  await input.evaluate((el) => {
    window.enterEvents = []
    el.addEventListener(
      'keydown',
      (event) => {
        if (event.key === 'Enter') window.enterEvents.push(event)
      },
      true,
    )
  })
}

const keys = (p) =>
  p.evaluate(() =>
    window.enterEvents.map((event) => [
      event.isComposing,
      event.keyCode === 229,
      event.repeat,
      event.defaultPrevented,
    ]),
  )

export async function blank(p, submit) {
  check(
    'W18-348',
    [await submit.isDisabled(), await keys(p), await calls(p)],
    [true, [[false, false, false, true]], []],
  )
}

export async function composing(p) {
  check('W18-351', [(await keys(p))[1], await calls(p)], [[false, false, false, false], []])
}

export async function guards(p) {
  const [, , event, keyCode, repeated] = await keys(p)
  const emitted = await calls(p)
  check('W18-353', [event, emitted], [[true, false, false, false], []])
  check('W18-354', [keyCode, emitted], [[false, true, false, false], []])
  check('W18-355', [repeated, emitted], [[false, false, true, false], []])
}

export async function limit(input) {
  check('W18-349', await input.evaluate((el) => [el.value.length, el.value === '星'.repeat(8000)]), [
    8000,
    true,
  ])
}

export async function finish(p, mountCard, prompt, fieldOf) {
  const result = await p.evaluate(async () => {
    const { assembleAnswers } = await import('/src/domain/questionAnswers.ts')
    const answer = window.calls[0]?.[1]?.answers?.free
    const invalid = assembleAnswers(window.props.request.questions, { free: '文'.repeat(8001) })
    return [
      window.calls.length,
      answer?.length,
      answer?.[0]?.length,
      answer?.[0] === '🌙'.repeat(4000),
      invalid,
    ]
  })
  check('W18-349', result, [1, 1, 8000, true, null])
  check('W18-352', [(await keys(p)).slice(5), result[0]], [[[false, false, false, true]], 1])
  await mountCard(p, { ...prompt, header: '补充说明', isOther: false, options: [] })
  check(
    'W18-343',
    [await field(fieldOf(p)), await labels(p), await calls(p)],
    [['text', 'off', '补充说明：其他操作或答案', 8000], [], []],
  )
}

export async function invalid(p) {
  check(
    'W18-350',
    [
      await p.evaluate(() => window.props.draft),
      await p.locator('.option.chosen').count(),
      await labels(p),
      await calls(p),
    ],
    [{ values: {}, candidates: { only: '' } }, 0, ['甲第一个'], []],
  )
}

export async function asyncText(p, change) {
  const notes = (await p.locator('.request-content>p').allInnerTexts()).map((note) => note.trim())
  const denied = '当前会话暂不接受答案，请先处理阻塞交互或等待恢复。'
  const deferred = '会话有待处理审批。可先填写答案，排队后将在会话可接收时发送。'
  if (change === 'disabled') {
    check('W18-857', notes, [asyncNote, denied])
  } else if (change === 'deferred') {
    check('W18-860', notes, [asyncNote, deferred])
  } else if (change.method) {
    check('W18-859', notes, [denied])
  } else {
    check('W18-858', notes, [denied])
  }
}
