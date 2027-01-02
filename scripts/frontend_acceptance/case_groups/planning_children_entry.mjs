import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const focused = (el) => el.evaluate((e) => e === document.activeElement)
const input = (p) => p.getByLabel('会话消息输入', { exact: true })
const text = '子智能体面板不应改写的输入'
const underlay = (p) => p.locator('.session-menu-scrim').count()
const chat = (p) => p.locator('.chat-heading h2').innerText()
const dialogName = '子智能体'
export async function draft(p) {
  await input(p).fill(text)
}
export async function opened(p, section, group, mobile, panel, reads, writes) {
  if (section !== 'children') return
  const id = (
      mobile ? { 常用操作: 'W19-015', 全部操作: 'W19-516' } : { 常用操作: 'W19-012', 全部操作: 'W19-513' }
    )[group],
    alone = 'W19-633',
    scope = 'W19-045'
  check(
    id,
    [reads, await panel.getByText(/暂无子智能体/).isVisible(), await underlay(p), writes],
    [['children'], true, 0, []],
  )
  check(
    alone,
    [
      await p.getByRole('dialog').count(),
      await underlay(p),
      await panel.getByRole('button', { name: /返回工作计划|返回会话管理/ }).count(),
    ],
    [1, 0, 0],
  )
  check(
    scope,
    [
      await panel.locator('.task-title h2').innerText(),
      await panel.locator('.task-title p').innerText(),
      await button(panel, '刷新').isEnabled(),
      reads,
    ],
    [dialogName, '项目 A', true, ['children']],
  )
}
export async function closed(p, section, trigger, writes) {
  if (section !== 'children') return
  const id = 'W19-058'
  check(
    id,
    [
      await p.getByRole('dialog').count(),
      await underlay(p),
      await chat(p),
      await focused(trigger),
      await input(p).inputValue(),
      writes,
    ],
    [0, 0, '项目 A', true, text, []],
  )
}
export async function keyboard(p, group, key, section, panel, reads, writes, life) {
  if (section !== 'children') return
  const id = {
    全部操作: { Enter: 'W19-681', Space: 'W19-684' },
    常用操作: { Enter: 'W19-687', Space: 'W19-690' },
  }[group][key]
  check(
    id,
    [
      await p.evaluate(() => window.activation),
      reads,
      await panel.getByText(/暂无子智能体/).isVisible(),
      await underlay(p),
      writes,
      life,
    ],
    [
      [
        ['keydown', key, true],
        ['click', 0, true],
      ],
      [['GET', '?section=children']],
      true,
      0,
      [],
      [],
    ],
  )
}
export async function dialog(p, name, panel, reads) {
  if (name !== dialogName) return
  const id = 'W19-061'
  check(
    id,
    [
      await panel.getAttribute('aria-modal'),
      await panel.evaluate((e) => e.contains(document.activeElement)),
      await p.locator('.chat[inert]').count(),
      reads,
    ],
    ['true', true, 1, ['children']],
  )
}
export async function cycle(name, controls, reverse) {
  const id = name === dialogName ? (reverse ? 'W19-065' : 'W19-064') : reverse ? 'W19-063' : 'W19-062'
  check(
    id,
    [
      (await controls.count()) > 1,
      await focused(reverse ? controls.last() : controls.first()),
      await focused(reverse ? controls.first() : controls.last()),
    ],
    [true, true, false],
  )
}
export async function escape(p, name, panel) {
  const id = name === dialogName ? 'W19-067' : 'W19-066'
  check(
    id,
    [await panel.count(), await focused(button(p, '当前会话更多操作')), await underlay(p), await chat(p)],
    [0, true, 0, '项目 A'],
  )
}
export async function guard(p, name, panel) {
  const id = name === dialogName ? 'W19-069' : 'W19-068'
  const scrim = p.locator('.modal-scrim').filter({ has: panel })
  for (const variant of ['secondary', 'inside', 'different', 'cancel']) {
    const primary = { pointerId: 42, isPrimary: true, button: 0 }
    await (variant === 'inside' ? panel : scrim).dispatchEvent('pointerdown', {
      ...primary,
      isPrimary: variant !== 'secondary',
    })
    if (variant === 'cancel') await scrim.dispatchEvent('pointercancel', primary)
    await scrim.dispatchEvent('pointerup', { ...primary, pointerId: variant === 'different' ? 13 : 42 })
    await scrim.dispatchEvent('click')
    check(id, [await panel.isVisible(), await p.locator('.chat[inert]').count()], [true, 1])
  }
}
export async function overlay(p, name, panel) {
  const id = name === dialogName ? 'W19-069' : 'W19-068'
  check(id, [await panel.count(), await underlay(p), await chat(p)], [0, 0, '项目 A'])
}
export async function drag(p, name, panel, cancel) {
  const id = cancel ? 'W19-072' : 'W19-073'
  check(
    id,
    [
      await panel.isVisible(),
      await panel.locator('.task-title h2').innerText(),
      await panel.locator('.task-title p').innerText(),
      await chat(p),
    ],
    [true, name, '项目 A', '项目 A'],
  )
}
export async function dismissed(p, name, panel) {
  if (name !== dialogName) return
  const id = 'W19-071',
    outer = 'W19-633'
  check(id, [await panel.count(), await underlay(p), await chat(p)], [0, 0, '项目 A'])
  check(outer, [await p.locator('[data-swipe=task]').count(), await p.getByRole('dialog').count()], [0, 0])
}
export async function touch(p, name, trigger, writes, life) {
  if (name !== dialogName) return
  const id = 'W19-484'
  check(
    id,
    [await p.getByRole('dialog').count(), await focused(trigger), await chat(p), writes, life],
    [0, true, '项目 A', [], []],
  )
}
