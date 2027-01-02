import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, exact, dialog, rust, selectActive } from './plan_fixture.mjs'

async function run(page, writes, activate) {
  const { header, base, path, requests } = await selectActive(page, activate)
  const more = button(page, '当前会话更多操作')
  const menu = dialog(page, '会话管理')
  const actions = (target) =>
    target.locator('[data-action]').evaluateAll((items) =>
      items
        .map((x) => x.dataset.action)
        .filter((x) => ['goal', 'plan', 'children'].includes(x))
        .join(),
    )
  const current = page.locator('.chat-header')
  const row = (name) => page.locator('.thread-entry').filter({ has: exact(page, name) })
  async function inspect(key, label, expected) {
    await current.filter({ hasText: label }).waitFor()
    const title = await header.count()
    await activate(more)
    const all = menu.getByRole('region', { name: '全部操作', exact: true })
    const common = menu.getByRole('region', { name: '常用操作', exact: true })
    await all.locator('.menu-action').first().waitFor()
    if (await button(all, '展开全部操作').isVisible()) await activate(button(all, '展开全部操作'))
    const entries = [await actions(common), await actions(all)]
    check(
      'W19-001.' + key,
      title === Number(key !== 'archived') && entries.every((x) => x === expected),
      label +
        ' 标题栏和常用、全部操作按会话状态筛选，菜单中任务项' +
        (expected ? '依次为 ' + expected : '均不可见'),
    )
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'detached' })
  }
  await inspect('active', 'alpha current', 'plan,goal,children')
  if (narrow) await activate(button(page, '返回会话列表'))
  await activate(row('alpha history').locator('.thread-row'))
  await button(page, '恢复会话').waitFor()
  await inspect('history', 'alpha history', 'plan')
  if (narrow) await activate(button(page, '返回会话列表'))
  await page.getByRole('combobox', { name: '筛选类型', exact: true }).selectOption('status')
  const [result] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
    ),
    page.getByRole('combobox', { name: '筛选值', exact: true }).selectOption('archived'),
  ])
  if (rust) {
    await page.locator('.session-status-bar').waitFor({ state: 'detached' })
    check(
      'FE8.Rust.archive.blocked',
      result.status() === 422 &&
        result.headers()['x-rc-stub'] === 'true' &&
        !(await header.count()) &&
        !(await row('alpha archived').count()),
      'Rust 归档目录拒绝，旧计划入口已退出。未据此认定可打开归档菜单',
    )
  } else {
    const data = await result.json()
    check(
      'FE8.entries.archive',
      result.ok() && data.threads.length === 1 && !data.threads[0].attached,
      '只读归档查询取得一个未加载的合成条目',
    )
    await activate(row('alpha archived').locator('.thread-row'))
    await inspect('archived', 'alpha archived', '')
  }
  check(
    'W19-001.readonly',
    !requests.some((q) => q.url().includes('/details?section=')) &&
      !writes.some((u) => u.startsWith(base + '/threads/') && !u.startsWith(path + '/reading?')),
    '只查看入口，没有读取详情、恢复历史或启动目标',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
