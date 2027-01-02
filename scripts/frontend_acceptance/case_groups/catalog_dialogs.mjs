import { check } from './check.mjs'
const focused = (control) => control.evaluate((el) => el === document.activeElement)
const button = (root, name) => root.getByRole('button', { name, exact: true })

export async function create(ctx, dialog, target, model) {
  const { deviceFilter, lifecycleWrites, commandWrites } = ctx
  check(
    'W10-001',
    [
      await dialog.isVisible(),
      await model.isVisible(),
      await button(dialog, '创建会话').isDisabled(),
      lifecycleWrites.length,
      commandWrites.length,
    ],
    [true, true, true, 0, 0],
  )
  check(
    'W10-009',
    [
      await deviceFilter.inputValue(),
      await target.inputValue(),
      await dialog.getByLabel('会话名（可选）').inputValue(),
    ],
    ['west', 'west', ''],
  )
}
export async function cycle(name, close, reverse) {
  check(
    reverse ? 'W10-008' : 'W10-007',
    [await focused(name), await focused(close), await name.isEnabled()],
    [reverse, !reverse, true],
  )
}
export async function names(ctx, directory, picker, create) {
  const { page, lifecycleWrites, commandWrites } = ctx
  for (const rejected of [true, false]) {
    const count = rejected ? 1 : 2
    const threadId = 'created-' + count
    const path = '**/west/threads/' + threadId + '/rename'
    const attempts = []
    await page.route(path, (route) => {
      const body = route.request().postDataJSON()
      attempts.push(body.name)
      if (!rejected) return route.fulfill({ status: 503, json: { detail: '合成回执丢失' } })
      return route.fulfill({
        json: {
          targetId: 'west',
          threadId,
          operationId: body.operationId,
          action: 'rename',
          state: 'rejected',
          reviewed: false,
        },
      })
    })
    await create(page).click()
    const form = picker(page)
    await form.getByLabel('新建会话连接').selectOption('west')
    await form.getByLabel('会话名（可选）').fill('  合成名称  ')
    await directory(page)
    await button(form, '创建会话').click()
    const notice = page
      .getByText(
        rejected
          ? /会话已创建，名称未设置。可从会话菜单重新命名/
          : /会话已创建，名称待核对。请点击「核对命名操作」/,
      )
      .first()
    await notice.waitFor()
    const heading = page.getByRole('heading', { name: '空白会话 ' + count, exact: true })
    await heading.waitFor()
    check(
      rejected ? 'W10-033' : 'W10-034',
      [
        await notice.isVisible(),
        await heading.isVisible(),
        attempts,
        lifecycleWrites.filter((w) => w.path.endsWith('/threads')).length,
        commandWrites.length,
      ],
      [true, true, ['合成名称'], count, 0],
    )
  }
}

export async function expand(key, fold, visible, writes) {
  if (key !== 'Space') return
  check(
    'W10-055',
    [await fold.getAttribute('aria-expanded'), visible, writes.length],
    ['true', [true, true, true], 0],
  )
}
export async function tab(menu, close) {
  check(
    'W10-056',
    [await menu.isVisible(), await focused(close), await close.isEnabled()],
    [true, true, true],
  )
}
export async function escape(mobile, opener, menu) {
  if (mobile) return
  await opener.click()
  const close = button(menu, '关闭会话管理')
  await close.press('Escape')
  await menu.waitFor({ state: 'hidden' })
  check('W10-059', [await menu.isVisible(), await focused(opener)], [false, true])
}
export async function draft(page, dialog, input, writes) {
  const state = async () => [await dialog.isVisible(), await input.inputValue(), writes.length]
  const bounds = await input.boundingBox()
  const y = bounds.y + bounds.height / 2
  await page.mouse.move(bounds.x + bounds.width / 2, y)
  await page.mouse.down()
  await page.mouse.move(4, y, { steps: 6 })
  await page.mouse.up()
  check('W10-085', await state(), [true, '  改名后  ', 0])
  await page.mouse.click(4, 4)
  check('W10-084', await state(), [true, '  改名后  ', 0])
}

export async function restore(page, status, menu, dialog, writes) {
  const deletion = page.getByRole('dialog', { name: '永久删除会话', exact: true })
  await button(deletion, '取消').click()
  await button(menu, '展开全部操作').click()
  await button(menu, '恢复归档').click()
  await button(dialog, '恢复归档').click()
  await dialog.waitFor({ state: 'detached' })
  const restored = page.locator('.thread-row').filter({ hasText: '归档窗口' })
  await restored.waitFor({ state: 'detached' })
  await status.selectOption('all')
  await restored.waitFor()
  const effects = writes.map((w) => [
    w.action,
    w.target,
    w.body.connectionEpoch,
    w.path.endsWith('/created-1/unarchive'),
  ])
  check('W10-086', [effects, await restored.isVisible()], [[['unarchive', 'west', 'west-epoch', true]], true])
}

export async function batch(p, row, status) {
  const sent = []
  p.on('request', (r) => {
    if (r.method() === 'POST' && r.url().endsWith('/west/batch')) sent.push(r.postDataJSON())
  })
  await button(p, '批量管理').click()
  const select = p.getByLabel('批量操作', { exact: true })
  await select.selectOption('unarchive')
  await row.locator('.thread-row').click()
  const confirm = button(p, '确认恢复归档 1 项')
  check(
    'W10-133',
    [await status.inputValue(), await select.inputValue(), await confirm.isEnabled(), sent.length],
    ['archived', 'unarchive', true, 0],
  )
  await confirm.click()
  await row.waitFor({ state: 'detached' })
  await status.selectOption('all')
  await row.waitFor()
  const [body] = sent
  const effects = body.items.map((i) => [
    i.threadId,
    i.archived,
    !!i.operationId && i.operationId !== body.batchId,
  ])
  check(
    'W10-151',
    [
      body.action,
      body.confirmed,
      body.connectionEpoch,
      !!body.batchId,
      effects,
      sent.length,
      await row.isVisible(),
    ],
    ['unarchive', true, 'west-epoch', true, [['created-1', true, true]], 1, true],
  )
}
export async function scroll(style, dialog, events) {
  check('W10-231', [style, await dialog.isVisible(), events], [['250px', '143px', true], true, []])
}
export async function lost(style, dialog, events) {
  check('W10-232', [style, await dialog.isVisible(), events], [['', '', false], true, []])
}

const selected = (p) => p.evaluate(() => String(window.getSelection()))
export async function batchId(p, panel, id, posts) {
  check(
    'W10-278',
    [await selected(p), await panel.locator(':scope > code').innerText(), posts.length],
    [id, id, 1],
  )
}
export async function itemId(p, panel, id, posts) {
  check(
    'W10-279',
    [
      await selected(p),
      await panel.locator('li code').allTextContents(),
      id !== posts[0].batchId,
      posts.length,
    ],
    [id, [id], true, 1],
  )
}
export function resumeId(selection, posts) {
  check('W10-277', [selection, posts.length], [['all', posts[0], posts[0]], 1])
}
