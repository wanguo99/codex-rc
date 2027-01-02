import { check } from './check.mjs'

const index = (how) => ['click', 'Enter', 'Space'].indexOf(how)
const draft = (p) =>
  p.evaluate(() => {
    const row = window.drafts.get('batch')
    return [row.values, [...(row.confirmed ?? [])], [...(row.dismissed ?? [])], window.sends]
  })
const title = (p) => p.locator('.request-heading strong').allTextContents()
const button = (p, name) => p.getByRole('button', { name, exact: true })
const gesture = (p) => p.evaluate(() => window.batchGesture)

export async function observe(p) {
  await p.evaluate(() => {
    function track(event, how) {
      if (!event.isTrusted || !event.target.closest('.request-card')) return
      const item = event.target.closest('button,input')
      if (!item) return
      const label = item.matches('input')
        ? 'input'
        : item.matches('.option')
          ? 'option'
          : (item.getAttribute('aria-label') ?? item.textContent.trim())
      window.batchGesture = [how, label]
    }
    document.addEventListener(
      'click',
      (event) => {
        if (event.detail > 0) track(event, 'click')
      },
      true,
    )
    document.addEventListener(
      'keydown',
      (event) => {
        if (event.key === 'Enter' || event.key === ' ')
          track(event, event.key === 'Enter' ? 'Enter' : 'Space')
      },
      true,
    )
  })
}

export async function order(p, inline) {
  const cards = await p.evaluate(async () => {
    const { interactionCards } = await import('/src/domain/interactionWindows.ts')
    return interactionCards(window.fixture.pending[0], window.drafts.get('batch')).map((c) => [
      JSON.parse(c.key),
      c.request.key,
      c.request.title,
      c.request.questions[0].id,
      c.batch.length,
    ])
  })
  const expected = ['alpha', 'beta'].map((id, i) => [
    ['batch', id],
    'batch',
    '模拟问题 · ' + (i + 1) + '/2',
    id,
    2,
  ])
  const headings = await title(p)
  const count = await p.locator('.question-progress').allInnerTexts()
  if (inline) {
    check(
      'W18-385',
      [cards, headings, count],
      [
        expected,
        ['模拟问题 · 1/2', '模拟问题 · 2/2'],
        ['已确认 0/2 · 答完一起提交', '已确认 0/2 · 答完一起提交'],
      ],
    )
  } else {
    check(
      'W18-384',
      [cards, headings, count, await p.locator('.interaction-stack-preview strong').innerText()],
      [expected, ['模拟问题 · 1/2'], ['已确认 0/2 · 答完一起提交'], '请回答beta'],
    )
  }
}

export async function reuse(p, inline, how, first) {
  const ids = inline ? ['W18-424', 'W18-425', 'W18-426'] : ['W18-407', 'W18-408', 'W18-409']
  check(
    ids[index(how)],
    [await gesture(p), await first.locator('input').inputValue(), await draft(p)],
    [[how, '找回之前的答案'], '之前', [{ alpha: '之前' }, [], [], []]],
  )
}

export async function choose(p, inline, how, first) {
  const ids = inline ? ['W18-410', 'W18-411', 'W18-412'] : ['W18-393', 'W18-394', 'W18-395']
  check(
    ids[index(how)],
    [await gesture(p), await first.locator('.option.chosen .option-indicator').innerText(), await draft(p)],
    [[how, 'option'], '✓', [{ alpha: '默认' }, [], [], []]],
  )
}

export async function confirmed(p, inline, how, second) {
  const ids = inline
    ? ['W18-413', 'W18-414', 'W18-415', 'W18-416']
    : ['W18-396', 'W18-397', 'W18-398', 'W18-399']
  const expected = how === 'input' ? '第一次' : '默认'
  const state = await draft(p)
  const type = how === 'input' ? ['Enter', 'input'] : [how, '确认本题']
  check(
    ids[index(how) + 1],
    [await gesture(p), state, await button(second, '提交全部答案').isDisabled()],
    [type, [{ alpha: expected }, ['alpha'], [], []], true],
  )
  check(
    'W18-386',
    [await title(p), state, await p.locator('.interaction-stack-preview').count()],
    [['模拟问题 · 2/2'], [{ alpha: expected }, ['alpha'], [], []], 0],
  )
}

export async function revise(p, inline, how, second) {
  const ids = inline ? ['W18-417', 'W18-418', 'W18-419'] : ['W18-400', 'W18-401', 'W18-402']
  check(
    ids[index(how)],
    [await gesture(p), await draft(p), await second.locator('.question-progress').innerText()],
    [[how, '修改已确认答案'], [{ alpha: '默认' }, [], [], []], '已确认 0/2 · 答完一起提交'],
  )
}

export async function send(p, inline, how) {
  const ids = inline
    ? ['W18-420', 'W18-421', 'W18-422', 'W18-423']
    : ['W18-403', 'W18-404', 'W18-405', 'W18-406']
  const expected = { answers: { alpha: [how === 'input' ? '第一次' : '默认'], beta: ['第二次'] } }
  const type = how === 'input' ? ['Enter', 'input'] : [how, '提交全部答案']
  check(
    ids[index(how) + 1],
    [await gesture(p), await p.evaluate(() => window.sends)],
    [type, [['batch', expected, true]]],
  )
}

export async function hidden(p) {
  check('W18-387', [await title(p), await draft(p)], [['模拟问题 · 2/2'], [{}, [], ['alpha'], []]])
}
export async function reveal(p) {
  check(
    'W18-388',
    [await title(p), await draft(p), await button(p, '提交全部答案').isDisabled()],
    [['模拟问题 · 1/2'], [{ beta: '第二题' }, ['beta'], [], []], true],
  )
}
export async function closed(p, inline) {
  const signals = await p.evaluate(() => window.calls.filter(([name]) => name === 'close'))
  check(
    'W18-389',
    [signals, await p.locator('.interaction-window-stack').count(), await draft(p)],
    [inline ? [['close', 'batch']] : [], 0, [{ beta: '第二题' }, ['beta'], [], []]],
  )
}

export async function validate(p, mountCard, option, prompt) {
  // The last visible field is valid in all cases. The remaining stored answer
  // must be checked again before dispatch, including before a repeated submit.
  const batch = [option, prompt]
  for (const [id, values, duplicate] of [
    ['W18-390', { free: '最后一题' }, false],
    ['W18-391', { only: '甲', free: '最后一题' }, true],
    ['W18-392', { only: '选项已撤下', free: '最后一题' }, false],
    ['W18-392', { only: '甲', free: ' '.repeat(3) }, false],
    ['W18-392', { only: '甲', free: '文'.repeat(8001) }, false],
  ]) {
    const current = duplicate || values.only === '甲' ? option : prompt
    await mountCard(p, current, { batch, draft: { values, candidates: {} } })
    const previous = duplicate ? 'only' : current === prompt ? 'only' : 'free'
    await p.evaluate((previous) => {
      window.props.draft.confirmed = new Set([previous])
    }, previous)
    const send = button(p, '提交全部答案')
    await send.click()
    check(id, await p.evaluate(() => [[...window.props.draft.confirmed], window.calls]), [[previous], []])
  }
}
