import { check } from './check.mjs'

const front = (p) => p.locator('.interaction-dock')
const focused = (locator) => locator.evaluate((el) => document.activeElement === el)
const stack = (p) => p.locator('.interaction-window-stack')
const origin = new WeakMap()

export async function enter(p) {
  await p.evaluate(() => {
    const record = (event, method) => {
      const item = event.target.closest('.interaction-stack-preview')
      if (!event.isTrusted || !item) return
      window.frontAction = [
        method,
        [...document.querySelectorAll('.interaction-stack-preview')].indexOf(item),
      ]
    }
    document.addEventListener(
      'click',
      (event) => {
        if (event.detail > 0) record(event, 'click')
      },
      true,
    )
    document.addEventListener(
      'keydown',
      (event) => {
        if (['Enter', ' '].includes(event.key)) record(event, event.key === ' ' ? 'Space' : event.key)
      },
      true,
    )
  })
}

export async function start(p) {
  origin.set(p, await p.evaluate(() => [document.activeElement.id, window.scrollY]))
}
export async function moved(p, pos, how) {
  const ids = pos === 0 ? ['W18-555', 'W18-556', 'W18-557'] : ['W18-558', 'W18-559', 'W18-560']
  const state = [
    await p.evaluate(() => window.frontAction),
    await focused(front(p)),
    await front(p).locator('.interaction-banner-copy small').textContent(),
    await p.evaluate(() => window.sends),
  ]
  check(ids[['click', 'Enter', 'Space'].indexOf(how)], state, [
    [how, pos],
    true,
    pos === 0 ? '请回答B' : '请回答C',
    [],
  ])
  origin.get(p).push(state[1])
}

export async function restored(p) {
  const active = await focused(front(p))
  const text = await front(p).locator('.interaction-banner-copy small').textContent()
  origin.get(p).push(active)
  check('W18-563', [active, text, await p.evaluate(() => window.sends)], [true, '请回答A', []])
  // Historical W18-564 captured BODY. The reviewed replacement requires panel
  // focus in both the Vue mount and the isolated built workspace after Escape.
  check(
    'W18-564',
    [active, text, await p.evaluate(() => document.activeElement === document.body)],
    [true, '请回答A', false],
  )
}

export async function returned(p) {
  const [id, y, selected, afterEscape] = origin.get(p)
  const state = await p.evaluate(() => [document.activeElement.id, window.scrollY, window.sends])
  check('W18-561', [id, state], ['origin', ['origin', y, []]])
  check('W18-562', [selected, afterEscape, state], [true, true, ['origin', y, []]])
  origin.delete(p)
}

export async function bundled(p, writes) {
  check(
    'W18-564',
    [
      await focused(front(p)),
      await front(p).locator('.interaction-banner-copy small').textContent(),
      writes.length,
    ],
    [true, '请回答alpha', 0],
  )
}
export async function desktop(p, sessionRow, writes) {
  check(
    'W18-571',
    [await stack(p).count(), await sessionRow('项目 A').locator('.red-dot.big').isVisible(), writes.length],
    [0, true, 0],
  )
}
export async function handheld(p, before, writes) {
  check(
    'W18-572',
    [await stack(p).count(), await p.locator('.workspace').getAttribute('class'), writes.length],
    [0, before, 0],
  )
}
