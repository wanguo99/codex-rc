import { test, assert, button, field, active, component } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'

const fixed = { holdVersions: () => true }
const handheld = { ...fixed, ...phone }
const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const more = (p) => button(p, '当前会话更多操作')
const entry = (archived) => (ctx) =>
  ctx.created.push({ target: 'west', archived, thread: ctx.row('created-1', '示例会话') })
const openRow = async (ctx, text = '示例会话') => {
  await ctx.open(text)
  await more(ctx.page).click()
  await ctx.menu.waitFor()
}

test('menu position tracks the anchor on scroll and constrains it when the visual viewport shrinks', () =>
  workbench(async (ctx) => {
    const { page: p, menu } = ctx
    await openRow(ctx, '项目 A')
    await more(p).evaluate((el) => {
      let rect = { right: 428, bottom: 88 }
      el.getBoundingClientRect = () => rect
      window.placeAnchor = (values) => {
        rect = values
        window.dispatchEvent(new Event('scroll'))
      }
      window.placeAnchor(rect)
    })
    await tick(p)
    const edges = () => menu.evaluate((el) => [el.style.left, el.style.top, el.style.width])
    // CHECK proof-early-life-anchor
    assert.deepEqual(await edges(), ['68px', '96px', '360px'])
    await p.evaluate(() => {
      const vv = visualViewport
      Object.defineProperties(vv, {
        width: { configurable: true, value: 320 },
        height: { configurable: true, value: 460 },
        offsetTop: { configurable: true, value: 20 },
        offsetLeft: { configurable: true, value: 30 },
      })
      window.placeAnchor({ right: 500, bottom: 800 })
      vv.dispatchEvent(new Event('resize'))
    })
    await tick(p)
    // CHECK proof-early-life-viewport
    assert.deepEqual(await edges(), ['42px', '188px', '296px'])
    await p.evaluate(() => {
      Object.defineProperty(visualViewport, 'offsetLeft', { configurable: true, value: 45 })
      visualViewport.dispatchEvent(new Event('scroll'))
    })
    await tick(p)
    assert.equal((await edges())[0], '57px')
  }, fixed))

test('the phone menu fills the screen with an enlarged close target', () =>
  workbench(async (ctx) => {
    const { page: p, menu } = ctx
    await openRow(ctx, '项目 A')
    const rect = await menu.boundingBox(),
      close = await button(menu, '关闭会话管理').boundingBox()
    // CHECK proof-early-life-center
    assert.ok(
      Math.abs(rect.x) <= 1 &&
        Math.abs(rect.y) <= 1 &&
        Math.abs(rect.width - 390) <= 1 &&
        Math.abs(rect.height - 820) <= 1,
      JSON.stringify({ rect, close }),
    )
    assert.ok(close.width >= 44 && close.height >= 44)
    assert.equal(await p.locator('.session-menu-anchored').count(), 0)
  }, handheld))

test('a clipboard write waits for revalidation while the menu is locked', () =>
  workbench(async (ctx) => {
    const { page: p, menu } = ctx
    await openRow(ctx, '项目 A')
    await p.evaluate(() => {
      window.copied = []
      Object.defineProperty(navigator, 'clipboard', {
        value: { writeText: async (value) => window.copied.push(value) },
      })
    })
    const gate = Promise.withResolvers(),
      path = '**/api/v2/auth/session'
    await p.route(
      path,
      async (r) => {
        await gate.promise
        await r.fallback()
      },
      { times: 1 },
    )
    const done = p.waitForResponse(path)
    try {
      await Promise.all([p.waitForRequest(path), button(menu, '复制会话 ID').click()])
      // CHECK proof-early-life-copy-lock
      assert.ok(await button(menu, '关闭会话管理').isDisabled())
      assert.deepEqual(await p.evaluate(() => window.copied), [])
    } finally {
      gate.resolve()
    }
    const verification = await done
    await menu.getByText('已复制会话 ID', { exact: true }).waitFor()
    // CHECK proof-early-life-copy-active
    assert.ok(verification.ok())
    assert.deepEqual(await p.evaluate(() => window.copied), ['shared'])
    await button(menu, '关闭会话管理').press('Escape')
    await gone(menu)
    await active(more(p))
    await more(p).click()
    assert.equal(await menu.getByText('已复制会话 ID', { exact: true }).count(), 0)
  }, fixed))

test('copy fallback uses an ephemeral readonly selection and restores both focus and text range', async (t) => {
  const p = await component(t)
  const outcome = await p.evaluate(async () => {
    const { copyText } = await import('/src/clipboard.ts')
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async () => {
          throw new Error('fixture')
        },
      },
    })
    const before = document.createElement('button'),
      label = document.createElement('p')
    label.textContent = '已选片段'
    document.body.append(before, label)
    before.focus()
    const range = document.createRange()
    range.setStart(label.firstChild, 1)
    range.setEnd(label.firstChild, 3)
    document.getSelection().addRange(range)
    const seen = []
    document.execCommand = (action) => {
      const input = document.activeElement
      seen.push({
        action,
        tag: input.tagName,
        readonly: input.readOnly,
        start: input.selectionStart,
        end: input.selectionEnd,
        value: input.value,
      })
      return true
    }
    const copied = await copyText('sample-id')
    return {
      copied,
      seen,
      focus: document.activeElement === before,
      selection: String(document.getSelection()),
      count: document.querySelectorAll('textarea').length,
    }
  })
  // CHECK proof-early-life-clipboard
  assert.deepEqual(outcome, {
    copied: true,
    seen: [{ action: 'copy', tag: 'TEXTAREA', readonly: true, start: 0, end: 9, value: 'sample-id' }],
    focus: true,
    selection: '选片',
    count: 0,
  })
})

