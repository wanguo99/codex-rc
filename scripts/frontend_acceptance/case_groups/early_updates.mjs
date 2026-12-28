import { check } from './check.mjs'

export async function noRights(dialog, reads) {
  const id = 'W24-602'
  check(
    id,
    [
      await dialog.getByText(/^当前版本 v/).isVisible(),
      await dialog.getByRole('link', { name: /GitHub 仓库/ }).isVisible(),
      await dialog.getByRole('button', { name: /检查更新|开始更新/ }).count(),
      reads.filter((s) => s.endsWith('/admin/updates')),
    ],
    [true, true, 0, []],
  )
}
export async function redDot(trigger, reads) {
  const id = 'W24-694'
  check(
    id,
    [
      await trigger.getByTitle('有版本更新').isVisible(),
      reads.filter((s) => s.endsWith('/admin/updates')).length,
    ],
    [true, 1],
  )
}
export async function open(trigger, settings, box) {
  const id = 'W24-590'
  check(
    id,
    [
      await settings.isVisible(),
      await box.getByText(/^当前版本 v/).isVisible(),
      await trigger.getAttribute('aria-expanded'),
    ],
    [false, true, 'true'],
  )
}
export async function captured(p, progress, reason) {
  const id = reason === 'update' ? 'W24-713' : 'W24-714'
  check(
    id,
    [await progress.getByText(/正在重启服务/).isVisible(), await p.locator('.service-notice').count()],
    [true, 0],
  )
}
export async function restored(p, progress, reason) {
  const id = reason === 'update' ? 'W24-713' : 'W24-714'
  check(
    id,
    [await progress.isVisible(), await p.locator('.service-notice').getAttribute('data-state')],
    [false, reason],
  )
}
export async function feedback(box, rejected, idSent) {
  const id = rejected ? 'W24-611' : 'W24-610'
  check(id, await box.getByRole('status').allInnerTexts(), [
    rejected ? '模拟检查被拒绝（操作 ID：' + idSent + '）' : '模拟版本状态错误',
  ])
}
export async function cleared(box) {
  const id = 'W24-611'
  check(
    id,
    [
      await box.getByRole('status').count(),
      await box.getByRole('link', { name: /发现 v0.2.0-rc.1/ }).isVisible(),
    ],
    [0, true],
  )
}
export async function disabled(...controls) {
  const id = 'W24-651'
  check(id, await Promise.all(controls.map((f) => f.isDisabled())), [true, true, true, true, true])
}
export async function checking(p, start) {
  const id = 'W24-620'
  check(id, [await p.getByText('正在检查更新…').isVisible(), await start.count()], [true, 0])
}
