// Hold one genuine same-origin account response after the paired service replies.
// An optional deadline drives only the form's AbortSignal.timeout, leaving the
// transport, authentication checks, browser request counter and server intact.
import assert from 'node:assert/strict'
import { recordAccountDeadline } from './registry_fixture.mjs'

export async function holdAccount(
  page,
  url,
  method,
  milliseconds,
  dispatch,
  beforeRelease,
  unmounted = false,
) {
  const key = '__pairAccountReply'
  const natural = !!milliseconds && process.env.RC_FE13_ACCOUNT_WALL_CLOCK === '1'
  await page.evaluate(
    ({ url, method, milliseconds, key, natural }) => {
      const target = new URL(url)
      if (window[key] || target.origin !== location.origin || !target.pathname.startsWith('/api/v2/auth/'))
        throw new Error()
      const original = window.fetch
      const timeout = AbortSignal.timeout
      let controller
      const state = (window[key] = { count: 0, deadlines: 0, status: 0, aborted: false })
      if (milliseconds && !natural)
        AbortSignal.timeout = (duration) => {
          if (duration !== milliseconds) return timeout.call(AbortSignal, duration)
          state.deadlines++
          controller = new AbortController()
          return controller.signal
        }
      const held = new Promise((done) => {
        state.release = () => {
          if (controller) controller.abort()
          done()
        }
      })
      const armed = performance.now()
      state.held = held
      window.fetch = async function (path, options) {
        if (new URL(path, location.href).href !== url || options?.method !== method)
          return original.call(this, path, options)
        state.count++
        if (natural) {
          // Observe the form signal. Never advance or replace its native clock.
          const signal = options.signal
          signal.addEventListener(
            'abort',
            () => {
              state.elapsed = Math.floor(performance.now() - armed)
              state.expired = signal.reason?.name === 'TimeoutError' && !!state.status
              state.release()
            },
            { once: true },
          )
        }
        const response = await original.call(this, path, options)
        state.status = response.status
        await held
        state.aborted = !!options.signal?.aborted
        if (state.aborted) throw options.signal.reason
        return response
      }
      state.restore = () => {
        state.release()
        window.fetch = original
        if (milliseconds && !natural) AbortSignal.timeout = timeout
        delete window[key]
      }
    },
    { url, method, milliseconds, key, natural },
  )
  try {
    await dispatch()
    await page.waitForFunction((key) => window[key]?.status, key)
    if (beforeRelease) await beforeRelease()
    if (natural) {
      const elapsed = await page.evaluate(async (key) => {
        const state = window[key]
        await state.held
        return state.expired ? state.elapsed : 0
      }, key)
      assert.ok(elapsed >= milliseconds)
      recordAccountDeadline(milliseconds, elapsed)
    }
    const result = await page.evaluate(async (key) => {
      const state = window[key]
      state.release()
      await Promise.resolve()
      const { count, deadlines, status, aborted } = state
      return { count, deadlines, status, aborted }
    }, key)
    assert.equal(result.count, 1)
    assert.equal(result.deadlines, Number(!!milliseconds && !natural))
    assert.equal(result.aborted, !!milliseconds || unmounted)
    return result.status
  } finally {
    await page.evaluate((key) => window[key]?.restore(), key)
  }
}
