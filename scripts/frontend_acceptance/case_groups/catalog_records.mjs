import { check } from './check.mjs'

export async function popup(mobile, select, stack, page, ...writes) {
  const pending = stack.getByText('批量时独立提问', { exact: true }).first()
  const batch = page.getByRole('button', { name: '关闭批量管理', exact: true })
  check(
    mobile ? 'W10-235' : 'W10-234',
    [
      await pending.isVisible(),
      await batch.isVisible(),
      await select.isChecked(),
      await select.isDisabled(),
      writes.map((list) => list.length),
    ],
    [true, true, false, true, [0, 0, 0, 0]],
  )
}
export async function history(mobile, form, panel, response, sent, commands, life) {
  const url = new URL(response.url())
  const receipt = panel.locator('.operation-history-item').filter({ hasText: sent[0].operationId })
  check(
    mobile ? 'W10-248' : 'W10-247',
    [
      response.request().method(),
      url.pathname.endsWith('/west/operation-history'),
      url.searchParams.has('threadId'),
      await receipt.isVisible(),
      await form.count(),
      sent.length,
      commands.length,
      life.length,
    ],
    ['GET', true, false, true, 0, 1, 0, 0],
  )
}
const writes = (life) => life.map((r) => [r.target, r.action, r.body.operationId])

export async function blocked(mobile, action, page, reader, control, id, reads, life, commands) {
  const key = {
    rename: ['W10-257', 'W10-258'],
    unarchive: ['W10-259', 'W10-260'],
    delete: ['W10-261', 'W10-262'],
  }[action][Number(mobile)]
  const receipt = await reader.locator('.receipt-id').textContent()
  check(
    key,
    [
      await page.evaluate(() => window.checkAccepted),
      await control.isEnabled(),
      receipt,
      reads.length,
      writes(life),
      commands.length,
    ],
    [true, true, id, 0, [['west', action, id]], 0],
  )
}
export async function settled(mobile, action, control, id, reads, life, commands) {
  const key = {
    rename: ['W10-263', 'W10-264'],
    unarchive: ['W10-265', 'W10-266'],
    delete: ['W10-267', 'W10-268'],
  }[action][Number(mobile)]
  const queries = reads.map((r) => [r.method(), new URL(r.url()).searchParams.get('threadId')])
  check(
    key,
    [queries, await control.count(), writes(life), commands.length],
    [[['GET', 'batch-unknown']], 0, [['west', action, id]], 0],
  )
}
