// The workspace can be polling the same URLs before the button is clicked.
// Mark the first GET for each path at fetch time, before Playwright routes it.
export async function tagClickReads(button, paths) {
  const flag = 'x-fixture-click-read'
  await button.evaluate(
    (el, { paths, flag }) => {
      el.addEventListener(
        'click',
        () => {
          const pending = new Set(paths)
          const send = window.fetch
          window.fetch = (input, init) => {
            if (init?.method !== 'GET' || !pending.delete(new URL(input, location.href).pathname))
              return send.call(window, input, init)
            if (!pending.size) window.fetch = send
            const headers = new Headers(init.headers)
            headers.set(flag, '1')
            return send.call(window, input, { ...init, headers })
          }
        },
        { capture: true, once: true },
      )
    },
    { paths, flag },
  )
  return (request) => request.headers()[flag] === '1'
}
