// All browser requests are confined to one fixture. No delete operation is permitted.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const saved = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha history', { exact: true }) })
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  await saved.waitFor()
  const id = await saved.getAttribute('data-thread-id')
  const diag = base + '/threads/' + encodeURIComponent(id) + '/delete-diagnostics'
  const requests = []
  page.on('request', (r) => {
    if (r.url().startsWith(diag)) requests.push(r)
  })
  await activate(saved.locator('.row-more'))
  await activate(saved.locator('.quick-delete'))
  const dialog = page.getByRole('dialog', {
    name: '永久删除会话',
    exact: true,
  })
  await button(dialog, '确认删除').waitFor()
  check(
    narrow ? 'W10-196' : 'W10-080',
    !!id && (await dialog.innerText()).includes(id) && !requests.length && writes.length === 1,
    '删除确认显示原会话号，打开不检查、不派发',
  )
  for (let i = 0; i < 2; i++) {
    const response = page.waitForResponse((r) => r.url().startsWith(diag + '?'))
    await activate(button(dialog, i ? '复查占用' : '检查占用'))
    const reply = await response
    const data = await reply.json()
    const params = new URL(reply.url()).searchParams
    check(
      i ? 'W10-106' : 'W10-105',
      requests.length === i + 1 &&
        reply.ok() &&
        reply.request().method() === 'GET' &&
        params.get('archived') === 'false' &&
        !!data.epoch &&
        params.get('epoch') === data.epoch &&
        data.targetId === target.id &&
        data.threadId === id &&
        writes.length === 1,
      '仅按当前目标、代次、原会话号和归档状态发起一次只读占用核验',
    )
    if (rust) {
      await dialog.getByRole('alert').filter({ hasText: '检查失败，请核对连接和服务版本后复查。' }).waitFor()
      check(
        'W10-107.' + (i ? 'recheck' : 'first'),
        reply.headers()['x-rc-stub'] === 'true' &&
          data.activeReferenceCount === null &&
          data.reason === 'unverifiable' &&
          data.truncated === true &&
          data.items.length === 0 &&
          !(await button(dialog, '确认删除').count()) &&
          !(await dialog.getByRole('checkbox').count()),
        'Rust 占位诊断被拒，显示检查失败，禁止确认和选择依赖',
      )
    } else {
      await dialog.getByText(/未发现占用/).waitFor()
      check(
        'W10-119.' + (i ? 'recheck' : 'first'),
        data.activeReferenceCount === 0 &&
          data.reason === null &&
          data.truncated === false &&
          data.items.length === 0 &&
          (await button(dialog, '确认删除').isEnabled()),
        '已核验没有引用，仍需明确确认，未自动删除',
      )
    }
  }
  await activate(button(dialog, '取消'))
  await dialog.waitFor({ state: 'detached' })
  check(
    narrow ? 'W10-215' : 'W10-100',
    (await saved.isVisible()) && writes.length === 1 && requests.length === 2,
    '取消后仍在原目录且会话未删除',
  )
  await activate(button(page, '批量管理'))
  const action = page.getByRole('combobox', { name: '批量操作', exact: true })
  await action.waitFor()
  await action.selectOption('archive')
  await activate(saved.locator('.thread-row'))
  const submit = button(page, '确认归档 1 项')
  await submit.waitFor()
  check(
    narrow ? 'W10-174' : 'W10-171',
    (await saved.getByRole('checkbox').isChecked()) && (await submit.isEnabled()) && writes.length === 1,
    '整行加入批量，确认前不发起归档',
  )
  const result = page.waitForResponse(base + '/batch')
  await activate(submit)
  const reply = await result
  const request = reply.request().postDataJSON()
  const body = await reply.json()
  const item = request.items[0]
  check(
    'W10-150.request',
    request.confirmed === true &&
      request.action === 'archive' &&
      !!request.connectionEpoch &&
      !!request.batchId &&
      request.items.length === 1 &&
      item.threadId === id &&
      item.archived === false &&
      !!item.operationId &&
      request.batchId !== item.operationId &&
      writes.length === 2 &&
      writes.at(-1) === base + '/batch',
    '同代次单项归档沿用原始会话号，明确确认及独立操作号、批次号，发送一次',
  )
  const panel = page.getByRole('region', { name: '批量操作结果' })
  const status = panel.getByRole('status')
  if (rust) {
    await status.filter({ hasText: /已拒绝 1/ }).waitFor()
    check(
      'W10-150.blocked',
      reply.status() === 422 &&
        reply.headers()['x-rc-stub'] === 'true' &&
        body.code === 'NOT_IMPLEMENTED' &&
        body.phase === 'before_dispatch' &&
        (await saved.isVisible()),
      'Rust 在派发前拒绝批量操作，未移除会话',
    )
  } else {
    await status.filter({ hasText: /已确认 1/ }).waitFor()
    await saved.waitFor({ state: 'detached' })
    check(
      'W10-150.confirmed',
      reply.ok() &&
        body.batchId === request.batchId &&
        body.items.length === 1 &&
        body.items[0].threadId === id &&
        body.items[0].operationId === item.operationId &&
        body.items[0].state === 'confirmed',
      '归档仅移除已确认的合成历史，批次号和逐项回执一致',
    )
  }
  check(
    'W10-154',
    writes.length === 2 &&
      (await panel.innerText()).includes(request.batchId) &&
      (await status.innerText()).replace(/\s+/g, ' ') ===
        (rust ? '已确认 0 · 已拒绝 1 · 已跳过 0 · 待核对 0' : '已确认 1 · 已拒绝 0 · 已跳过 0 · 待核对 0'),
    '汇总显示批次号及确认、拒绝、跳过和待核对数量，不重复写入',
  )
}
const permit = (req) =>
  req.method() === 'POST' &&
  /\/api\/v2\/targets\/[^/]+\/batch$/.test(req.url()) &&
  req.postDataJSON().action === 'archive'
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
