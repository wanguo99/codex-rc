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
  p.on('pageerror', (e) => errors.push(e.name))
  await p.goto(url)
  await p.getByText('Test', { exact: true }).first().click()
  await p.getByRole('button', { name: 'SSH 终端', exact: true }).click()
  const pane = p.getByRole('region', { name: 'SSH 终端' })
  await pane.getByText('已连接', { exact: true }).waitFor()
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
    await pane.getByRole('button', { name: '复制', exact: true }).click()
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
  await pane.getByLabel('收起终端').click()
  await pane.waitFor({ state: 'hidden' })
  assert.equal(await p.locator('.terminal-chip').count(), 0)
  await p.getByRole('button', { name: 'SSH 终端', exact: true }).click()
  await pane.getByText('fixture-shell', { exact: false }).first().waitFor()
  await p.setViewportSize({ width: 375, height: 720 })
  await pane.locator('.screen').tap()
  await p.keyboard.insertText('中文')
  await pane.getByText('中文', { exact: false }).first().waitFor()
  await checkCopy('usage: ' + 'arg-'.repeat(25) + '\nerror: missing option')
  await checkCopy('中文')
  await pane.getByRole('button', { name: '粘贴', exact: true }).tap()
  const dialog = pane.getByRole('dialog', { name: '确认粘贴' })
  await dialog.getByRole('button', { name: '粘贴并回车' }).click()
  await pane.locator('.screen').getByText('paste-fixture', { exact: false }).first().waitFor()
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
