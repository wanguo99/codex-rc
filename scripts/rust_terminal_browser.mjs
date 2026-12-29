// Stock mobile controls connected to a real backend and an echo-only SSH fixture.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

const { url, password } = await json(stdin)
const { origin, host, port } = new URL(url)
assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
assert.ok(url === origin && Number(port) >= 1024 && !['7002', '8001'].includes(port))
const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
let stage = 'launch'
try {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: true,
    viewport: { width: 375, height: 812 },
  })
  let blocked = false
  await context.route('**/*', (route) => {
    const target = new URL(route.request().url())
    if (target.origin === origin && !/\/(messages|resume|project-files)$/.test(target.pathname))
      return route.continue()
    blocked = true
    return route.abort()
  })
  const terminal = 'wss://' + host + '/api/v2/terminal'
  await context.routeWebSocket(
    (target) => !['wss://' + host + '/api/v2/events', terminal].includes(target.href),
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  let echoed = Buffer.alloc(0)
  const received = async (part) => {
    for (let i = 0; i < 150 && !echoed.includes(part); ++i) await page.waitForTimeout(25)
    assert.ok(echoed.includes(part), stage)
  }
  page.on('websocket', (ws) => {
    if (ws.url() === terminal)
      ws.on('framereceived', ({ payload }) => {
        if (Buffer.isBuffer(payload)) echoed = Buffer.concat([echoed, payload])
      })
  })
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').tap()
  stage = 'history'
  await page.locator('.thread-row').filter({ hasText: 'History fixture' }).first().tap()
  stage = 'open terminal'
  await page.getByRole('button', { name: 'SSH 终端', exact: true }).tap()
  const pane = page.getByRole('region', { name: 'SSH 终端' })
  const tap = async (...names) => {
    for (const name of names) await pane.getByRole('button', { name, exact: true }).tap()
  }
  stage = 'prompt'
  await pane.getByText('paste-ready', { exact: false }).first().waitFor()
  stage = 'keyboard'
  await tap('Esc', 'Tab', '↑', '命令键盘', 'Ctrl', 'c', '更多按键', 'Alt', 'a', '系统键盘')
  await received('\x1ba')
  stage = 'composition'
  await pane.getByLabel('终端输入', { exact: true }).evaluate((el) => {
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    el.value = 'pin'
    el.dispatchEvent(new InputEvent('input', { isComposing: true, bubbles: true }))
    el.value = '拼'
    el.dispatchEvent(new CompositionEvent('compositionend', { data: '拼', bubbles: true }))
    el.dispatchEvent(new InputEvent('input', { inputType: 'insertFromComposition', bubbles: true }))
    el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
    el.dispatchEvent(new InputEvent('beforeinput', { inputType: 'insertParagraph', cancelable: true }))
  })
  await received('拼')
  stage = 'system paste'
  for (const choice of ['取消', '原样发送']) {
    await pane.evaluate((el) => {
      const event = new Event('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'clipboardData', { value: { getData: () => 'a\nb' } })
      el.dispatchEvent(event)
    })
    await tap(choice)
  }
  await received('a\rb')
  stage = 'button paste'
  await page.evaluate(() => {
    const list = ['plain', 'tail\n']
    Object.defineProperty(navigator, 'clipboard', { value: { readText: async () => list.shift() } })
  })
  await tap('粘贴')
  await received('plain')
  await tap('粘贴')
  await received('tail')
  stage = 'explicit resume text'
  assert.ok(!echoed.includes('codex resume'))
  await tap('恢复会话')
  await received('codex resume --remote')
  assert.ok(!blocked)
  await context.close()
} catch (error) {
  console.error('terminal browser failed at', stage, error.name)
  process.exitCode = 1
} finally {
  await browser.close()
}
