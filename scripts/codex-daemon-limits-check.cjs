// Run as the OS user who owns the existing Codex daemon. Only account and quota reads are sent.
const { spawn } = require('node:child_process')
const { randomBytes } = require('node:crypto')
const { existsSync } = require('node:fs')
const { createServer } = require('node:net')
const { homedir } = require('node:os')
const { join } = require('node:path')

if (typeof WebSocket !== 'function') {
  console.log(JSON.stringify({ diagnostic: 'node-22-required' }))
  process.exit(1)
}

const home = process.env.CODEX_HOME || join(homedir(), '.codex')
const managed = join(home, 'packages', 'app-server-daemon', 'current', 'bin', 'codex.exe')
const windows = process.platform === 'win32'
const useCmd = windows && !existsSync(managed)
const proxy = spawn(
  windows ? (useCmd ? 'cmd.exe' : managed) : 'codex',
  [...(useCmd ? ['/d', '/c', 'codex'] : []), 'app-server', 'proxy'],
  { stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true },
)

// This one-use loopback path lets Node's WebSocket client use the proxy's byte stream.
const ticket = randomBytes(24).toString('hex')
let accepted = false
const server = createServer((socket) => {
  let header = Buffer.alloc(0)
  socket.on('error', () => {})
  socket.on('data', function handshake(chunk) {
    header = Buffer.concat([header, chunk])
    const end = header.indexOf('\r\n')
    if (end < 0 && header.length <= 512) return
    if (accepted || end < 0 || header.subarray(0, end).toString() !== `GET /${ticket} HTTP/1.1`) {
      socket.destroy()
      return
    }
    accepted = true
    socket.off('data', handshake)
    server.close()
    proxy.stdin.write('GET / HTTP/1.1\r\n')
    proxy.stdin.write(header.subarray(end + 2))
    socket.pipe(proxy.stdin)
    proxy.stdout.pipe(socket)
  })
})

let ws
let finished = false
let stage = 'connect'
const deadline = setTimeout(() => done({ diagnostic: 'timeout', stage }), 20_000)
function done(result) {
  if (finished) return
  finished = true
  clearTimeout(deadline)
  console.log(JSON.stringify(result))
  function exit() {
    proxy.kill()
    process.exit(result.diagnostic ? 1 : 0)
  }
  if (ws?.readyState !== WebSocket.OPEN) return exit()
  ws.addEventListener('close', exit, { once: true })
  ws.close()
  setTimeout(exit, 700)
}

function rpcCode(message) {
  const code = message?.error?.code
  return Number.isInteger(code) ? code : null
}

function summarize(accountReply, limitReply) {
  const account = accountReply.result
  const result = limitReply.result
  const groups = Object.values(result?.rateLimitsByLimitId || {})
  if (!groups.length && result?.rateLimits) groups.push(result.rateLimits)
  const windows = groups
    .flatMap((group) => [group?.primary, group?.secondary])
    .filter((window) => Number.isFinite(window?.usedPercent)).length
  const error = limitReply.error
  const message = typeof error?.message === 'string' ? error.message : ''
  let limits = windows ? 'ok' : 'no-windows'
  if (error) {
    if (/authentication required/i.test(message)) limits = 'account-auth-required'
    else if (/no snapshots/i.test(message)) limits = 'no-snapshots'
    else if (/\b(401|403)\b/.test(message)) limits = 'upstream-auth'
    else if (/failed to fetch/i.test(message)) limits = 'upstream-fetch-failed'
    else limits = 'rpc-error'
  }
  const type = account?.account?.type
  return {
    account: !type ? 'none' : ['chatgpt', 'apiKey'].includes(type) ? type : 'other',
    requiresOpenaiAuth: typeof account?.requiresOpenaiAuth === 'boolean' ? account.requiresOpenaiAuth : null,
    accountCode: rpcCode(accountReply),
    limits,
    windows,
    limitCode: rpcCode(limitReply),
  }
}

for (const event of ['error', 'exit']) proxy.on(event, () => done({ diagnostic: 'proxy-' + event }))
proxy.stdin.on('error', () => done({ diagnostic: 'proxy-input' }))
server.on('error', () => done({ diagnostic: 'loopback' }))
server.listen(0, '127.0.0.1', () => {
  ws = new WebSocket(`ws://127.0.0.1:${server.address().port}/${ticket}`)
  const send = (id, method, params) => ws.send(JSON.stringify({ id, method, params }))
  let accountReply
  ws.addEventListener('open', () => {
    stage = 'initialize'
    send(1, 'initialize', { clientInfo: { name: 'codex-rc-limits-check', version: '1.0' } })
  })
  ws.addEventListener('error', () => done({ diagnostic: 'socket', stage }))
  ws.addEventListener('close', () => done({ diagnostic: 'socket-closed', stage }))
  ws.addEventListener('message', ({ data }) => {
    let reply
    try {
      reply = JSON.parse(data)
    } catch {
      return done({ diagnostic: 'invalid-response', stage })
    }
    if (reply?.id === 1 && stage === 'initialize') {
      if (reply.error) return done({ diagnostic: 'initialize', code: rpcCode(reply) })
      stage = 'account'
      send(undefined, 'initialized')
      send(2, 'account/read', { refreshToken: false })
    } else if (reply?.id === 2 && stage === 'account') {
      accountReply = reply
      stage = 'limits'
      send(3, 'account/rateLimits/read', {})
    } else if (reply?.id === 3 && stage === 'limits') {
      done(summarize(accountReply, reply))
    }
  })
})
