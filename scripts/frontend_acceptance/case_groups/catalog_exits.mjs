import { check } from './check.mjs'

export async function createExit(exit, dialog, writes) {
  check(exit === 'close' ? 'W10-189' : 'W10-190', [await dialog.count(), writes.length], [0, 0])
}
export async function inline(row, archive, dialog, writes) {
  const name = await dialog.getByLabel('新名称').inputValue()
  const current = await row.locator('.thread-row').getAttribute('aria-current')
  check(archive ? 'W10-195' : 'W10-194', [name, current, writes.length], ['示例窗口', null, 0])
}
const dismissed = async (modal, menu, writes) => [await modal.count(), await menu.isVisible(), writes.length]

export async function exitTouch(action, exit, menu, dialog, writes) {
  const id = {
    重命名: { close: 'W10-208', cancel: 'W10-209' },
    恢复归档: { close: 'W10-211', cancel: 'W10-212', outside: 'W10-213' },
    永久删除: { close: 'W10-214', cancel: 'W10-215', outside: 'W10-216' },
  }[action][exit]
  if (!id) return // A backdrop tap while editing a name intentionally leaves the dialog open.
  check(id, await dismissed(dialog, menu, writes), [0, true, 0])
}
export async function exitDesktop(inline, rename, exit, modal, anchor, menu, writes) {
  if (rename && exit === 'cancel') return
  const id = (
    rename
      ? { close: 'W10-091', escape: 'W10-092' }
      : {
          close: 'W10-098',
          escape: 'W10-099',
          cancel: 'W10-100',
          outside: 'W10-101',
        }
  )[exit]
  const restored = inline && (await anchor.evaluate((el) => el === document.activeElement))
  check(id, [await dismissed(modal, menu, writes), restored], [[0, !inline, 0], inline])
}
export async function exitRestore(exit, dialog, menu, writes) {
  const id = {
    close: 'W10-094',
    escape: 'W10-095',
    cancel: 'W10-096',
    backdrop: 'W10-097',
  }[exit]
  check(id, await dismissed(dialog, menu, writes), [0, true, 0])
}
export async function manual(page, menu) {
  const prompt = await page.evaluate(() => [window.prompts.length, ...window.prompts[1]])
  check(
    'W10-069',
    [prompt, await menu.isVisible()],
    [[2, '请手动复制终端恢复命令', 'codex resume --remote unix:// shared'], true],
  )
}
export async function renamed(old, next, modal, writes) {
  const effects = writes.map(({ action, target, body }) => [action, target, body.name, body.connectionEpoch])
  check(
    'W10-083',
    [effects, await modal.count(), await old.count(), await next.isVisible()],
    [[['rename', 'west', '改名后', 'west-epoch']], 0, 0, true],
  )
}
export async function fromSearch(mobile, page, status, search, writes, commands) {
  const form = page.getByRole('dialog', { name: '新建会话', exact: true })
  const dir = form.getByRole('button', { name: '工作目录', exact: true })
  check(
    mobile ? 'W10-243' : 'W10-242',
    [
      await form.isVisible(),
      await dir.innerText(),
      await status.inputValue(),
      await search.inputValue(),
      writes.length,
      commands.length,
    ],
    [true, '/fixture/west-page-two', 'archived', '归档样例', 0, 0],
  )
}
export async function created(mobile, archived, device, search, writes, commands) {
  check(
    mobile ? 'W10-243' : 'W10-242',
    [
      writes.map((w) => w.body.cwd),
      await archived.count(),
      await device.inputValue(),
      await search.inputValue(),
      commands.length,
    ],
    [['/fixture/west-page-two'], 0, '', '', 0],
  )
}
