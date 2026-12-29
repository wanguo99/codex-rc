import assert from 'node:assert/strict'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'
const port = Number(process.argv[2])
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535)
const url = 'https://127.0.0.1:' + port
const b = await launchFixtureBrowser()
try {
  const c = await b.newContext({ ignoreHTTPSErrors: true, hasTouch: true })
  await c.addCookies([
    {
      name: '__Host-rc-login-6202',
      value: 'fixture-owner-cookie',
      url,
      secure: true,
      httpOnly: true,
      sameSite: 'Strict',
    },
  ])
  const p = await c.newPage()
  p.setDefaultTimeout(7000)
  const errors = []
  const historyReads = []
  p.on('pageerror', (e) => errors.push(e.name))
  p.on('response', (response) => {
    if (new URL(response.url()).pathname.endsWith('/transcript')) historyReads.push(response.status())
  })
  await p.goto(url)
  await p.getByText('Test', { exact: true }).first().click()
  const started = performance.now()
  await p.getByRole('button', { name: 'SSH 终端', exact: true }).click()
  const pane = p.getByRole('region', { name: 'SSH 终端' })
  await pane.locator('header button:enabled').filter({ hasText: '粘贴' }).waitFor()
  assert.equal(await pane.locator('header').getByText('已连接', { exact: true }).count(), 0)
  await pane.getByText('起始目录 /fixture', { exact: true }).waitFor()
  await pane.getByText('会话工作目录不存在', { exact: false }).first().waitFor()
  console.log(engine, 'terminal click to ready (ms)', Math.round(performance.now() - started))
  await pane.locator('textarea').focus()
  await p.keyboard.type('fixture-shell')
  await pane.getByText('fixture-shell', { exact: false }).first().waitFor()
  await p.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        readText: async () => 'paste-fixture',
        writeText: async (text) => {
          window.copied = text
        },
      },
    })
  })
  async function checkCopy(text) {
    assert.equal(await pane.getByRole('button', { name: '复制', exact: true }).count(), 0)
    await pane.locator('.xterm-helper-textarea').focus()
    await p.keyboard.press('Control+Shift+C')
    const area = pane.getByLabel('终端输出', { exact: true })
    await area.waitFor()
    assert.ok(await area.evaluate((el) => el.readOnly))
    assert.ok((await area.inputValue()).includes(text))
    await area.evaluate((el, value) => {
      el.focus()
      const start = el.value.indexOf(value)
      el.setSelectionRange(start, start + value.length)
    }, text)
    await pane.getByRole('button', { name: '复制选中' }).click()
    assert.equal(await p.evaluate(() => window.copied), text)
    await pane.getByRole('button', { name: '全选', exact: true }).click()
    await pane.getByRole('button', { name: '复制选中' }).click()
    assert.equal(await p.evaluate(() => window.copied), await area.inputValue())
    await pane.getByRole('button', { name: '返回终端' }).click()
    await area.waitFor({ state: 'detached' })
  }
  await checkCopy('fixture-shell')
  const line = pane.locator('.xterm-rows > div').filter({ hasText: 'fixture-shell' }).first()
  const box = await line.boundingBox()
  const rowY = box.y + box.height / 2
  await p.mouse.move(box.x + 1, rowY)
  await p.mouse.down()
  await p.mouse.move(box.x + box.width / 2, rowY, { steps: 5 })
  await p.mouse.up()
  await p.evaluate(() => (window.copied = ''))
  await p.evaluate(() => {
    window.addEventListener('contextmenu', (event) => (window.menuAllowed = !event.defaultPrevented), {
      once: true,
    })
  })
  await p.mouse.click(box.x + 10, rowY, { button: 'right' })
  assert.equal(await p.evaluate(() => window.menuAllowed), true)
  assert.equal(await p.evaluate(() => window.copied), '')
  assert.equal(
    await pane
      .locator('.xterm-helper-textarea')
      .evaluate((el) => el.value.slice(el.selectionStart, el.selectionEnd).trim()),
    'fixture-shell',
  )

  await p.keyboard.press('Control+Shift+C')
  assert.equal(await p.evaluate(() => window.copied.trim()), 'fixture-shell')
  await pane.getByLabel('收起终端').click()
  await pane.waitFor({ state: 'hidden' })
  assert.equal(await p.locator('.terminal-chip').count(), 0)
  // Opening a terminal must leave the independent read-only SSH history channel usable.
  await p.locator('.transcript').getByText('SSH fixture history', { exact: true }).waitFor()
  assert.ok(historyReads.includes(200), JSON.stringify(historyReads))
  assert.ok(
    historyReads.every((status) => status === 200),
    JSON.stringify(historyReads),
  )
  await p.getByRole('button', { name: 'SSH 终端', exact: true }).click()
  await pane.getByText('fixture-shell', { exact: false }).first().waitFor()
  await p.setViewportSize({ width: 375, height: 720 })
  await pane.locator('.native-input').waitFor({ state: 'attached' })
  await p.waitForFunction(
    () => document.querySelector('.ssh-terminal.compact .xterm-rows')?.getBoundingClientRect().width < 375,
  )
  const rows = pane.locator('.xterm-rows')
  const point = await rows.evaluate((root) => {
    const line = [...root.children].find((row) => row.textContent.includes('missing option'))
    const box = line.getBoundingClientRect()
    const x = box.left + box.height * 4.5
    const y = box.top + box.height / 2
    const target = document.elementFromPoint(x, y)
    return { x, y, hit: root.contains(target), select: getComputedStyle(target).userSelect }
  })
  assert.ok(point.hit)
  assert.equal(point.select, 'text')
  assert.equal(await pane.getByRole('button', { name: '复制', exact: true }).count(), 0)
  if (engine === 'chromium') {
    const cdp = await c.newCDPSession(p)
    await cdp.send('Input.dispatchTouchEvent', {
      type: 'touchStart',
      touchPoints: [{ x: point.x, y: point.y }],
    })
    await p.waitForTimeout(800)
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    await cdp.detach()
  } else {
    await p.evaluate(({ x, y }) => {
      const event = new Event('touchstart', { bubbles: true })
      Object.defineProperty(event, 'touches', { value: [{ clientX: x, clientY: y }] })
      document.elementFromPoint(x, y).dispatchEvent(event)
    }, point)
    await p.waitForTimeout(800)
  }
  assert.match(await p.evaluate(() => getSelection().toString()), /missing|option/)
  const copied = await rows.evaluate((root) => {
    const lines = [...root.children]
    const start = lines.find((row) => row.textContent.includes('usage:'))
    const end = lines.find((row) => row.textContent.includes('missing option'))
    const range = document.createRange()
    range.setStart(start, 0)
    range.setEnd(end, end.childNodes.length)
    const sel = getSelection()
    sel.removeAllRanges()
    sel.addRange(range)
    // Firefox supplies a separate DataTransfer on the event delivered to the terminal.
    const event = new ClipboardEvent('copy', {
      bubbles: true,
      cancelable: true,
      clipboardData: new DataTransfer(),
    })
    start.dispatchEvent(event)
    sel.removeAllRanges()
    return { handled: event.defaultPrevented, text: event.clipboardData?.getData('text/plain') }
  })
  assert.equal(copied.handled, true)
  assert.equal(copied.text, 'usage: ' + 'arg-'.repeat(25) + '\nerror: missing option')
  await pane.locator('.screen').tap()
  assert.equal(await pane.locator('.native-input:focus').count(), 0)
  const tap = (name) => pane.getByRole('button', { name, exact: true }).tap()
  await tap('命令键盘')
  for (const name of ['k', 'b', '-', '123', '1']) await tap(name)
  await pane.locator('.screen').getByText('kb-1', { exact: false }).first().waitFor()
  await tap('回车')
  assert.equal(await pane.locator('.native-input:focus').count(), 0)
  await tap('系统键盘')
  assert.equal(await pane.locator('.native-input:focus').count(), 1)
  await p.keyboard.insertText('中文')
  await pane.getByText('中文', { exact: false }).first().waitFor()
  await pane.getByRole('button', { name: '回车', exact: true }).tap()
  assert.equal(await pane.locator('.native-input:focus').count(), 0)
  await pane.getByRole('button', { name: '粘贴', exact: true }).tap()
  assert.equal(await pane.getByRole('dialog', { name: '确认粘贴' }).count(), 0)
  await pane.locator('.screen').getByText('paste-fixture', { exact: false }).first().waitFor()
  // The isolated SSH fixture only echoes bytes. It never runs the command.
  const clipboard = await p.evaluate(() => window.copied)
  await pane.getByRole('button', { name: '恢复会话', exact: true }).tap()
  await p.waitForFunction(() => {
    const output = document.querySelector('.ssh-terminal .xterm-rows')?.textContent
    return output?.includes('codex resume --remote') && output.includes('test-thread')
  })
  assert.equal(await p.evaluate(() => window.copied), clipboard)
  const result = await p.evaluate(async () => {
    const user = await (await fetch('/api/v2/auth/session')).json()
    return (await fetch('/api/v2/auth/logout', { method: 'POST', headers: { 'X-RC-Device': user.deviceId } }))
      .status
  })
  assert.equal(result, 200)
  await pane.waitFor({ state: 'detached' })
  assert.deepEqual(errors, [])
  console.log(engine, 'PASS HTTPS WSS SSH PTY echo, reopen and server logout')
} finally {
  await b.close()
}
