// One ephemeral browser context. route.fetch replaces all headers when given
// an override. Preserve origin, device and request metadata on the wire.
import { api } from './registry_fixture.mjs'
export async function expireSession(page, match, valid) {
  const state = { denied: 0, session: 0, attempts: 0 }
  const anonymous = async (route) =>
    route.fetch({
      headers: { ...(await route.request().allHeaders()), cookie: '' },
      maxRedirects: 0,
    })
  await page.route(api + 'auth/session', async (route) => {
    if (state.denied !== 401) return route.fallback()
    if (route.request().method() !== 'GET' || state.session) return route.abort()
    // The expired read must reach this page first. Avoid expiring unrelated
    // requests while that response is still in flight.
    await page.context().clearCookies()
    const identity = await anonymous(route)
    state.session = identity.status()
    await route.fulfill({ response: identity })
  })
  await page.route(
    (r) => match(r.href),
    async (route) => {
      if (++state.attempts !== 1 || !valid(route.request())) return route.abort()
      const reply = await anonymous(route)
      state.denied = reply.status()
      await route.fulfill({ response: reply })
    },
  )
  return state
}
