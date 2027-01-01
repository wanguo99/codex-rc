// Preserve the historical keyboard path after checking today's first focus.
import assert from 'node:assert/strict'
import { button, check, fixture, narrow, pair } from './registry_fixture.mjs'
import { client, until } from './interaction_pair.mjs'

const scenario = process.env.RC_FE11_PENDING
async function approvalReady(dock) {
  const allow = button(dock, '同意本次')
  const summary = dock.locator('.interaction-banner-main')
  const focused = (locator) => locator.evaluate((node) => document.activeElement === node)
  await allow.waitFor()
  await until(() => focused(allow))
  check(
    'FE11.pending.approval',
    (await allow.isEnabled()) &&
      (await focused(allow)) &&
      (await summary.getAttribute('aria-expanded')) === 'false',
    '真实详情就绪且同意本次可用时先聚焦该按钮。用户未作决定',
  )
  const limit = await dock.locator('button:visible:enabled').count()
  for (let i = 0; i < limit; i++) {
    await dock.page().keyboard.press('Shift+Tab')
    assert.ok(await dock.evaluate((node) => node.contains(document.activeElement)))
    if (await focused(summary)) break
  }
  check(
    'FE11.pending.summary',
    (await focused(summary)) && (await summary.getAttribute('aria-expanded')) === 'false',
    '按当前可用按钮数量限制 Shift+Tab 次数，焦点始终留在待办窗口并到达未展开的摘要',
  )
}

const loaders = {
  expand: () => import('./interaction_focus_pair.mjs'),
  stack: () => import('./interaction_stack_pair.mjs'),
  revision: () => import('./interaction_revision_pair.mjs'),
  queue: () => import('./interaction_queue_pair.mjs'),
  dismissal: () => import('./interaction_dismissal_pair.mjs'),
  coalesced: () => import('./interaction_coalesced_pair.mjs'),
  delivery: () => import('./interaction_delivery_pair.mjs'),
}
const { run, verify } = await loaders[scenario]()
if (scenario === 'expand')
  await pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, approvalReady)))
else
  await pair(() =>
    client(false, (a) => client(narrow, (b) => verify(a, b, scenario === 'stack' ? approvalReady : true))),
  )
