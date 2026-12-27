import { assert, button, field, test } from '../harness.mjs'
import { phone, tick, workbench } from '../workbench.mjs'
import { openReady, systemPaste, terminal } from '../terminal-fixture.mjs'

const names = Array.from({ length: 8 }, (_, i) => '滚动示例 ' + (i + 1))

test('批量结果超高时滚到末项再回到首项，未重新提交或触发核对', () =>
  workbench(
    async ({ page: p }) => {
      const calls = []
      let receipt
      await p.route('**/targets/west/batch', (r) => {
        calls.push(r.request().method())
        const { batchId, items } = r.request().postDataJSON()
        receipt = {
          targetId: 'west',
          epoch: 'west-epoch',
          action: 'archive',
          batchId,
          items: items.map((item) => ({ ...item, state: 'pending', reviewed: false })),
        }
        return r.fulfill({ json: receipt })
      })
      await p.route('**/targets/west/batches/*', (r) => {
        calls.push(r.request().method())
        return r.fulfill({ json: receipt })
      })
      await button(p, '批量管理').click()
      await field(p, '批量操作').selectOption('archive')
      for (const name of names) await field(p, '选择会话 ' + name).check()
      await button(p, '确认归档 8 项').click()
      const panel = p.getByRole('region', { name: '批量操作结果' })
      await panel.getByText(/待核对 8/).waitFor()
      await panel.hover()
      const viewport = () =>
        panel.evaluate((node) => {
          const bounds = node.getBoundingClientRect()
          const visible = (element) => {
            const box = element.getBoundingClientRect()
            return box.top >= bounds.top && box.bottom <= bounds.bottom
          }
          return [
            getComputedStyle(node).overflowY,
            node.clientHeight <= Math.min(innerHeight * 0.35, 240),
            visible(node.querySelector('strong')),
            visible(node.querySelector('li:last-child code')),
          ]
        })
      assert.deepEqual(await viewport(), ['auto', true, true, false])
      const list = p.locator('.thread-list')
      const top = await list.evaluate((el) => el.scrollTop)
      await p.mouse.wheel(0, 1000)
      await p.waitForFunction(() => {
        const region = document.querySelector('.reader-batch-results')
        return region.scrollTop + region.clientHeight >= region.scrollHeight - 1
      })
      // CHECK review-batch-scroll-down
      assert.deepEqual(await viewport(), ['auto', true, false, true])
      assert.equal(await panel.locator('li:last-child code').textContent(), receipt.items.at(-1).operationId)
      assert.equal(await list.evaluate((el) => el.scrollTop), top)
      await p.mouse.wheel(0, -1000)
      await p.waitForFunction(() => document.querySelector('.reader-batch-results').scrollTop === 0)
      // CHECK review-batch-scroll-up
      assert.deepEqual(await viewport(), ['auto', true, true, false])
      assert.equal(await panel.locator(':scope > code').textContent(), receipt.batchId)
      assert.deepEqual(calls, ['POST'])
    },
    { holdVersions: () => true },
    ({ created, row }) => {
      for (const [i, name] of names.entries())
        created.push({ target: 'west', thread: row('created-' + i, name) })
    },
    { expectedRows: names.length + 3 },
  ))

test('可视高度收窄时滚动确认框显示取消与发送，内部预览仍在开头', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    await systemPaste(panel.locator('.xterm-helper-textarea'), '甲\n乙\n丙\n丁\n戊\n己')
    const dialog = panel.getByRole('dialog', { name: '确认粘贴' })
    await dialog.waitFor()
    await p.setViewportSize({ width: 640, height: 170 })
    await tick(p)
    const state = () =>
      dialog.evaluate((node) => {
        const box = node.getBoundingClientRect()
        const clipped = Array.from(
          node.querySelectorAll('button'),
          (el) => el.getBoundingClientRect().bottom > box.bottom,
        )
        return [
          getComputedStyle(node).overflowY,
          node.clientHeight < node.scrollHeight,
          node.querySelector('pre').scrollTop,
          ...clipped,
        ]
      })
    // CHECK review-paste-panel-clipped
    assert.deepEqual(await state(), ['auto', true, 0, true, true])
    await dialog.locator('strong').hover()
    await p.mouse.wheel(0, 180)
    await p.waitForFunction(() => document.querySelector('.paste').scrollTop > 0)
    // CHECK review-paste-panel-scroll
    assert.deepEqual(await state(), ['auto', true, 0, false, false])
    await button(dialog, '取消').tap()
    await dialog.waitFor({ state: 'hidden' })
    assert.deepEqual(binary, [])
  }, phone))

