import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, exact, manage, probe, until } from './terminal_probe.mjs'
async function run(ctx) {
  const { page, panel, activate } = ctx
  const s = await attach(ctx)
  const raw = page.locator('.ssh-terminal')
  const dialog = (name) => page.getByRole('dialog', { name, exact: true })
  const click = (el) => el.evaluate((b) => b.click())
  await page.evaluate(() => {
    navigator.clipboard.readText = () => {
      window.fixtureState.reads++
      return new Promise((resolve) => {
        window.releaseRead = () => {
          delete window.releaseRead
          resolve('x')
        }
      })
    }
  })
  let reads = 0
  async function exercise(n, title, start, stop) {
    await manage(ctx, true)
    const paste = button(panel, '粘贴')
    await activate(paste)
    await page.waitForFunction(() => !!window.releaseRead)
    reads++
    const before = await raw.evaluate((el) => !el.inert)
    await start()
    await dialog(title).waitFor()
    await until(() => raw.evaluate((el) => el.inert && !el.contains(document.activeElement)))
    const hidden = await raw.evaluate(
      (el) =>
        !el.querySelector('.paste') &&
        (!el.classList.contains('compact') ||
          (!el.querySelector('.terminal-options') && !!el.querySelector('.terminal-keyboard.read'))),
    )
    // A stale clipboard completion is released only after the blocker leaves.
    await stop()
    await dialog(title).waitFor({ state: 'hidden' })
    await until(() => raw.evaluate((el) => !el.inert))
    await panel.waitFor()
    await page.evaluate(() => window.releaseRead())
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
    )
    check(
      'W23-' + String(n).padStart(3, '0'),
      before &&
        hidden &&
        !(await raw.locator('.paste').count()) &&
        !s.closed &&
        !s.frames &&
        s.sent.join() === 'open' &&
        ctx.streams.length === 1 &&
        (await page.evaluate((n) => window.fixtureState.reads === n && !window.fixtureState.writes, reads)) &&
        (await confirmed(ctx)),
      '程序激活现有' +
        title +
        '控件后终端 inert 并失焦，紧凑视图收回管理区。遮挡解除后才释放模拟剪贴板，旧内容未打开预览或输入。未制造其他候选或恢复请求',
    )
  }
  await exercise(
    80,
    '会话管理',
    () => click(button(page, '当前会话更多操作')),
    () => activate(button(page, '关闭会话管理')),
  )
  if (narrow) {
    await activate(button(panel, '粘贴'))
    await page.waitForFunction(() => !!window.releaseRead)
    await activate(button(panel, '收起终端'))
    await raw.waitFor({ state: 'hidden' })
    await activate(button(page, '返回会话列表'))
    await activate(button(page, '展开导航侧栏'))
    const drawer = dialog('导航侧栏')
    await drawer.waitFor()
    await until(() => raw.evaluate((el) => el.inert))
    const covered = await raw.evaluate(
      (el) =>
        !el.contains(document.activeElement) &&
        !el.querySelector('.terminal-options') &&
        !!el.querySelector('.terminal-keyboard.read'),
    )
    await activate(button(drawer, '会话列表'))
    await drawer.waitFor({ state: 'hidden' })
    await until(() => raw.evaluate((el) => !el.inert))
    const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
    await activate(row.locator('.thread-row'))
    await activate(ctx.header)
    await panel.waitFor()
    await page.evaluate(() => window.releaseRead())
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
    )
    check(
      'W23-083',
      covered &&
        ctx.streams.length === 1 &&
        !s.closed &&
        !s.frames &&
        s.sent.join() === 'open' &&
        !(await raw.locator('.paste').count()) &&
        (await confirmed(ctx)),
      '手机先收起终端回到会话列表，再打开导航抽屉，隐藏面板 inert。关闭抽屉恢复状态，重显同一会话沿用原连接，晚到剪贴板没有输入。此处未覆盖可见面板下强制打开抽屉',
    )
  } else {
    await exercise(
      81,
      '用户资料',
      async () => {
        await click(page.getByRole('button', { name: /用户账户菜单$/ }))
        await click(page.getByRole('menuitem', { name: '用户资料', exact: true }))
      },
      () => activate(button(page, '关闭用户资料')),
    )
    await exercise(
      82,
      '系统设置',
      () => click(button(page, '系统设置')),
      () => activate(button(page, '关闭设置')),
    )
  }
  assert.ok(!s.frames)
}
await probe(run)
