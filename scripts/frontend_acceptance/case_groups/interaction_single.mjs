import { check } from './check.mjs'

// Only observe trusted activation gestures in the isolated component fixture.
// The scoped HTTP projections are also checked by workspace/question-editor.mjs.
export async function observe(p) {
  await p.evaluate(() => {
    const remember = (event, how) => {
      const control = event.target.closest('button,input')
      if (control && event.isTrusted) window.questionGesture = [how, control]
    }
    document.addEventListener(
      'click',
      (event) => {
        if (event.detail > 0) remember(event, 'click')
      },
      true,
    )
    document.addEventListener(
      'keydown',
      (event) => {
        if (event.key === 'Enter' || event.key === ' ')
          remember(event, event.key === 'Enter' ? 'Enter' : 'Space')
      },
      true,
    )
  })
}

export async function submit(locator, inline, async, how, option) {
  const table = inline
    ? async
      ? ['W18-377', 'W18-378', 'W18-379', 'W18-380', 'W18-381', 'W18-382', 'W18-383']
      : ['W18-370', 'W18-371', 'W18-372', 'W18-373', 'W18-374', 'W18-375', 'W18-376']
    : async
      ? ['W18-363', 'W18-364', 'W18-365', 'W18-366', 'W18-367', 'W18-368', 'W18-369']
      : ['W18-356', 'W18-357', 'W18-358', 'W18-359', 'W18-360', 'W18-361', 'W18-362']
  const index = option
    ? ['click', 'Enter', 'Space'].indexOf(how)
    : 3 + ['Enter', 'click', 'buttonEnter', 'buttonSpace'].indexOf(how)
  const result = await locator.evaluate((el) => {
    const [gesture, target] = window.questionGesture
    window.questionGesture = null
    const { method, blocking, questions } = window.props.request
    return [
      target === el,
      gesture,
      !!el.closest('.inline-interaction-body'),
      el.matches('.option') ? 'option' : el.tagName.toLowerCase(),
      method,
      blocking,
      questions[0].id,
      window.calls,
    ]
  })
  const method = async ? 'agentMessage/asyncQuestion' : 'item/tool/requestUserInput'
  const expected = option ? '默认' : '  说明  '
  check(table[index], result, [
    true,
    how.replace('button', ''),
    inline,
    option ? 'option' : how === 'Enter' ? 'input' : 'button',
    method,
    async ? false : undefined,
    'free',
    [['answer', { answers: { free: [expected] } }]],
  ])
}

const offset = (modifier) => ['Shift', 'Control', 'Alt', 'Meta'].indexOf(modifier)
const eventState = (p, modifier) =>
  p.evaluate((modifier) => {
    const { e, bubbled } = window.keyState
    return [
      e.key,
      e.isTrusted,
      e.getModifierState(modifier),
      e.defaultPrevented,
      bubbled,
      !!e.target.closest('.inline-interaction-body'),
    ]
  }, modifier)

export async function text(p, input, modifier, inline, blank) {
  const ids = inline
    ? blank
      ? ['W18-914', 'W18-915', 'W18-916', 'W18-917']
      : ['W18-910', 'W18-911', 'W18-912', 'W18-913']
    : blank
      ? ['W18-882', 'W18-883', 'W18-884', 'W18-885']
      : ['W18-878', 'W18-879', 'W18-880', 'W18-881']
  const value = blank ? '    ' : '  ' + modifier + ' 示例 '
  const calls = blank ? [] : [['answer', { answers: { one: [value] } }]]
  check(
    ids[offset(modifier)],
    [await eventState(p, modifier), await input.inputValue(), await p.evaluate(() => window.calls)],
    [['Enter', true, true, true, false, inline], value, calls],
  )
}

export async function modified(p, modifier, inline, key) {
  const ids = inline
    ? {
        ArrowDown: ['W18-926', 'W18-927', 'W18-928', 'W18-929'],
        ArrowUp: ['W18-930', 'W18-931', 'W18-932', 'W18-933'],
        Enter: ['W18-934', 'W18-935', 'W18-936', 'W18-937'],
        Space: ['W18-938', 'W18-939', 'W18-940', 'W18-941'],
      }
    : {
        ArrowDown: ['W18-894', 'W18-895', 'W18-896', 'W18-897'],
        ArrowUp: ['W18-898', 'W18-899', 'W18-900', 'W18-901'],
        Enter: ['W18-902', 'W18-903', 'W18-904', 'W18-905'],
        Space: ['W18-906', 'W18-907', 'W18-908', 'W18-909'],
      }
  const index = key === 'ArrowUp' || key === 'Enter' ? 1 : 0
  const response = key.startsWith('Arrow')
    ? []
    : [['answer', { answers: { one: [index === 1 ? '乙' : '甲'] } }]]
  const state = await p.evaluate(() => {
    const list = Array.from(document.querySelectorAll('.option-list button.option'))
    return [
      list.indexOf(document.activeElement),
      list.findIndex((el) => el.getAttribute('aria-pressed') === 'true'),
      window.calls,
    ]
  })
  check(
    ids[key][offset(modifier)],
    [await eventState(p, modifier), state],
    [
      [key === 'Space' ? ' ' : key, true, true, true, false, inline],
      [index, index, response],
    ],
  )
}
