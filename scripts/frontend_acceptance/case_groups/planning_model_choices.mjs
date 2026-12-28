import { check } from './check.mjs'

const writes = (p) => p.evaluate(() => window.writes)
const calls = (p) => p.evaluate(() => window.reads.map((r) => r.key))
const ids = (select) => select.locator('option').evaluateAll((os) => os.map((e) => e.value))
const description = (p, text) => p.getByText(text, { exact: true })
const state = async (control) => [
  await control.getAttribute('aria-checked'),
  await control.innerText(),
  await control.isEnabled(),
]
export async function available(p, model, effort, fast) {
  const settings = 'W20-129',
    available = 'W20-131',
    name = 'W20-142'
  check(
    settings,
    [
      await model.inputValue(),
      await effort.inputValue(),
      await fast.isChecked(),
      await description(p, '设置仅作用于当前连接和会话的后续轮次。').isVisible(),
    ],
    ['base', 'medium', false, true],
  )
  check(
    available,
    [await ids(model), await calls(p), await writes(p)],
    [['', 'base', 'another', 'plain', 'lite'], ['models', 'profiles'], []],
  )
  check(
    name,
    [
      await model.locator('option[value=base]').innerText(),
      await model.locator('option[value=another]').innerText(),
    ],
    ['合成基础模型', 'another'],
  )
}
export async function selected(p, model, effort, fast) {
  const id = 'W20-145'
  check(
    id,
    [await model.inputValue(), await effort.inputValue(), await state(fast), await calls(p), await writes(p)],
    ['another', 'low', ['false', 'Fast 关闭', true], ['models', 'profiles'], []],
  )
}
export async function unsupported(p, effort, fast, apply) {
  const invalid = 'W20-151',
    disabled = 'W20-161',
    empty = 'W20-153'
  check(
    invalid,
    [await effort.inputValue(), await effort.isEnabled(), await ids(effort)],
    ['', true, ['', 'low', 'medium', 'high']],
  )
  check(disabled, [await state(fast), await writes(p)], [['false', 'Fast 关闭', false], []])
  await apply.click()
  check(
    empty,
    [
      await effort.evaluate((e) => [e.selectedOptions[0].disabled, e.selectedOptions[0].text]),
      await writes(p),
    ],
    [[true, '默认'], [{ kind: 'settings', model: 'plain' }]],
  )
}
export async function missing(p, model, effort, apply) {
  const id = 'W20-129'
  check(
    id,
    [await model.inputValue(), await effort.inputValue(), await apply.isDisabled(), await writes(p)],
    ['', '', true, []],
  )
}
export async function active(p, fast) {
  const id = 'W20-160'
  check(id, [await state(fast), await writes(p)], [['true', 'Fast 开启', true], []])
}
export async function converted(p, fast) {
  const label = 'W20-159',
    convert = 'W20-171'
  const [submitted] = await writes(p)
  check(label, [await fast.isChecked(), submitted.serviceTier], [true, 'express'])
  check(convert, submitted, { kind: 'settings', model: 'another', effort: 'low', serviceTier: 'express' })
}
export async function custom(p, fast) {
  const id = 'W20-160'
  check(id, [await state(fast), await writes(p)], [['true', 'Fast 开启', true], []])
}
export async function customLost(p, fast) {
  const id = 'W20-173'
  check(
    id,
    [await state(fast), await writes(p)],
    [['false', 'Fast 关闭', false], [{ kind: 'settings', model: 'lite' }]],
  )
}
export async function initial(p, profile, apply) {
  const scope = 'W20-132',
    current = 'W20-175',
    same = 'W20-181'
  check(
    scope,
    [await ids(profile), await calls(p), await profile.locator('option[value=locked]').isDisabled()],
    [['', 'default', 'limited', 'locked'], ['models', 'profiles'], true],
  )
  check(
    current,
    [
      await profile.inputValue(),
      await description(p, '当前权限模式：default').isVisible(),
      await description(p, '当前权限').isVisible(),
    ],
    ['default', true, true],
  )
  check(same, [await apply.isDisabled(), await writes(p)], [true, []])
}
export async function permission(p, profile, apply) {
  const id = 'W20-178'
  check(
    id,
    [
      await profile.inputValue(),
      await description(p, '仅后续轮次生效').isVisible(),
      await apply.isEnabled(),
      await writes(p),
    ],
    ['limited', true, true, []],
  )
}
export async function restricted(p, profile, apply) {
  const id = 'W20-178'
  check(id, [await profile.inputValue(), await apply.isDisabled(), await writes(p)], ['locked', true, []])
}
export async function blocked(p, reason, muted, fields) {
  const id = muted ? 'W20-188' : reason === 'pendingUncertain' ? 'W20-187' : null
  if (!id) return
  const { dialog, fast, applyModel, applyProfile } = fields(p)
  check(
    id,
    [
      await dialog.getByText(/请先处理实际待交互请求/).isVisible(),
      await fast.isDisabled(),
      await applyModel.isDisabled(),
      await applyProfile.isDisabled(),
      await writes(p),
    ],
    [!muted, true, true, true, []],
  )
}
export async function standalone(p, requests, model, profile) {
  const models = 'W20-140',
    profiles = 'W20-141'
  check(
    models,
    [requests.filter(([path]) => path === '/models'), await model.inputValue(), await writes(p)],
    [[['/models', 'GET']], 'base', []],
  )
  check(
    profiles,
    [
      requests.filter(([path]) => path === '/permission-profiles'),
      await profile.inputValue(),
      await writes(p),
    ],
    [[['/permission-profiles', 'GET']], 'default', []],
  )
}
export async function mutate(p, base) {
  const model = 'W20-210',
    permission = 'W20-211'
  const [one, two] = await writes(p)
  check(model, one, [base + '/settings', { model: 'another', effort: 'low' }, 'PATCH'])
  check(permission, two, [base + '/settings', { permissions: 'limited' }, 'PATCH'])
}
export async function next(model, effort, writes) {
  const id = 'W20-147'
  check(id, [await model.inputValue(), await effort.inputValue(), writes], ['fixture-next', 'high', []])
}
export async function previous(model, effort, writes) {
  const id = 'W20-148'
  check(id, [await model.inputValue(), await effort.inputValue(), writes], ['fixture-model', '', []])
}
