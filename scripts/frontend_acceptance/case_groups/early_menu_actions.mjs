import { check } from './check.mjs'

const pick = (mobile, archive, ids) => ids[Number(mobile) * 2 + Number(archive)]

export async function danger(...groups) {
  const id = 'W07-127'
  for (const group of groups) {
    const button = group.locator('[data-action="delete"]')
    check(
      id,
      await button.evaluate((el) => {
        const style = getComputedStyle(el)
        const matches = (key, value) =>
          style.getPropertyValue(key).trim() !== '' &&
          style.getPropertyValue(key).trim() === style.getPropertyValue(value).trim()
        return [
          el.classList.contains('menu-danger'),
          matches('--active-color', '--danger'),
          matches('--active-bg', '--danger-bg'),
        ]
      }),
      [true, true, true],
    )
  }
}
export async function copy(mobile, archive, menu, p, threadId) {
  const id = pick(mobile, archive, ['W07-136', 'W07-141', 'W07-153', 'W07-158'])
  check(
    id,
    [
      await p.evaluate(() => window.copies),
      await menu.getByText('已复制会话 ID', { exact: true }).isVisible(),
      await menu.isVisible(),
    ],
    [[threadId], true, true],
  )
}
export async function command(mobile, p, text, windows, commands, writes) {
  const id = windows ? (mobile ? 'W07-165' : 'W07-148') : mobile ? 'W07-164' : 'W07-147'
  const copies = await p.evaluate(() => window.copies)
  check(id, [copies.at(-1), copies.length, commands, writes], [text, windows ? 4 : 3, [], []])
}
export async function search(mobile, archive, menu, search, p, title) {
  const id = pick(mobile, archive, ['W07-139', 'W07-145', 'W07-156', 'W07-162'])
  check(
    id,
    [
      await menu.isVisible(),
      await search.isVisible(),
      await p.locator('.chat-heading').getByText(title, { exact: true }).isVisible(),
    ],
    [false, true, true],
  )
}
export async function details(mobile, archive, menu, dialog, title, calls) {
  const id = pick(mobile, archive, ['W07-140', 'W07-146', 'W07-157', 'W07-163'])
  check(
    id,
    [
      await menu.isVisible(),
      await dialog.locator('.dialog-body > strong').innerText(),
      await dialog.getByRole('button', { name: '目标/子会话' }).getAttribute('aria-pressed'),
      calls,
    ],
    [false, title, 'true', archive ? [] : ['GET']],
  )
}
export async function manage(mobile, archive, name, title, dialog, menu, writes, cancelled) {
  const id = pick(
    mobile,
    archive,
    {
      重命名: ['W07-137', 'W07-142', 'W07-154', 'W07-159'],
      永久删除: ['W07-138', 'W07-143', 'W07-155', 'W07-160'],
      恢复归档: [null, 'W07-144', null, 'W07-161'],
    }[name],
  )
  if (cancelled) {
    check(id, [await dialog.isVisible(), await menu.isVisible(), writes], [false, true, []])
    return
  }
  const match =
    name === '重命名'
      ? (await dialog.getByLabel('新名称', { exact: true }).inputValue()) === title
      : (await dialog.innerText()).includes(name === '永久删除' ? '不可撤销' : '不会自动开始任务')
  check(id, [await dialog.isVisible(), match, writes], [true, true, []])
}
export async function keyboard(key, details, menu, control, anchor, closed) {
  const id = details ? (key === 'Enter' ? 'W07-150' : 'W07-152') : key === 'Enter' ? 'W07-149' : 'W07-151'
  const focused = closed ? anchor : control
  check(
    id,
    [
      await menu.isVisible(),
      await control.isVisible(),
      await focused.evaluate((el) => el === document.activeElement),
    ],
    [false, !closed, true],
  )
}
