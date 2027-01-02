// Stock mobile controls connected to a real backend and an echo-only SSH fixture.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

const { url, password, scenario, scope, saved, engine = 'chromium' } = await json(stdin)
const { origin, host, port } = new URL(url)
assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
assert.ok(url === origin && Number(port) >= 1024 && !['7002', '8001'].includes(port))
assert.ok(['chromium', 'firefox'].includes(engine))
const playwright = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const browser = await playwright[engine].launch(
  engine === 'firefox'
    ? { firefoxUserPrefs: { 'network.proxy.type': 0 } }
    : { args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] },
)
let stage = 'launch'
const terminal = 'wss://' + host + '/api/v2/terminal'
const appearance = url + '/api/v2/appearance'
const button = (parent, name) => parent.getByRole('button', { name, exact: true })
let blocked = false
let writes = 0

async function login(desktop = false) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    hasTouch: !desktop,
    viewport: desktop ? { width: 1280, height: 800 } : { width: 375, height: 812 },
  })
  await context.route('**/*', (route) => {
    const target = new URL(route.request().url())
    if (target.href === appearance && route.request().method() === 'PUT') writes++
    if (target.origin === origin && !/\/(messages|resume|project-files)$/.test(target.pathname))
      return route.continue()
    blocked = true
    return route.abort()
  })
  await context.routeWebSocket(
    (target) => target.href !== 'wss://' + host + '/api/v2/events' && (desktop || target.href !== terminal),
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const submit = page.locator('button[type=submit]')
  if (desktop) await submit.click()
  else await submit.tap()
  return page
}

function checkScope(request) {
  assert.deepEqual(Object.keys(request).sort(), ['epoch', 'pageId', 'targetId', 'threadId', 'type'])
  for (const field of ['targetId', 'threadId', 'epoch']) assert.equal(request[field], scope[field])
}

function dispatchPaste(pane, text) {
  return pane.evaluate((el, text) => {
    const clipboardData = new DataTransfer()
    clipboardData.setData('text/plain', text)
    const event = new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true })
    // Firefox can discard DataTransfer when constructing a synthetic paste.
    if (!event.clipboardData?.getData('text/plain'))
      Object.defineProperty(event, 'clipboardData', { value: clipboardData })
    if (event.clipboardData?.getData('text/plain') !== text) throw new Error('Invalid synthetic paste')
    el.dispatchEvent(event)
  }, text)
}

function clipboard(page, ...texts) {
  return page.evaluate((list) => {
    Object.defineProperty(navigator, 'clipboard', { value: { readText: async () => list.shift() } })
  }, texts)
}

