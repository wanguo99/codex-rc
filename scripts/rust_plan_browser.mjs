// Feed the fixture only phase names. Do not expose credentials or response bodies on failure.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'

let stage = 'startup'
async function probe() {
  const { url, password, digest } = await json(process.stdin)
  const { host, port, origin } = new URL(url)
  assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
  assert.ok(origin === url && Number(port) > 1023 && !['7002', '8001'].includes(port))
  const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  let blocked = false
  async function open() {
    const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    await ctx.route('**/*', (route) => {
      if (new URL(route.request().url()).origin === origin) return route.continue()
      blocked = true
      return route.abort()
    })
    await ctx.routeWebSocket(
      (dest) => dest.href !== 'wss://' + host + '/api/v2/events',
      (socket) => {
        blocked = true
        return socket.close()
      },
    )
    const page = await ctx.newPage()
    page.setDefaultTimeout(15000)
    stage = 'embedded homepage'
    const landing = await page.goto(url + '/login')
    assert.equal(
      createHash('sha256')
        .update(await landing.body())
        .digest('hex'),
      digest,
    )
    stage = 'login'
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    await page.locator('button[type=submit]').click()
    stage = 'select thread'
    await page.locator('.thread-row').filter({ hasText: 'Plan fixture 0' }).first().click()
    stage = 'open work plan'
    await page.locator('.chat-header').getByRole('button', { name: '工作计划', exact: true }).click()
    const panel = page.getByRole('dialog', { name: '工作计划', exact: true })
    await panel.getByRole('button', { name: '生成计划', exact: true }).waitFor()
    return { page, panel }
  }
  try {
    const first = await open()
    const views = [first, await open()]
    const both = async (text) =>
      Promise.all(views.map(({ panel }) => panel.getByText(text, { exact: true }).first().waitFor()))
    stage = 'initial'
    console.log(stage)
    await both('已完成 0 / 1')
    const regenerate = first.panel.getByRole('button', { name: '重新生成计划', exact: true })
    await first.page.bringToFront()
    stage = 'cancel regeneration'
    first.page.once('dialog', (dialog) => dialog.dismiss())
    await regenerate.click()
    stage = 'confirm regeneration'
    first.page.once('dialog', (dialog) => dialog.accept())
    const receipt = first.page.waitForResponse(
      (r) => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/messages'),
    )
    await regenerate.click()
    assert.equal((await (await receipt).json()).state, 'confirmed')
    stage = 'waiting for report'
    await first.panel.getByText('已发送，等待 Codex 上报阶段清单。').waitFor()
    assert.equal(await regenerate.isDisabled(), true)
    stage = 'repeat'
    console.log(stage)
    await first.panel.getByText('已收到本轮清单，阶段和进度未变。').waitFor()
    stage = 'empty'
    console.log(stage)
    await both('计划未更新。没有收到有效的阶段列表。')
    await both('已完成 0 / 1')
    stage = 'large'
    console.log(stage)
    await both('已完成 100 / 101')
    for (const { panel } of views) {
      assert.equal(await panel.locator('ol[aria-label="本轮阶段"] > li').count(), 101)
      assert.equal(await panel.getByText(/计划未更新/).count(), 0)
    }
    stage = 'rollover'
    console.log(stage)
    await both('上次进行到阶段 101')
    await both('已完成 100 / 101')
    assert.equal(blocked, false)
  } finally {
    await browser.close()
  }
}

probe().catch(() => {
  console.error('Chromium plan probe failed at', stage)
  process.exitCode = 1
})
