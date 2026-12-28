import { check } from './check.mjs'

export async function hint(el, label, p) {
  const id = {
    使用教程: 'W24-717',
    系统设置: 'W24-718',
    版本信息: 'W24-719',
    有版本更新: 'W24-720',
    'GitHub 仓库': 'W24-721',
    深色模式: 'W24-722',
    浅色模式: 'W24-723',
    跟随系统: 'W24-724',
  }[label]
  check(
    id,
    [await el.getAttribute('title'), await el.isVisible(), await p.getByRole('dialog').count()],
    [label, true, 0],
  )
}
export async function tab(item, name, modules, p) {
  const id = {
    外观: 'W24-725',
    交互: 'W24-726',
    终端: 'W24-727',
    状态: 'W24-728',
    通知: 'W24-729',
    更新: 'W24-730',
  }[name]
  check(
    id,
    [
      await item.getAttribute('title'),
      await p.getByRole('tab', { name: '外观', selected: true }).count(),
      modules.includes('NotificationPanel'),
    ],
    [name, 1, false],
  )
}
export async function missing(name, p, input) {
  const id = { 系统设置: 'W24-736', 版本信息: 'W24-737', 使用教程: 'W24-738' }[name]
  check(
    id,
    [
      await p.getByRole('dialog', { name, exact: true }).count(),
      await input.inputValue(),
      await p.evaluate(() => sessionStorage.getItem('codex-rc.startup-retry')),
    ],
    [0, '当前编辑', null],
  )
}
export async function destination(p, link, child, how) {
  if (!(await link.evaluate((el) => !!el.closest('.feedback')))) return
  const [click, key, path] = {
    提交问题: ['W24-577', 'W24-740', '/issues/new/choose'],
    查看已有问题: ['W24-578', 'W24-741', '/issues'],
    更新日志: ['W24-579', 'W24-742', '/releases'],
    'GitHub 仓库': ['W24-580', 'W24-743', ''],
  }[(await link.innerText()).trim()]
  const id = how === 'key' ? key : click
  check(
    id,
    [
      child.url(),
      await child.evaluate(() => [window.opener === null, document.referrer]),
      await p.locator('.feedback pre').isVisible(),
    ],
    ['https://github.com/wanguo99/codex-rc' + path, [true, ''], true],
  )
}