async function checkPaste(page, pane, sent, received) {
  let view = saved
  const exchange = async (client, method, action, patch) => {
    const [response] = await Promise.all([
      client.waitForResponse((r) => r.url() === appearance && r.request().method() === method),
      action(),
    ])
    assert.equal(response.status(), 200)
    if (method === 'PUT') {
      const settings = { ...view.settings, ...patch }
      const { popupExceptions, ...submitted } = settings
      assert.deepEqual(response.request().postDataJSON(), { revision: view.revision, settings: submitted })
      view = { revision: view.revision + 1, settings }
    }
    assert.deepEqual(await response.json(), view)
    assert.equal(writes, view.revision - saved.revision)
  }
  const preview = pane.getByRole('dialog', { name: '确认粘贴' })
  const skip = preview.getByRole('checkbox', { name: '不再提示' })
  const systemPaste = async (text) => {
    await dispatchPaste(pane, text)
    if (view.settings.confirmSystemPaste) {
      await preview.waitFor()
      assert.equal(await preview.locator('pre').textContent(), text)
      assert.equal(await skip.isChecked(), false)
      assert.deepEqual(sent, [])
    } else {
      await received(text.replaceAll('\n', '\r'))
      assert.equal(await preview.count(), 0)
    }
  }
  const buttonPaste = async (text) => {
    await clipboard(page, text)
    await button(pane, '粘贴').tap()
    await received(text)
  }
  stage = 'cancel checked skip without input or write'
  await systemPaste('discard\ntext')
  await skip.check()
  assert.equal(writes, 0)
  await button(preview, '取消').tap()
  await preview.waitFor({ state: 'hidden' })
  assert.deepEqual(sent, [])
  assert.equal(writes, 0)
  stage = 'remember skip only on confirmed paste'
  await systemPaste('send\nonce')
  await skip.check()
  await exchange(page, 'PUT', () => button(preview, '原样发送').tap(), { confirmSystemPaste: false })
  await received('send\ronce')
  await buttonPaste('enter')
  await received('enter\x1b[201~\r')
  assert.deepEqual(sent.splice(0), ['\x1b[200~send\ronce\x1b[201~', '\x1b[200~enter\x1b[201~', '\r'])

  stage = 'independent desktop settings'
  const peer = await login(true)
  const panel = peer.getByRole('dialog', { name: '系统设置' })
  const prompt = panel.getByRole('switch', { name: '系统粘贴前提示' })
  const enter = panel.getByRole('switch', { name: '粘贴后自动回车' })
  const toggle = async (control, patch) => {
    await exchange(peer, 'GET', () => button(peer, '系统设置').click())
    await panel.getByRole('tab', { name: '终端', exact: true }).click()
    assert.equal(await prompt.isChecked(), view.settings.confirmSystemPaste)
    assert.equal(await enter.isChecked(), view.settings.terminalPasteEnter)
    await control.click()
    await exchange(peer, 'PUT', () => button(panel, '保存设置').click(), patch)
    await panel.getByRole('status').filter({ hasText: '已保存' }).waitFor()
    await button(panel, '关闭设置').click()
    await panel.waitFor({ state: 'hidden' })
  }
  const reload = async () => {
    await exchange(page, 'GET', () => page.reload())
    await button(page, 'SSH 终端').tap()
    await pane.getByText('paste-ready').first().waitFor()
  }
  stage = 'reload without either prompt or button Enter'
  await toggle(enter, { terminalPasteEnter: false })
  await reload()
  await systemPaste('direct\npaste')
  await buttonPaste('plain')
  assert.deepEqual(sent.splice(0), ['\x1b[200~direct\rpaste\x1b[201~', '\x1b[200~plain\x1b[201~'])
  stage = 'reload with prompt but no button Enter'
  await toggle(prompt, { confirmSystemPaste: true })
  await reload()
  await systemPaste('ask\nagain')
  await skip.check()
  await skip.uncheck()
  await button(preview, '原样发送').tap()
  await received('ask\ragain')
  await buttonPaste('literal')
  assert.deepEqual(sent.splice(0), ['\x1b[200~ask\ragain\x1b[201~', '\x1b[200~literal\x1b[201~'])
  assert.equal(writes, 3)

  stage = 'preference conflict cannot replay confirmed input'
  await systemPaste('stale\nonce')
  await skip.check()
  // Delay only this mobile PUT. The peer commits first and the service
  // decides the outcome of the original, unmodified request.
  let release
  const gate = new Promise((resolve) => {
    release = resolve
  })
  await page.route(appearance, async (route) => {
    if (route.request().method() === 'PUT') await gate
    return route.fallback()
  })
  const [pending] = await Promise.all([
    page.waitForRequest((r) => r.url() === appearance && r.method() === 'PUT'),
    button(preview, '原样发送').tap(),
  ])
  try {
    assert.equal(pending.postDataJSON().revision, view.revision)
    await received('stale\ronce')
    await toggle(prompt, { confirmSystemPaste: false })
    await toggle(enter, { terminalPasteEnter: true })
  } finally {
    release()
  }
  assert.equal((await pending.response()).status(), 409)
  await pane.getByRole('status').filter({ hasText: '其他设备已修改设置' }).waitFor()
  assert.equal(writes, 6)
  assert.deepEqual(sent, ['\x1b[200~stale\ronce\x1b[201~'])
  await peer.context().close()
}

