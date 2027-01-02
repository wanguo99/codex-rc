// Only small counters cross the browser boundary. No headers, URLs, file values or error text.
export const trace = {
  attempted: 0,
  permitted: 0,
  dispatched: 0,
  hasBuffer: null,
  bufferBytes: null,
  relayedBytes: null,
  status: null,
  responseVerified: false,
}

export function measure(request) {
  trace.dispatched++
  const body = request.postDataBuffer()
  trace.hasBuffer = body !== null
  trace.bufferBytes = body?.byteLength ?? null
}

export async function sample(page) {
  return {
    ...trace,
    ...(await page.evaluate(() => {
      const rows = window.uploadEvents ?? []
      const events = rows.flatMap((e) => e.events)
      const count = (event) => events.filter((value) => value === event).length
      return {
        files: rows.length,
        fileBytes: rows.reduce((n, row) => n + row.size, 0),
        aborts: count('abort'),
        ends: count('loadend'),
        loads: count('load'),
        errors: count('error'),
        timeouts: count('timeout'),
      }
    })),
  }
}
