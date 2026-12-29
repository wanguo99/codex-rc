import { loginWorkspace } from '../../workspace/login.mjs'

export const button = (root, name) => root.getByRole('button', { name, exact: true })
export const phone = { viewport: { width: 375, height: 812 }, hasTouch: true }
export const draft = '任务窗里的未发草稿'
export const proposal = {
  revision: 'd'.repeat(64),
  turnId: 'one',
  itemId: 'sample',
  text: '## 合成方案',
  truncated: false,
}

export async function prepare(ctx, { pending = false, open = true, mode = 'default' } = {}) {
  const { page, a, versions } = ctx
  page.setDefaultTimeout(10000)
  ctx.updateAttention(false, undefined, false)
  Object.assign(a, {
    collaborationMode: mode,
    modeRevision: '3'.repeat(32),
    proposalRevision: pending ? undefined : proposal.revision,
    proposalPending: pending,
  })
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  const reads = [],
    writes = []
  const path = '**/targets/east/threads/shared/'
  await page.route(path + 'collaboration?*', (route) =>
    route.fulfill({
      json: { ...scope, mode: a.collaborationMode, revision: a.modeRevision, supported: true },
    }),
  )
  await page.route(path + 'details?*', (route) => {
    reads.push(new URL(route.request().url()).searchParams.get('section'))
    return route.fulfill({ json: { ...scope, thread: a, proposal } })
  })
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (
      request.method() !== 'GET' &&
      /\/(goal|settings|messages|resume|interactions|plan-tool|plan-release)$/.test(url.pathname)
    )
      writes.push([request.method(), url.pathname])
  })
  await loginWorkspace(ctx)
  const row = ctx.sessionRow('项目 A').locator('.thread-row')
  await row.waitFor()
  const input = page.getByLabel('会话消息输入')
  if (open) {
    await row.click()
    await input.fill(draft)
  }
  const header = page.locator('.chat-header')
  const toggle = button(header, '工作计划')
  const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
  const ready = plan.getByRole('heading', { name: '合成方案', exact: true })
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  return { page, input, row, reads, writes, header, toggle, plan, ready, menu, scope, path }
}