test('a verified directory refresh removes the current management row while the menu is still open', () =>
  workbench(
    async (ctx) => {
      const { page: p, created, versions, menu, publish } = ctx
      await openRow(ctx)
      await p.evaluate(() => {
        window.copied = []
        Object.defineProperty(navigator, 'clipboard', {
          value: { writeText: async (value) => window.copied.push(value) },
        })
      })
      const gate = Promise.withResolvers(),
        path = '**/targets/west/status'
      await p.route(
        path,
        async (r) => {
          await gate.promise
          await r.fallback()
        },
        { times: 1 },
      )
      await Promise.all([p.waitForRequest(path), button(menu, '复制终端恢复命令').click()])
      try {
        created.splice(0)
        versions.west.revision++
        publish()
        await menu.waitFor({ state: 'detached', timeout: 10000 })
      } finally {
        const done = p.waitForResponse(path)
        gate.resolve()
        await done
      }
      await tick(p)
      // CHECK proof-early-life-copy-stale
      assert.deepEqual(await p.evaluate(() => window.copied), [])
      // CHECK proof-early-life-menu-stale
      assert.equal(await ctx.sessionRow('示例会话').count(), 0)
      assert.deepEqual(ctx.lifecycleWrites, [])
    },
    {},
    entry(false),
    { expectedRows: 4 },
  ))

for (const inline of [false, true])
  test(
    (inline ? 'inline' : 'menu') + ' rename and delete cancel, Esc and close retain their own return point',
    () =>
      workbench(
        async (ctx) => {
          const { page: p, sessionRow, menu, lifecycleWrites } = ctx
          const row = sessionRow('示例会话'),
            anchor = row.locator('.row-more')
          if (!inline) await openRow(ctx)
          for (const action of ['重命名', '永久删除']) {
            const rename = action === '重命名',
              modal = dialog(p, rename ? '重命名会话' : '永久删除会话')
            for (const exit of rename
              ? ['cancel', 'escape', 'close']
              : ['cancel', 'escape', 'close', 'outside']) {
              if (inline) {
                await anchor.click()
                await button(row, rename ? '重命名' : '删除').click()
              } else {
                await button(menu, '展开全部操作').click()
                await button(menu, action).click()
              }
              const cancel = button(modal, '取消')
              await cancel.waitFor()
              if (rename) {
                const name = field(modal, '新名称')
                assert.equal(await name.inputValue(), '示例会话')
                await name.fill('名'.repeat(123))
                // CHECK proof-early-life-rename-max
                assert.equal((await name.inputValue()).length, 120)
              } else {
                await active(cancel)
                // CHECK proof-early-life-delete-terms
                assert.match(await modal.textContent(), /派生会话历史，不可撤销，不会回滚已经修改的文件/)
              }
              if (exit === 'cancel') await cancel.click()
              if (exit === 'escape') await cancel.press('Escape')
              if (exit === 'close') await modal.getByTitle('关闭', { exact: true }).click()
              if (exit === 'outside') await p.mouse.click(4, 4)
              await gone(modal)
              if (inline) {
                // CHECK proof-early-life-quick-restore
                await active(anchor)
                assert.equal(await menu.count(), 0)
              } else {
                // CHECK proof-early-life-menu-restore
                await menu.waitFor()
              }
              assert.deepEqual(lifecycleWrites, [])
            }
          }
        },
        fixed,
        entry(false),
        { expectedRows: 4 },
      ),
  )

test('archived rename and delete carry an explicit archive flag, two operation ids and the exact confirmation id', () =>
  workbench(
    async (ctx) => {
      const { page: p, menu, statusFilter, created, sessionRow } = ctx
      await statusFilter.selectOption('archived')
      await openRow(ctx)
      const posted = []
      for (const action of ['rename', 'delete']) {
        const path = '**/targets/west/threads/created-1' + (action === 'rename' ? '/rename' : '')
        await p.route(path, async (r) => {
          const request = r.request(),
            body = request.postDataJSON()
          posted.push({ method: request.method(), ...body })
          if (action === 'rename') created[0].thread.title = body.name
          else created.splice(0)
          await r.fulfill({
            json: {
              accepted: true,
              targetId: 'west',
              threadId: 'created-1',
              operationId: body.operationId,
              action,
              state: 'confirmed',
              reviewed: false,
            },
          })
        })
      }
      await button(menu, '重命名').click()
      const rename = dialog(p, '重命名会话')
      await field(rename, '新名称').fill('  更改名称   ')
      await button(rename, '重命名会话').click()
      await sessionRow('更改名称').waitFor()
      // CHECK proof-early-life-rename-archived
      assert.deepEqual(posted[0], {
        method: 'POST',
        name: '更改名称',
        archived: true,
        operationId: posted[0].operationId,
        connectionEpoch: 'west-epoch',
      })
      await more(p).click()
      await button(menu, '展开全部操作').click()
      await button(menu, '永久删除').click()
      await button(dialog(p, '永久删除会话'), '确认删除').click()
      await gone(sessionRow('更改名称'))
      // CHECK proof-early-life-delete-archived
      assert.deepEqual(posted[1], {
        method: 'DELETE',
        archived: true,
        operationId: posted[1].operationId,
        connectionEpoch: 'west-epoch',
        confirmId: 'created-1',
      })
      assert.ok(
        posted[0].operationId && posted[1].operationId && posted[0].operationId !== posted[1].operationId,
      )
    },
    fixed,
    entry(true),
  ))
