// Separate diagnosis after the original WebKit transport failed. Only the File passed to XHR.send
// may supply the body for this single allowlisted route.fetch. The service still owns the response.
import assert from 'node:assert/strict'
import { trace } from './upload_transport_trace.mjs'

export async function relayFile(request) {
  assert.equal(trace.attempted, 1)
  assert.equal(trace.permitted, 1)
  assert.equal(trace.dispatched, 1)
  assert.equal(trace.hasBuffer, false)
  assert.equal(trace.bufferBytes, null)
  assert.equal(trace.relayedBytes, null)
  const data = await request.frame().page().evaluate(
    async ({ name, type }) => {
      const file = window.sentFile
      if (
        !(file instanceof File) ||
        window.uploadEvents.length !== 1 ||
        file.name !== name ||
        file.type !== type ||
        file.size !== window.uploadEvents[0].size ||
        file.size < 1 ||
        file.size > 1024
      )
        throw new Error('wrong fixture file')
      const bytes = new Uint8Array(await file.arrayBuffer())
      if (bytes.byteLength !== file.size) throw new Error('incomplete fixture file')
      return Array.from(bytes)
    },
    { name: request.headers()['x-rc-file-name'], type: request.headers()['content-type'] },
  )
  const body = Buffer.from(data)
  trace.relayedBytes = body.byteLength
  return body
}
