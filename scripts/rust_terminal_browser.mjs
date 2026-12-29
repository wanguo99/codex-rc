// Stock mobile controls connected to a real backend and an echo-only SSH fixture.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

const { url, password, persistent, inspect } = await json(stdin)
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
  const inspections = []
  const opened = []
  const ended = []
  const sent = []
  page.on('websocket', (ws) => {
    if (ws.url() === terminal)
      ws.on('framesent', ({ payload }) => {
        if (Buffer.isBuffer(payload)) sent.push(payload.toString())
        else {
          const control = JSON.parse(payload)
          if (control.type === 'inspect') inspections.push(control)
          if (control.type === 'open') opened.push(control.slot)
          if (control.type === 'end') ended.push(control.instance)
        }
      })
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
  if (inspect) {
    stage = 'inspect without an emulator'
    await page.getByRole('button', { name: '当前会话更多操作', exact: true }).tap()
    const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
    const summary = menu.getByRole('region', { name: '常用操作', exact: true }).locator('.terminal-summary')
    await summary.filter({ hasText: /运行中/ }).waitFor()
    assert.deepEqual(inspections, [])
    await summary.tap()
    await summary.filter({ hasText: /前台空闲/ }).waitFor()
    assert.equal(inspections.length, 1)
    assert.deepEqual(Object.keys(inspections[0]).sort(), ['epoch', 'pageId', 'targetId', 'threadId', 'type'])
    for (const field of ['targetId', 'threadId', 'epoch']) assert.equal(inspections[0][field], inspect[field])
    assert.deepEqual(opened, [])
    assert.deepEqual(sent, [])
    assert.equal(await page.getByRole('region', { name: 'SSH 终端' }).count(), 0)
    assert.equal(
      await page.evaluate(() =>
        performance.getEntriesByType('resource').some((item) => item.name.includes('SshTerminal')),
      ),
      false,
    )
  } else {
    stage = 'open terminal'
    await page.getByRole('button', { name: 'SSH 终端', exact: true }).tap()
    const pane = page.getByRole('region', { name: 'SSH 终端' })
    const tap = async (...names) => {
      for (const name of names) await pane.getByRole('button', { name, exact: true }).tap()
    }
    stage = 'prompt'
    await pane.getByText('paste-ready', { exact: false }).first().waitFor()
    if (persistent) {
      stage = 'multi-pane switch'
      await tap('终端 1 管理')
      await pane.getByText('已接回持久终端').waitFor()
      await pane.getByRole('button', { name: '终端 3', pressed: false }).waitFor()
      stage = 'attached inventory'
      await tap('刷新终端状态')
      await pane.getByRole('button', { name: '刷新终端状态', disabled: false }).waitFor()
      assert.deepEqual(inspections, [{ type: 'inspect' }])
      await tap('添加终端')
      await tap('终端 2 管理')
      await pane.getByRole('button', { name: '终端 2', pressed: true }).waitFor()
      await tap('终端 1')
      await tap('收起终端')
      await pane.waitFor({ state: 'hidden' })
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).tap()
      await tap('终端 1 管理')
      await pane.getByText('已接回持久终端').waitFor()
      stage = 'confirm exact end'
      page.once('dialog', (dialog) => dialog.dismiss())
      await tap('断开终端')
      assert.deepEqual(ended, [])
      page.once('dialog', (dialog) => dialog.accept())
      await tap('断开终端')
      await pane.waitFor({ state: 'hidden' })
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).tap()
      await tap('终端 2 管理')
      await pane.getByRole('button', { name: '终端 2', pressed: true }).waitFor()
      assert.deepEqual(opened, [0, 2])
      assert.deepEqual(ended, ['a'.repeat(32)])
    } else {
      const native = pane.getByLabel('终端输入', { exact: true })
      const focus = async (active) => {
        assert.deepEqual(await native.evaluate((el) => [document.activeElement === el, el.value]), [
          active,
          '',
        ])
      }
      const frames = async (...expected) => {
        await received(expected.join(''))
        assert.deepEqual(sent.splice(0), expected)
      }
      const edit = async (kind) =>
        assert.ok(
          await native.evaluate(
            (el, inputType) =>
              !el.dispatchEvent(
                new InputEvent('beforeinput', { inputType, bubbles: true, cancelable: true }),
              ),
            kind,
          ),
        )
      stage = 'read keys'
      for (const name of ['Esc', 'Tab', '↑', '↓', '回车']) {
        await tap(name)
        await focus(false)
      }
      await frames('\x1b', '\t', '\x1b[A', '\x1b[B', '\r')
      stage = 'command keys'
      await tap('命令键盘', '大写', 'G', 'i', 't', '空格', '-', '/', '.', '退格', '回车', '回车')
      await focus(false)
      await tap('123', '1', '|', 'ABC', 'Ctrl', 'c', '更多按键', 'Alt', 'a')
      await frames('G', 'i', 't', ' ', '-', '/', '.', '\x7f', '\r', '\r', '1', '|', '\x03', '\x1ba')
      await focus(false)
      stage = 'system navigation'
      await tap('系统键盘', '更多按键', 'Alt', 'Ctrl+C')
      await focus(true)
      for (const name of ['Home', 'End', '↑', '←', '↓', '→']) {
        await tap(name)
        await focus(true)
      }
      await frames('\x03', '\x1b[H', '\x1b[F', '\x1b[A', '\x1b[D', '\x1b[B', '\x1b[C')
      stage = 'system submit'
      await page.keyboard.type('x')
      await page.keyboard.press('Backspace')
      await edit('deleteContentForward')
      await focus(true)
      await native.evaluate((el) => {
        el.value = 'ok'
      })
      await page.keyboard.press('Enter')
      await focus(false)
      for (const kind of ['insertLineBreak', 'insertParagraph']) {
        await tap('系统键盘')
        await focus(true)
        await edit(kind)
        await focus(false)
      }
      await frames('x', '\x7f', '\x1b[3~', 'ok', '\r', '\r', '\r')
      await tap('系统键盘')
      await focus(true)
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
    }
  }
  assert.ok(!blocked)
  await context.close()
} catch (error) {
  console.error('terminal browser failed at', stage, error.name)
  process.exitCode = 1
} finally {
  await browser.close()
}