try {
  stage = 'login'
  const page = await login()
  let echoed = Buffer.alloc(0)
  const received = async (part) => {
    for (let i = 0; i < 150 && !echoed.includes(part); ++i) await page.waitForTimeout(25)
    assert.ok(echoed.includes(part), stage)
  }
  const inspections = []
  const opened = []
  const ended = []
  const sent = []
  const sockets = []
  const replies = []
  page.on('websocket', (ws) => {
    if (ws.url() !== terminal) return
    sockets.push(ws)
    ws.on('framesent', ({ payload }) => {
      if (Buffer.isBuffer(payload)) sent.push(payload.toString())
      else {
        const control = JSON.parse(payload)
        if (control.type === 'inspect') inspections.push(control)
        if (control.type === 'open') opened.push(control.slot)
        if (control.type === 'end') ended.push(control.instance)
      }
    })
    ws.on('framereceived', ({ payload }) => {
      if (Buffer.isBuffer(payload)) echoed = Buffer.concat([echoed, payload])
      else if (scenario === 'replacement') replies.push(JSON.parse(payload))
    })
  })
  stage = 'history'
  await page.locator('.thread-row').filter({ hasText: 'History fixture' }).first().tap()
  if (scenario === 'inspect') {
    stage = 'inspect without an emulator'
    await page.getByRole('button', { name: '当前会话更多操作', exact: true }).tap()
    const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
    const summary = menu.getByRole('region', { name: '常用操作', exact: true }).locator('.terminal-summary')
    await summary.filter({ hasText: /运行中/ }).waitFor()
    assert.deepEqual(inspections, [])
    await summary.tap()
    await summary.filter({ hasText: /前台空闲/ }).waitFor()
    assert.equal(inspections.length, 1)
    checkScope(inspections[0])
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
    if (scenario === 'paste') {
      await checkPaste(page, pane, sent, received)
      assert.deepEqual(opened, [0, 0, 0])
    } else if (scenario === 'replacement') {
      stage = 'attached SSH probe timeout'
      await tap('终端 1 管理')
      const summary = pane.locator('.inventory summary')
      const rows = pane.locator('.inventory-rows')
      await summary.filter({ hasText: '终端 1 · 前台空闲' }).waitFor()
      await summary.tap()
      const previous = await rows.innerText()
      assert.match(previous, /上次确认/)
      const failed = summary.filter({ hasText: '状态未知，已保留上次记录。' })
      await tap('刷新终端状态')
      await pane.getByRole('button', { name: '刷新终端状态', disabled: true }).waitFor()
      await failed.waitFor()
      assert.deepEqual(replies.at(-1), { type: 'inventory', slots: null })
      assert.equal(await rows.innerText(), previous)
      assert.ok(!sockets[0].isClosed())
      stage = 'replaced slot closes original bridge'
      const closed = sockets[0].waitForEvent('close')
      await tap('刷新终端状态')
      const replace = button(pane, '接入新实例 1')
      await replace.waitFor()
      await closed
      await pane.getByText('已断开', { exact: true }).waitFor()
      assert.ok(await button(pane, '粘贴').isDisabled())
      await dispatchPaste(pane, 'ignored')
      assert.equal(await button(pane, '接回终端').count(), 0)
      const original = replies.find((frame) => frame.type === 'status').slots[0]
      const fresh = replies.at(-1).slots[0]
      assert.equal(original.instance, 'a'.repeat(32))
      assert.equal(fresh.instance, 'b'.repeat(32))
      assert.equal(original.slot, fresh.slot)
      assert.ok(fresh.confirmedAt > original.confirmedAt)
      assert.deepEqual(inspections, [{ type: 'inspect' }, { type: 'inspect' }])
      assert.equal(sockets.length, 1)
      stage = 'disconnected pane only inspects'
      const replacement = await rows.innerText()
      assert.match(replacement, /终端 1 · 运行中/)
      await tap('刷新终端状态')
      await failed.waitFor()
      assert.equal(await rows.innerText(), replacement)
      assert.deepEqual(replies.at(-1), { type: 'error', code: 'probe' })
      stage = 'disconnected pane recheck'
      await tap('刷新终端状态')
      await pane.getByRole('button', { name: '刷新终端状态', disabled: false }).waitFor()
      await summary.filter({ hasText: '终端 1 · 运行中' }).waitFor()
      await replace.waitFor()
      assert.equal(replies.at(-1).type, 'inventory')
      assert.equal(replies.at(-1).slots[0].instance, fresh.instance)
      assert.equal(sockets.length, 3)
      assert.equal(inspections.length, 4)
      inspections.slice(2).forEach(checkScope)
      assert.deepEqual(opened, [0])
      assert.deepEqual(ended, [])
      assert.deepEqual(sent, [])
    } else if (scenario === 'panes') {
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
        await dispatchPaste(pane, 'a\nb')
        await tap(choice)
      }
      await received('a\rb')
      stage = 'button paste'
      await clipboard(page, 'plain', 'tail\n')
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
  await page.context().close()
} catch (error) {
  console.error('terminal browser failed at', stage, error.name)
  process.exitCode = 1
} finally {
  await browser.close()
}
