import { check } from './check.mjs'

const focused = (el) => el.evaluate((node) => document.activeElement === node)
export async function navigate(key, next, dialog, selected) {
  const id = { ArrowUp: 'W24-033', ArrowDown: 'W24-034', Home: 'W24-035', End: 'W24-036' }[key]
  if (!id) return
  check(
    id,
    [
      await focused(selected),
      await selected.getAttribute('aria-selected'),
      await dialog.getByRole('tabpanel', { name: next, exact: true }).isVisible(),
    ],
    [true, 'true', true],
  )
}
export async function introduction(panel) {
  const id = 'W24-479'
  const text = await panel.locator('.tutorial-intro').innerText()
  check(
    id,
    [
      await panel.getByRole('tab', { name: 'Linux 平台', selected: true }).isVisible(),
      ['SSH', 'Linux', 'Windows', 'Tailscale', 'FRP'].every((s) => text.includes(s)),
    ],
    [true, true],
  )
}
export async function tutorial(panel, trigger, mobile) {
  const id = mobile ? 'W24-471' : 'W24-470'
  check(id, [await panel.isVisible(), await focused(trigger)], [false, true])
}
export async function cycle(panel, el, reverse) {
  const id = reverse ? 'W24-476' : 'W24-477'
  check(
    id,
    [await panel.getAttribute('aria-modal'), await focused(el), await el.evaluate((node) => node.tagName)],
    ['true', true, reverse ? 'A' : 'BUTTON'],
  )
}
export async function version(dialog, close, trigger, open) {
  const id = open ? 'W24-591' : 'W24-596'
  check(
    id,
    [
      await dialog.isVisible(),
      await focused(open ? close : trigger),
      await trigger.getAttribute('aria-expanded'),
    ],
    [open, true, String(open)],
  )
}
export async function mobile(dialog, el, reverse) {
  const id = reverse ? 'W24-599' : 'W24-600'
  check(
    id,
    [await dialog.getAttribute('aria-modal'), await focused(el), await el.evaluate((node) => node.tagName)],
    ['true', true, reverse ? 'A' : 'BUTTON'],
  )
}

export async function loadNotice(workbench) {
  // Web Push and Bark both enter the app with a short-lived #notice fragment.
  // The synthetic device has to resolve it anew before opening a loaded thread.
  for (const [id, suffix, token] of [
    ['W24-438', '?src=notice', 'w'],
    ['W24-439', '', 'b'],
  ]) {
    await workbench(async ({ page, origin, deviceFilter, commandWrites, lifecycleWrites }) => {
      const ticket = token.repeat(32),
        reads = []
      await page.route('**/api/v2/notifications/open/' + ticket, (route) => {
        const headers = route.request().headers()
        reads.push([
          route.request().method(),
          headers['x-rc-device'],
          headers['x-rc-notification-check'],
          new URL(page.url()).hash,
        ])
        return route.fulfill({ json: { target: 'east', thread: 'auxiliary-id' } })
      })
      await page.goto(origin + '/' + suffix + '#notice=' + ticket)
      const heading = page.locator('.chat-heading').getByText('辅助项目', { exact: true })
      await heading.waitFor()
      const url = new URL(page.url())
      check(
        id,
        [url.pathname, url.search, url.hash, reads],
        ['/', suffix, '', [['GET', 'fixture-device', undefined, '']]],
      )
      const loaded = 'W24-460'
      check(
        loaded,
        [await deviceFilter.inputValue(), await heading.isVisible(), commandWrites, lifecycleWrites],
        ['east', true, [], []],
      )
      await page.reload()
      await heading.waitFor()
      const once = 'W24-455'
      check(once, [reads.length, new URL(page.url()).hash, commandWrites, lifecycleWrites], [1, '', [], []])
    })
  }
}
