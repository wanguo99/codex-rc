// The background refresh reads the same control URL as a send. Change the
// fixture only while the composer is submitting its first message.
export async function onNextMessagePreflight(page, handle) {
  const control = '**/targets/east/threads/shared/control'
  const sending = page.locator('button.send[aria-busy=true]')
  let handled = false
  async function intercept(route) {
    if (route.request().method() !== 'GET' || !(await sending.count()) || handled) return route.fallback()
    handled = true
    await page.unroute(control, intercept)
    return handle(route)
  }
  await page.route(control, intercept)
}
