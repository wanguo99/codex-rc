import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const writes = (p) => p.evaluate(() => window.writes)
const text = (p, msg) => p.getByText(msg, { exact: true })
export async function available(p, profile, apply) {
  const id = 'W20-176'
  check(
    id,
    [
      await text(p, '当前权限模式：standard').isVisible(),
      await profile.inputValue(),
      await apply.isDisabled(),
      await writes(p),
    ],
    [true, '', true, []],
  )
}
export async function chosen(p, profile, apply) {
  const id = 'W20-232'
  check(id, [await profile.inputValue(), await apply.isEnabled(), await writes(p)], ['standard', true, []])
}
export async function sent(p) {
  const id = 'W20-232'
  check(
    id,
    [await text(p, '当前权限模式：extended').isVisible(), await writes(p)],
    [true, [{ kind: 'permissions', permissions: 'standard' }]],
  )
}
export async function retained(p, model, effort, fast, profile) {
  const chosen = 'W20-227',
    reasoning = 'W20-228',
    tier = 'W20-229',
    permission = 'W20-230'
  const actual = await p.evaluate(() => [
    window.props.thread.model,
    window.props.thread.reasoningEffort,
    window.props.thread.serviceTier,
    window.props.thread.permissionProfile,
  ])
  check(
    chosen,
    [actual[0], await model.inputValue(), await button(p, '应用模型').isDisabled()],
    ['elsewhere', 'chosen', true],
  )
  check(reasoning, [actual[1], await effort.inputValue(), await writes(p)], ['low', 'high', []])
  check(
    tier,
    [actual[2], await fast.getAttribute('aria-checked'), await fast.isDisabled()],
    [null, 'true', true],
  )
  check(
    permission,
    [
      actual[3],
      await profile.inputValue(),
      await text(p, '当前权限模式：standard').isVisible(),
      await button(p, '应用权限模式').isDisabled(),
    ],
    ['other', 'extended', true, true],
  )
}
export async function posted(requests, commands) {
  const id = 'W20-231'
  check(
    id,
    [requests, commands],
    [['models', 'profiles'], [{ kind: 'settings', model: 'chosen', effort: 'high', serviceTier: 'fast' }]],
  )
}
export async function preview(model, fast, submit, saves, back) {
  const id = back ? 'W20-244' : 'W20-243',
    preview = 'W20-185'
  check(
    id,
    [await model.inputValue(), await fast.isChecked(), await submit.isDisabled(), await saves()],
    [back ? 'm1' : '', false, true, []],
  )
  check(
    preview,
    [await model.isEnabled(), await fast.isDisabled(), await submit.isDisabled(), await saves()],
    [true, true, true, []],
  )
}
export async function cleared(model, fast, saves) {
  const id = 'W20-245',
    preview = 'W20-185'
  check(id, await saves(), [{ kind: 'settings', model: 'm1', serviceTier: null }])
  check(
    preview,
    [await model.inputValue(), await fast.isEnabled(), await saves()],
    ['m1', true, [{ kind: 'settings', model: 'm1', serviceTier: null }]],
  )
}
export async function secondary(model, fast, submit, saves) {
  const id = 'W20-246'
  check(
    id,
    [
      await model.inputValue(),
      await fast.isDisabled(),
      await fast.isChecked(),
      await submit.isEnabled(),
      await saves(),
    ],
    ['m2', true, false, true, []],
  )
}
export async function omitted(model, saves) {
  const id = 'W20-247'
  check(id, [await model.inputValue(), await saves()], ['m2', [{ kind: 'settings', model: 'm2' }]])
}
