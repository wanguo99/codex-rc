// Hold one genuine same-origin account response after the paired service replies.
// An optional deadline drives only the form's AbortSignal.timeout, leaving the
// transport, authentication checks, browser request counter and server intact.
import assert from 'node:assert/strict'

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
  await page.evaluate(
    ({ url, method, milliseconds, key }) => {
      const target = new URL(url)
      if (window[key] || target.origin !== location.origin || !target.pathname.startsWith('/api/v2/auth/'))
        throw new Error()
      const original = window.fetch
      const timeout = AbortSignal.timeout
      let controller
      const state = (window[key] = { count: 0, deadlines: 0, status: 0, aborted: false })
      if (milliseconds)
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
      window.fetch = async function (path, options) {
        if (new URL(path, location.href).href !== url || options?.method !== method)
          return original.call(this, path, options)
        state.count++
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
        if (milliseconds) AbortSignal.timeout = timeout
        delete window[key]
      }
    },
    { url, method, milliseconds, key },
  )
  try {
    await dispatch()
    await page.waitForFunction((key) => window[key]?.status, key)
    if (beforeRelease) await beforeRelease()
    const result = await page.evaluate(async (key) => {
      const state = window[key]
      state.release()
      await Promise.resolve()
      const { count, deadlines, status, aborted } = state
      return { count, deadlines, status, aborted }
    }, key)
    assert.equal(result.count, 1)
    assert.equal(result.deadlines, Number(!!milliseconds))
    assert.equal(result.aborted, !!milliseconds || unmounted)
    return result.status
  } finally {
    await page.evaluate((key) => window[key]?.restore(), key)
  }
}
