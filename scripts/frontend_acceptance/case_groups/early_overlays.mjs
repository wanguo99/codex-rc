import { check } from './check.mjs'

export async function profile(name, panel, cancelled) {
  const id = { 用户资料: 'W24-749', 找回设置: 'W24-750', 修改密码: 'W24-751' }[name]
  check(id, [await panel.isVisible(), await panel.count()], [cancelled, Number(cancelled)])
}
export function component(name, calls, cancelled) {
  const id = {
    TableReader: 'W24-752',
    LifecycleDialog: 'W24-753',
    ModelPermissionsDialog: 'W24-754',
    WorkspaceDialog: 'W24-755',
    OperationHistoryPanel: 'W24-756',
    SessionMenuFrame: 'W24-757',
    WorkspaceModal: 'W24-758',
    WorkspacePanel: 'W24-759',
  }[name.split('/').at(-1)]
  check(id, calls, cancelled ? [] : [['close']])
}
export async function prompt(p, cancelled) {
  const id = 'W24-761'
  check(id, await p.locator('.template-scrim').count(), Number(cancelled))
}
export async function confirmAgain(saved, save, confirm, rejected, updates) {
  const id = 'W24-780'
  check(
    id,
    [
      await saved.isVisible(),
      await save.isEnabled(),
      await confirm.isChecked(),
      rejected.length,
      updates.length,
    ],
    [true, true, true, 0, 1],
  )
}
export function newWindow(calls, prefix, origin, ticket) {
  const id = 'W24-779'
  check(id, calls, [...prefix, ['open', origin + '/#notice=' + ticket]])
}
export function tabScroll(tabs, fields, fixed) {
  const id = 'W24-782'
  check(id, [tabs > 0, fields, fixed.height > 0], [true, 0, true])
}
export function fieldScroll(tabs, prior, fields, fixed, after) {
  const id = 'W24-783'
  check(id, [tabs, fields > 0, after], [prior, true, fixed])
}
export async function covered(p, state) {
  const id = 'W24-748'
  check(id, [state, await p.locator('#app').evaluate((el) => el.inert)], [['light', 'light', 'light'], true])
}
export function restoring(state, pending) {
  const id = 'W24-747'
  check(id, state, pending ? ['light', 'light', 'light'] : ['dark', null, 'dark'])
}
export async function escape(name, dialog, requests) {
  const id = name === '手机' ? 'W24-017' : 'W24-016'
  check(id, [await dialog.isVisible(), requests], [false, 1])
}
