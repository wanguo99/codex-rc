import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { compileFunction } from 'node:vm'
import { test, assert, component, button, root } from './harness.mjs'
import { workbench, phone } from './workbench.mjs'

test('only the failed top cursor prevents automatic paging, leaving a different gap independent', () => {
  const source = readFileSync(join(root, 'src/workspace/transcriptStore.ts'), 'utf8')
  const start = source.indexOf('  function older() {')
  const end = source.indexOf('  async function scopedRead<', start)
  assert.ok(start > 0 && end > start)
  const body = source.slice(start, end)
  assert.match(body, /failedCursor !== pages.value\[0\]/)
  const scroll = compileFunction(body + '\nreturn scroll()', [
    'chat',
    'adjusting',
    'liveAdjusting',
    'keepReplyStart',
    'manualScroll',
    'following',
    'previousTop',
    'replyStart',
    'showTrack',
    'atLatest',
    'progress',
    'showLatest',
    'trimmedTop',
    'historyLimited',
    'failedCursor',
    'pages',
    'rememberGeometry',
    'selected',
    'load',
  ])
  const noop = () => false
  const scope = { target: 'local', threadId: 'page' }
  function check(failed, top = 10, trim = false, limited = false) {
    const calls = []
    scroll(
      { value: { scrollTop: top } },
      false,
      false,
      noop,
      noop,
      { value: false },
      70,
      null,
      { value: false },
      noop,
      {},
      { value: false },
      { value: trim },
      { value: limited },
      failed,
      { value: [{ nextCursor: 'previous' }] },
      noop,
      { value: scope },
      (...args) => calls.push(args),
    )
    return calls
  }
  // CHECK refresh-history-cursor
  assert.deepEqual(check('previous'), [])
  assert.deepEqual(check('gap'), [[scope, 'older']])
  assert.deepEqual(check(undefined), [[scope, 'older']])
  assert.deepEqual(check('gap', 40), [])
  assert.deepEqual(check('gap', 39, true), [])
  assert.deepEqual(check('gap', 39, false, true), [])
})
test('a list notice hides the completion text without modifying its underlying scan state', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(async () => {
    const Header = (await import('/src/workspace/WorkspaceListHeader.vue')).default
    const Notice = (await import('/src/app/ServiceNotice.vue')).default
    window.issue = Vue.ref(null)
    const h = Vue.h
    Vue.createApp({
      render: () =>
        h(
          Header,
          { title: '会话', scanComplete: true },
          { actions: () => h('div', { class: 'list-notice' }, [h(Notice, { issue: window.issue.value })]) },
        ),
    }).mount('#app')
  })
  const complete = p.locator('.scan-complete')
  await complete.waitFor()
  const original = await complete.elementHandle()
  await p.evaluate(() => {
    window.issue.value = 'restart'
  })
  await p.locator('.service-notice').waitFor()
  // CHECK refresh-notice-scan
  assert.equal(await complete.isVisible(), false)
  assert.ok(await original.evaluate((el) => el.isConnected))
  await p.evaluate(() => {
    window.issue.value = null
  })
  await complete.waitFor()
  assert.ok(await original.evaluate((el) => el === document.querySelector('.scan-complete')))
})
test('a workspace modal on the phone moves the same connection notice outside of the session list', async () => {
  let held = false
  await workbench(
    async ({ page: p, controls }) => {
      await button(p, '新建会话').click()
      await p.getByRole('dialog', { name: '新建会话', exact: true }).waitFor()
      held = controls.interruptRead = true
      controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
      await p.locator('.workspace > .service-notice').waitFor()
      // CHECK refresh-notice-modal
      assert.equal(await p.locator('.list-header .service-notice').count(), 0)
      assert.equal(await p.locator('.service-notice').count(), 1)
    },
    { ...phone, holdVersions: () => held },
  )
})
