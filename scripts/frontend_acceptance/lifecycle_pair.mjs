// The request allowlist covers a single user's synthetic rename and explicit history resume only.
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
async function run(page, writes, activate) {
  const old = 'alpha current'
  const next = 'renamed sample'
  const history = 'alpha history'
  const row = (name) => page.locator('.thread-entry').filter({ has: page.getByText(name, { exact: true }) })
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id) + '/threads/'
  const active = row(old)
  await active.waitFor()
  const liveId = await active.getAttribute('data-thread-id')
  const saved = row(history)
  await saved.waitFor()
  const savedId = await saved.getAttribute('data-thread-id')
  const path = (id, kind) => base + encodeURIComponent(id) + '/' + kind
  const rename = path(liveId, 'rename'),
    resume = path(savedId, 'resume')
  await activate(active.locator('.row-more'))
  await activate(button(active.locator('.row-quick-actions'), '重命名'))
  const dialog = page.getByRole('dialog', { name: '重命名会话', exact: true })
  const input = dialog.getByLabel('新名称')
  await input.waitFor()
  check(
    narrow ? 'W10-194' : 'W10-078',
    (await input.inputValue()) === old &&
      !(await active.locator('.row-quick-actions').count()) &&
      writes.length === 1,
    '行内改名以当前标题预填，快捷区关闭，无业务写入',
  )
  await input.fill('  ' + next + '  ')
  const renamed = page.waitForResponse(rename)
  await activate(button(dialog, '重命名会话'))
  const reply = await renamed
  const body = reply.request().postDataJSON()
  const receipt = await reply.json()
  check(
    'W10-082.request',
    body.archived === false &&
      body.name === next &&
      !!body.operationId &&
      writes.length === 2 &&
      writes.at(-1) === rename,
    '原设备、原会话、非归档及独立操作号，清理名称首尾空白后只发一次',
  )
  if (mode === 'rust') {
    await dialog.getByRole('alert').waitFor()
    check(
      'W10-082.blocked',
      reply.status() === 422 &&
        reply.headers()['x-rc-stub'] === 'true' &&
        receipt.code === 'NOT_IMPLEMENTED' &&
        receipt.phase === 'before_dispatch' &&
        (await dialog.getByRole('alert').innerText()).includes('未执行') &&
        (await input.inputValue()) === '  ' + next + '  ' &&
        (await active.isVisible()) &&
        !(await row(next).count()),
      'Rust 明确拒绝，保留旧标题和编辑内容，不误报成功',
    )
    await activate(button(dialog, '取消'))
  } else {
    await dialog.waitFor({ state: 'detached' })
    await row(next).waitFor()
    check(
      'W10-082.confirmed',
      reply.ok() &&
        receipt.state === 'confirmed' &&
        receipt.threadId === liveId &&
        (await row(next).getAttribute('data-thread-id')) === liveId &&
        !(await active.count()),
      '重命名已确认，列表标题刷新且原始会话号不变',
    )
  }
  await activate(saved.locator('.thread-row'))
  const heading = page.getByRole('heading', { name: history, exact: true })
  await heading.waitFor()
  const control = button(page, '恢复会话')
  await control.waitFor()
  check(
    narrow ? 'W10-193.preview' : 'W10-044.preview',
    !!savedId && savedId !== liveId && writes.length === 2 && (await control.isEnabled()),
    '未加载历史先预览，显示明确恢复入口，不预先恢复',
  )
  const response = page.waitForResponse(resume)
  await activate(control)
  const restored = await response
  const record = await restored.json()
  const request = restored.request().postDataJSON()
  check(
    narrow ? 'W10-193.confirmed' : 'W10-044.confirmed',
    restored.ok() &&
      record.state === 'confirmed' &&
      record.threadId === savedId &&
      request.operationId &&
      request.operationId !== body.operationId &&
      writes.length === 3 &&
      writes.at(-1) === resume,
    '单次手动恢复沿用原生会话号，无新会话或任务',
  )
  await control.waitFor({ state: 'detached' })
  await page.locator('textarea:visible').first().waitFor()
  check(
    'W10-045',
    (await heading.isVisible()) && !(await control.count()) && writes.length === 3,
    '恢复后仍在原会话，可见输入框，无重复派发',
  )
}
const permit = (req) =>
  req.method() === 'POST' && /\/api\/v2\/targets\/[^/]+\/threads\/[^/]+\/(rename|resume)$/.test(req.url())
await pair(() => fixture(narrow, run, permit))
