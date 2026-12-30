import assert from 'node:assert/strict'

// Run only inside the mock workspace. Observe the mounted ports, without
// changing the bundle or inferring a GET's purpose from its URL or timing.
export function observeUpload(hold) {
  function mountedPort(node) {
    if (!node) return
    if (node.props?.adapter?.readProjectDirectory) return node.props.adapter
    if (node.component) return mountedPort(node.component.subTree)
    if (node.suspense) return mountedPort(node.suspense.activeBranch)
    if (Array.isArray(node.children)) {
      for (const child of node.children) {
        const port = mountedPort(child)
        if (port) return port
      }
    }
  }
  const port = mountedPort(document.querySelector('#app')._vnode)
  if (!port) throw new Error('No mounted workspace adapter')
  const calls = []
  let order = 0
  const pending = Promise.withResolvers()
  // WebKit's intercepted XHR can omit postDataBuffer for a File. Record
  // the actual bytes handed to send() on every engine, in invocation order.
  const bodies = []
  const send = XMLHttpRequest.prototype.send
  XMLHttpRequest.prototype.send = function (body) {
    if (body instanceof File)
      bodies.push(body.arrayBuffer().then((data) => [body.name, Array.from(new Uint8Array(data))]))
    return send.call(this, body)
  }
  window.destination = { calls, bodies, release: pending.resolve }
  for (const name of ['readCommandControl', 'readProjectDirectory', 'uploadProjectFile']) {
    const invoke = port[name]
    if (typeof invoke !== 'function') throw new Error('Missing port ' + name)
    port[name] = async function (scope, ...args) {
      const call = { name, scope: [scope.target, scope.epoch, scope.threadId] }
      if (name !== 'readCommandControl') call.start = ++order
      calls.push(call)
      try {
        const reply = await invoke.call(this, scope, ...args)
        if (name === 'readCommandControl') call.cwd = reply.thread.cwd
        if (name === 'uploadProjectFile') call.receipt = [args[0].name, args[0].size, reply.name, reply.size]
        if (name === 'readProjectDirectory') {
          call.cwd = reply
          if (hold) {
            await pending.promise
            call.aborted = args[0].aborted
          }
        }
        return reply
      } catch (e) {
        call.error = e.message
        throw e
      } finally {
        if (name !== 'readCommandControl') call.end = ++order
      }
    }
  }
}

export function checkDestination(calls, wire, expected) {
  for (const call of calls) assert.deepEqual(call.scope, ['east', 'east-epoch', 'shared'])
  // Count every H086, including the independent command refreshes. One
  // refresh cannot replace the required directory read even with the same URL.
  assert.deepEqual(
    wire,
    calls.map((c) => (c.name === 'uploadProjectFile' ? 'POST ' + c.receipt[0] : 'GET')),
  )
  // Identical invocation order is possible even if a subsequent read or
  // upload starts before the previous port has delivered its result.
  const steps = calls.filter((c) => c.name !== 'readCommandControl')
  assert.deepEqual(
    steps.map(({ scope, ...call }) => call),
    expected.map((call, i) => ({ ...call, start: i * 2 + 1, end: i * 2 + 2 })),
  )
}
