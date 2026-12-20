// Run against a private fixture only. Never accept an external origin.
import assert from 'node:assert/strict'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'
const port = Number(process.argv[2])
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535)
const url = 'https://127.0.0.1:' + port
const browser = await launchFixtureBrowser()
try {
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true })
  const pages = await Promise.all([ctx.newPage(), ctx.newPage()])
  await Promise.all(
    pages.map(async (p) => {
      p.setDefaultTimeout(12000)
      await p.goto(url)
      await p.getByLabel('用户名').fill('fixture-admin')
      await p.getByLabel('密码', { exact: true }).fill(process.env.RC_FIXTURE_PASSWORD)
    }),
  )
  const codes = await Promise.all(
    pages.map(async (p) => {
      const res = p.waitForResponse('**/auth/login')
      await p.getByRole('button', { name: '登录', exact: true }).click()
      return (await res).status()
    }),
  )
  assert.deepEqual([...codes].sort(), [200, 409])
  const winner = pages[codes.indexOf(200)],
    other = pages[codes.indexOf(409)]
  await other.reload()
  for (const p of pages) await p.getByRole('button', { name: /用户账户菜单$/ }).waitFor()
  await winner.getByRole('button', { name: /用户账户菜单$/ }).click()
  await winner.getByRole('menuitem', { name: '退出登录' }).click()
  for (const p of pages) await p.getByRole('heading', { name: '登录工作台' }).waitFor()
  console.log(engine, 'PASS HTTPS simultaneous login, reload and logout', codes)
} finally {
  await browser.close()
}