const stacked = async ({ page: p, open, a, controls, versions, publish }) => {
  await open()
  const approvals = ['甲', '乙', '丙'].map((id) => ({
    key: 'review-' + id,
    title: '合成审批' + id,
    method: 'item/commandExecution/requestApproval',
    reason: '执行样例',
    options: ['accept', 'cancel'],
    submitted: false,
    command: 'example ' + id,
    cwd: '/demo',
    contextIncomplete: false,
  }))
  controls.windowFixtures = { east: approvals, west: [] }
  Object.assign(a, { needsAttention: true, pendingKeys: approvals.map((v) => v.key), pendingCount: 3 })
  versions.east.revision++
  publish()
  await p.locator('.interaction-stack-preview').nth(1).waitFor()
}

async function fullyInside(region, selector) {
  return region.evaluate((node, selector) => {
    const box = node.getBoundingClientRect()
    return Array.from(node.querySelectorAll(selector), (el) => {
      const rect = el.getBoundingClientRect()
      return rect.top >= box.top && rect.bottom <= box.bottom
    })
  }, selector)
}

test('短横屏从浮窗标题滚动可看见后两张审批预览，不切换或提交', () =>
  workbench(async (ctx) => {
    const { page: p, interactionWrites, windowWrites } = ctx
    await stacked(ctx)
    await p.setViewportSize({ width: 640, height: 205 })
    await tick(p)
    const stack = p.locator('.interaction-window-stack')
    const banner = stack.locator('.interaction-banner-main')
    await banner.hover()
    assert.deepEqual(await fullyInside(stack, '.interaction-stack-preview'), [false, false])
    await p.mouse.wheel(0, 160)
    await p.waitForFunction(() => {
      const stack = document.querySelector('.interaction-window-stack')
      return stack.scrollTop > 0 && stack.scrollTop + stack.clientHeight >= stack.scrollHeight - 1
    })
    // CHECK review-dock-stack
    assert.deepEqual(await fullyInside(stack, '.interaction-stack-preview'), [true, true])
    assert.match(await banner.getAttribute('aria-label'), /合成审批甲/)
    assert.equal(await stack.locator('.interaction-banner-actions').evaluate((el) => el.scrollTop), 0)
    assert.deepEqual([interactionWrites, windowWrites], [[], []])
  }, phone))

test('紧凑浮窗的两排按钮可以单独滚动，浮窗堆叠区保持不动', () =>
  workbench(async (ctx) => {
    const { page: p, interactionWrites, windowWrites } = ctx
    await stacked(ctx)
    await p.setViewportSize({ width: 250, height: 250 })
    await tick(p)
    const stack = p.locator('.interaction-window-stack')
    const actions = stack.locator('.interaction-banner-actions')
    await actions.hover()
    assert.equal((await actions.locator('button').last().textContent()).trim(), '同意本次')
    assert.deepEqual(await fullyInside(actions, 'button'), [true, true, false])
    await p.mouse.wheel(0, 160)
    await p.waitForFunction(() => document.querySelector('.interaction-banner-actions').scrollTop > 0)
    // CHECK review-dock-actions
    assert.deepEqual(await fullyInside(actions, 'button'), [false, false, true])
    assert.equal(await stack.evaluate((el) => el.scrollTop), 0)
    assert.deepEqual([interactionWrites, windowWrites], [[], []])
  }, phone))
