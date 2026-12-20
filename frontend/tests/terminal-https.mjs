import assert from 'node:assert/strict'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'
const port = Number(process.argv[2])
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535)
const url = 'https://127.0.0.1:' + port
const b = await launchFixtureBrowser()
try {
  const c = await b.newContext({ ignoreHTTPSErrors: true })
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
  await pane.getByLabel('收起终端').click()
  await p.getByRole('button', { name: /终端仍连接/ }).click()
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
