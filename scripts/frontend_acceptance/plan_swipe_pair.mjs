import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, exact, dialog, selectActive } from './plan_fixture.mjs'
import { swipe, touchDrag } from '../../frontend/tests/workspace/touch.mjs'
async function run(page, writes, activate) {
  // First visit on a new, disposable device. Ensure the session adopts the
  // local menu preference only when the actual server has no stored settings.
  await page.addInitScript(() =>
    localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ chatSwipeLeft: 'menu' })),
  )
  const preferences = page.waitForResponse(api + 'appearance')
  const { plan, header, read, h088, requests, path } = await selectActive(page, activate)
  const fromServer = await (await preferences).json()
  const cached = await page.evaluate(() => {
    const keys = Object.keys(localStorage).filter((k) => k.startsWith('codex-rc.workspace.appearance.v1:'))
    return keys.length === 1 && JSON.parse(localStorage.getItem(keys[0])).chatSwipeLeft === 'menu'
  })
  const title = page.locator('.chat-heading h2')
  const menu = dialog(page, '会话管理')
  const moving = page.locator('.workspace[data-swipe=menu]')
  const small = button(plan, '放大工作计划')
  const single = () =>
    requests.filter((q) => q.url().startsWith(h088)).length === 1 &&
    !writes.some(
      (u) => u === api + 'appearance' || (u.startsWith(path + '/') && !u.startsWith(path + '/reading?')),
    )
  await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  check(
    'FE8.swipe.local',
    fromServer.settings === null && cached && single() && !(await menu.count()),
    '隔离服务无已保存偏好。设备采用本地左滑到会话菜单，标题直接打开计划，未设置账号偏好',
  )
  if (!narrow) {
    await swipe(title, 232, -174)
    check(
      'FE8.swipe.desktop',
      (await plan.isVisible()) && !(await moving.count()) && !(await menu.count()) && single(),
      '桌面模拟触摸不启用手机菜单手势',
    )
    return
  }
  await activate(button(plan, '缩小工作计划'))
  await small.waitFor()
  await swipe(title, 242, -173, 0, 'hold')
  await moving.waitFor()
  const kept = (await small.isVisible()) && !(await page.locator('.session-menu-dialog').count()) && single()
  await title.dispatchEvent('touchcancel')
  await moving.waitFor({ state: 'detached' })
  check(
    'W19-485',
    kept && (await small.isVisible()) && !(await menu.count()) && single(),
    '标题左滑中可见菜单方向指示，缩小计划仍在，未渲染菜单预览，取消后未关闭或重读计划',
  )
  const drag = await touchDrag(page)
  const rect = await title.boundingBox()
  const x = Math.min(350, rect.x + rect.width - 8)
  await drag(title, x, -Math.min(182, x - 15))
  await menu.waitFor()
  const only =
    !(await plan.count()) &&
    !(await page.locator('.plan-window').count()) &&
    (await exact(menu, 'alpha current').isVisible())
  await activate(button(menu, '关闭会话管理'))
  await menu.waitFor({ state: 'detached' })
  check(
    'W19-486',
    only && !(await plan.count()) && single() && (await header.getAttribute('aria-expanded')) === 'false',
    '在缩小计划外向左滑过阈值，打开同一会话管理并卸下原计划，关闭菜单没有重开或读取计划',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
