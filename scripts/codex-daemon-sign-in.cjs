// Run as the OS user who owns the existing Codex daemon. This opens a new
// client connection for sign-in and does not run any thread or lifecycle RPCs.
const net = require('node:net')
const { randomBytes } = require('node:crypto')
const { spawn } = require('node:child_process')
const win = process.platform === 'win32'
const proxy = spawn(
  win ? 'cmd.exe' : 'codex',
  win ? ['/d', '/c', 'codex', 'app-server', 'proxy'] : ['app-server', 'proxy'],
  { stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true },
)
// Node's WebSocket client needs a stream endpoint. Require a one-time path on
// the loopback listener and forward only the single accepted handshake.
const ticket = randomBytes(24).toString('hex')
const server = net.createServer((socket) => {
  let header = Buffer.alloc(0)
  socket.on('error', () => {})
  socket.on('data', function handshake(chunk) {
    header = Buffer.concat([header, chunk])
    const end = header.indexOf('\r\n')
    if (end < 0) {
      if (header.length > 512) socket.destroy()
      return
    }
    if (header.subarray(0, end).toString() !== 'GET /' + ticket + ' HTTP/1.1') return socket.destroy()
    socket.removeListener('data', handshake)
    server.close()
    proxy.stdin.write('GET / HTTP/1.1\r\n')
    proxy.stdin.write(header.subarray(end + 2))
    socket.pipe(proxy.stdin)
    proxy.stdout.pipe(socket)
  })
})
let ws,
  loginId,
  finishing = false
function send(id, method, params) {
  ws.send(JSON.stringify({ id, method, params }))
}
function finish(status) {
  if (finishing) return
  finishing = true
  clearTimeout(deadline)
  console.log(status)
  function exit() {
    proxy.stdin.end()
    proxy.kill()
    process.exit(status.startsWith('LOGIN_OK_') || status === 'ACCOUNT_ALREADY_PRESENT' ? 0 : 1)
  }
  if (ws?.readyState !== WebSocket.OPEN) return exit()
  ws.addEventListener('close', exit, { once: true })
  ws.close()
  setTimeout(exit, 1000)
}
function cancel() {
  if (!loginId || ws?.readyState !== WebSocket.OPEN) return finish('CANCELLED')
  send(5, 'account/login/cancel', { loginId })
  setTimeout(() => finish('CANCELLED'), 1000)
}
const deadline = setTimeout(cancel, 300000)
process.on('SIGINT', cancel)
proxy.on('error', () => finish('PROXY_START_FAILED'))
proxy.on('exit', () => finish('PROXY_EXITED'))
proxy.stdin.on('error', () => finish('PROXY_INPUT_FAILED'))
server.on('error', () => finish('LOOPBACK_FAILED'))
server.listen(0, '127.0.0.1', () => {
  ws = new WebSocket('ws://127.0.0.1:' + server.address().port + '/' + ticket)
  ws.addEventListener('open', () =>
    send(1, 'initialize', {
      clientInfo: { name: 'codex-rc-local-signin', version: '1.0' },
      capabilities: { experimentalApi: true, requiredHumanApproval: true },
    }),
  )
  ws.addEventListener('error', () => finish('SOCKET_FAILED'))
  ws.addEventListener('close', () => finish('SOCKET_CLOSED'))
  ws.addEventListener('message', ({ data }) => {
    const m = JSON.parse(data)
    if (m.error && Number.isInteger(m.id)) return finish('RPC_ERROR ' + m.id + ' ' + m.error.code)
    if (m.id === 1) {
      send(undefined, 'initialized')
      send(2, 'account/read', { refreshToken: false })
    } else if (m.id === 2) {
      if (m.result?.account) return finish('ACCOUNT_ALREADY_PRESENT')
      if (m.result?.requiresOpenaiAuth !== true) return finish('OPENAI_LOGIN_NOT_REQUIRED')
      send(3, 'accountSession/list', { refreshWorkspaceMetadata: false })
    } else if (m.id === 3) {
      if (m.result?.activeSessionId) return finish('MANAGED_ACCOUNT_ALREADY_PRESENT')
      send(4, 'account/login/start', { type: 'chatgpt' })
    } else if (m.id === 4) {
      loginId = m.result?.loginId
      if (!loginId || !m.result.authUrl) return finish('LOGIN_RESPONSE_INCOMPLETE')
      const url = URL.parse(m.result.authUrl)
      if (!url || !['https://auth.openai.com', 'https://chatgpt.com'].includes(url.origin)) return cancel()
      console.log('Open this URL on this Windows computer:')
      console.log(url.href)
    } else if (m.id === 5) {
      finish('CANCELLED')
    } else if (loginId && m.method === 'account/login/completed' && m.params?.loginId === loginId) {
      if (!m.params.success) return finish('LOGIN_FAILED')
      send(6, 'account/read', { refreshToken: false })
    } else if (m.id === 6) {
      finish(
        m.result?.userId && m.result?.workspaceRouting?.chatgptAccountId
          ? 'LOGIN_OK_ACCOUNT_VERIFIED'
          : 'LOGIN_OK_ACCOUNT_FIELDS_PENDING',
      )
    }
  })
})
