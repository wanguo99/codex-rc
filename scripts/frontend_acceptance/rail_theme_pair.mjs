import assert from 'node:assert/strict'
import {
  api,
  auth,
  mode,
  origin,
  password,
  login,
  button,
  check,
  fixture,
  pair,
} from './registry_fixture.mjs'
const appearance = api + 'appearance'
const python = mode === 'python'
const labels = { dark: '深色模式', light: '浅色模式', system: '跟随系统' }
const themes = ['light', 'dark', 'system']
function controls(path) {
  const parse = Response.prototype.json
  Response.prototype.json = async function (...args) {
    const view = await parse.apply(this, args)
    if (this.url === path && this.ok) {
      if (window.noRevision) {
        window.noRevision = false
        return { ...view, revision: -1 }
      }
      if (window.holdSave) {
        window.holdSave = false
        await new Promise((resolve) => {
          window.resumeSave = resolve
        })
      }
    }
    return view
  }
}
async function verify(touch) {
  let saving
  await fixture(
    touch,
    async (page, writes, activate) => {
      const reads = []
      page.on('request', (r) => {
        if (r.url() === appearance && r.method() === 'GET') reads.push(r)
      })
      const answer = (verb) =>
        page.waitForResponse((r) => r.url() === appearance && r.request().method() === verb)
      const first = answer('GET')
      await page.emulateMedia({ colorScheme: 'light' })
      await page.goto(origin)
      await page.evaluate(controls, appearance)
      const { deviceId } = await login(page, 'admin', password, activate)
      const checked = async (reply) => {
        assert.ok(reply.ok() && (await reply.request().headerValue('x-rc-device')) === deviceId)
        return reply.json()
      }
      let last = await checked(await first)
      const picker = page.getByLabel('界面模式', { exact: true })
      const outer = page.locator('.rail-theme-picker')
      const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
      const hint = async (theme) => {
        const id = { dark: 'W24-722', light: 'W24-723', system: 'W24-724' }[theme]
        const before = { url: page.url(), count: writes.length }
        await outer.hover()
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
        check(
          id,
          (await picker.inputValue()) === theme &&
            (await outer.getAttribute('title')) === labels[theme] &&
            (await outer.isVisible()) &&
            page.url() === before.url &&
            page.context().pages().length === 1 &&
            !(await page.getByRole('dialog').count()) &&
            writes.length === before.count,
          '桌面悬停显示原生标题' + labels[theme] + '，无弹窗、跳转、新页面或额外提交',
        )
      }
      const rail = async () => {
        if (touch) await activate(button(page, '展开导航侧栏'))
        await picker.waitFor()
      }
      const resolved = async (theme) => {
        await page.locator('html[data-theme="' + theme + '"]').waitFor()
        await outer.locator(theme === 'dark' ? '.rail-theme-moon' : '.rail-theme-sun').waitFor()
      }
      await rail()
      if (!touch && !python) {
        await resolved('dark')
        await hint('dark')
      }
      if (touch && python) {
        await resolved('light')
        check(
          'W24-134',
          last.revision === 3 &&
            last.settings.theme === 'system' &&
            (await picker.inputValue()) === 'system' &&
            !(await page.getByText('个人设置同步失败', { exact: false }).count()),
          '全新窄屏设备首次 H015 读取此前桌面保存的正修订，覆盖默认深色，显示跟随系统并采用浅色，无同步失败警告',
        )
      }
      for (const theme of themes) {
        const id = {
          light: touch ? 'W24-008' : 'W24-005',
          dark: touch ? 'W24-007' : 'W24-004',
          system: touch ? 'W24-009' : 'W24-006',
        }[theme]
        const prior = writes.length
        const pause = python && !touch && theme === 'light'
        const retry = !python && answer('GET')
        if (pause)
          await page.evaluate(() => {
            window.holdSave = true
          })
        saving = { theme, revision: last.revision }
        const [reply] = await Promise.all([answer('PUT'), picker.selectOption(theme)])
        const body = reply.request().postDataJSON()
        assert.ok(
          !saving &&
            writes.length === prior + 1 &&
            (await reply.request().headerValue('x-rc-device')) === deviceId &&
            body.settings.theme === theme &&
            body.revision === last.revision,
        )
        if (!python) {
          const read = await checked(await retry)
          await page
            .getByText('个人设置未确认保存，请重新打开设置核对。', { exact: true })
            .first()
            .waitFor({ state: 'attached' })
          check(
            id + '.blocked',
            reply.status() === 422 &&
              read.revision === last.revision &&
              writes.length === prior + 1 &&
              (await page.evaluate(() => document.documentElement.dataset.theme === 'dark')),
            (touch ? '抽屉' : '侧栏') +
              '选择' +
              labels[theme] +
              '后真实 H016 422，未改变服务器修订和已应用的深色，未重复保存',
          )
          continue
        }
        const saved = await checked(reply)
        if (pause) {
          await page.waitForFunction(() => !!window.resumeSave)
          const count = reads.length
          await activate(button(page, '系统设置'))
          await settings.getByText('正在读取设置…', { exact: true }).waitFor()
          assert.equal(reads.length, count)
          const next = answer('GET')
          await page.evaluate(() => window.resumeSave())
          const review = await checked(await next)
          await settings.getByRole('tab', { name: '外观' }).waitFor()
          check(
            'W24-138',
            reads.length === count + 1 &&
              review.revision === saved.revision &&
              review.settings.theme === theme &&
              (await picker.isDisabled()),
            '真实主题 PUT 确认仅在浏览器暂停，设置容器等待，不先填充旧值。交付后只读一次新修订并锁住侧栏选择',
          )
          await activate(button(settings, '关闭设置'))
          await settings.waitFor({ state: 'detached' })
        }
        await resolved(theme === 'dark' ? 'dark' : 'light')
        if (theme === 'system') {
          await page.emulateMedia({ colorScheme: 'dark' })
          await resolved('dark')
          if (!touch) await hint(theme)
          await page.emulateMedia({ colorScheme: 'light' })
          await resolved('light')
        }
        if (!touch) await hint(theme)
        check(
          id,
          saved.revision === last.revision + 1 &&
            saved.settings.theme === theme &&
            (await picker.inputValue()) === theme &&
            (await outer.getAttribute('title')) === labels[theme] &&
            (!touch ||
              ((await outer.locator('.rail-label').innerText()) === labels[theme] &&
                (await outer.locator('.rail-theme-chevron').isVisible()))) &&
            writes.length === prior + 1,
          (touch ? '展开抽屉' : '桌面') +
            '选择' +
            labels[theme] +
            '后只发一次完整 H016，修订加一，主题、标签和图标一致' +
            (theme === 'system' ? '，切换系统色调不再保存' : ''),
        )
        last = saved
      }
      assert.ok(writes.every((p) => p === auth + 'login' || p === appearance))
    },
    (req) => {
      if (!saving || req.url() !== appearance || req.method() !== 'PUT') return false
      const { revision, settings } = req.postDataJSON()
      if (saving.revision !== revision || settings.theme !== saving.theme || settings.mutedSessions.length)
        return false
      saving = null
      return true
    },
  )
}

async function fallback() {
  await fixture(false, async (page, writes, activate) => {
    await page.goto(origin)
    await page.evaluate(controls, appearance)
    await page.evaluate(() => {
      localStorage.setItem(
        'codex-rc.appearance.v1',
        JSON.stringify({ theme: 'light', themePaletteVersion: 2 }),
      )
      window.noRevision = true
    })
    const first = page.waitForResponse(appearance)
    const { deviceId } = await login(page, 'admin', password, activate)
    const warning = page.getByRole('alert').filter({ hasText: '个人设置同步失败' })
    await warning.first().waitFor()
    const response = await first
    check(
      'W24-135',
      response.ok() &&
        (await response.request().headerValue('x-rc-device')) === deviceId &&
        (await page.getByLabel('界面模式', { exact: true }).inputValue()) === 'light' &&
        (await page.evaluate(() => document.documentElement.dataset.theme === 'light')) &&
        writes.every((p) => p === auth + 'login'),
      'H015 真实读取成功，仅在当前浏览器交付非法修订，页面警告同步失败并沿用本机浅色，没有写入',
    )
  })
}
await pair(async () => {
  await verify(false)
  await verify(true)
  await fallback()
})
