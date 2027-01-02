import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const focused = (loc) => loc.evaluate((e) => e === document.activeElement)
const methods = ['click', 'tap', 'Enter', 'Space']
const history = new WeakMap()
export function watch(p) {
  const reads = []
  history.set(p, reads)
  p.on('request', (r) => {
    const path = new URL(r.url()).pathname
    if (/\/(models|permission-profiles|account|limits|rate-limits|settings)$/.test(path))
      reads.push([r.method(), path])
  })
}
export async function quota(p, kind, key, dialog, writes) {
  if (kind !== '额度') return
  const id = ['W20-042', 'W20-043', 'W20-044', 'W20-045'][methods.indexOf(key)]
  check(
    id,
    [
      await dialog.isVisible(),
      await button(dialog, '关闭额度详情').isEnabled(),
      await dialog.locator('input,select,textarea').count(),
      history.get(p),
      writes,
    ],
    [true, true, 0, [], []],
  )
}
export async function model(p, kind, key, dialog, writes) {
  const id = {
    模型: ['W20-030', 'W20-031', 'W20-032', 'W20-033'],
    推理: ['W20-034', 'W20-035', 'W20-036', 'W20-037'],
    权限: ['W20-038', 'W20-039', 'W20-040', 'W20-041'],
  }[kind][methods.indexOf(key)]
  const forward = 'W20-213',
    reverse = 'W20-214'
  const base = '/api/v2/targets/east/threads/shared/'
  const current = dialog.locator('select').first()
  const first = button(dialog, '关闭模型与权限设置'),
    last = button(dialog, '关闭')
  await dialog.locator('option[value=fixture-narrow]').waitFor({ state: 'attached' })
  check(
    id,
    [
      await dialog.isVisible(),
      await current.inputValue(),
      await dialog.locator('select').last().inputValue(),
      history.get(p).splice(0).sort(),
      writes,
    ],
    [
      true,
      'fixture-model',
      'fixture-profile',
      [
        ['GET', base + 'models'],
        ['GET', base + 'permission-profiles'],
      ],
      [],
    ],
  )
  if (kind === '模型' && key === 'click') {
    await last.press('Tab')
    check(forward, [await focused(first), await dialog.isVisible(), writes], [true, true, []])
    await first.press('Shift+Tab')
    check(reverse, [await focused(last), await dialog.isVisible(), writes], [true, true, []])
  }
  await current.selectOption('fixture-next')
}
export async function close(p, kind, key, trigger, dialog, writes) {
  const ids = {
    模型: ['W20-215', 'W20-216', 'W20-217', 'W20-218'],
    推理: ['W20-219', 'W20-220', 'W20-221', 'W20-222'],
    权限: ['W20-038', 'W20-039', 'W20-040', 'W20-041'],
    额度: ['W20-042', 'W20-043', 'W20-044', 'W20-045'],
  }
  const id = ids[kind][methods.indexOf(key)]
  check(
    id,
    [
      await focused(trigger),
      await dialog.count(),
      await button(p, '模型与权限：fixture-model').count(),
      history.get(p),
      writes,
    ],
    [true, 0, 1, [], []],
  )
}
