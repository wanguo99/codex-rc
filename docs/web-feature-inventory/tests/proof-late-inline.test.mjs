import { assert, component, test } from './harness.mjs'
import { tick } from './workbench.mjs'

test('内嵌列表捕获原生详情开合，只跟随最后打开的审批卡，收起和卸载时解绑', async (t) => {
  const p = await component(t, { viewport: { width: 760, height: 680 } })
  await p.evaluate(async () => {
    window.followers = []
    window.toggles = []
    const original = window.ResizeObserver
    window.ResizeObserver = class extends original {
      observe(el, options) {
        if (el.matches('.inline-interaction-body')) {
          this.row = { target: el, stopped: false }
          window.followers.push(this.row)
        }
        if (el.matches('.request-card') && this.row) this.row.card = el
        return super.observe(el, options)
      }
      disconnect() {
        if (this.row) this.row.stopped = true
        super.disconnect()
      }
    }
    const { default: PendingCard } = await import('/src/PendingCard.vue')
    const app = document.getElementById('app')
    app.style.cssText = 'height:100vh;display:block'
    const cards = Array.from({ length: 6 }, (_, i) => ({
      key: 'review' + i,
      method: 'item/commandExecution/requestApproval',
      approvalKind: 'command',
      options: ['accept', 'decline'],
      title: '审批 ' + i,
      command: '详情内容 '.repeat(120),
      contextVersion: 'a'.repeat(64),
      submitted: false,
    }))
    await window.mount(
      'InteractionPanel.vue',
      { title: '待处理交互', subtitle: '设备', dock: false },
      {
        default: () =>
          cards.map((request) =>
            Vue.h(PendingCard, { request, key: request.key, total: cards.length, disabled: false }),
          ),
      },
    )
    const list = document.querySelector('.inline-interaction-body')
    list.addEventListener('toggle', (e) => window.toggles.push([e.bubbles, e.target.open]), true)
  })
  const list = p.locator('.inline-interaction-body')
  const cards = list.locator('.request-card')
  const summary = (i) => cards.nth(i).locator('.request-approval-details summary')
  const observed = () =>
    p.evaluate(() =>
      window.followers.map((row) => [
        [...row.target.querySelectorAll('.request-card')].indexOf(row.card),
        row.stopped,
      ]),
    )
  await summary(1).click()
  await p.waitForFunction(() => window.followers.length === 1)
  await tick(p)
  // CHECK proof-late-inline-follow
  assert.deepEqual(await observed(), [[1, false]])
  assert.deepEqual(await p.evaluate(() => window.toggles), [[false, true]])
  await summary(3).press('Enter')
  await p.waitForFunction(() => window.followers.length === 2)
  await tick(p)
  // CHECK proof-late-inline-replace
  assert.deepEqual(await observed(), [
    [1, true],
    [3, false],
  ])
  const top = await p.evaluate(() => window.scrollY)
  await list.evaluate((el) => {
    el.scrollTop = 0
    el.style.width = '90%'
  })
  await p.waitForFunction(() => {
    const { card, target } = window.followers.at(-1)
    return (
      target.scrollTop > 0 &&
      Math.abs(card.getBoundingClientRect().top - target.getBoundingClientRect().top) < 2
    )
  })
  // CHECK proof-late-inline-align
  assert.equal(await p.evaluate(() => window.scrollY), top)
  await summary(3).press('Space')
  await p.waitForFunction(() => window.followers.at(-1).stopped)
  assert.deepEqual(await observed(), [
    [1, true],
    [3, true],
  ])
  await summary(3).click()
  await p.waitForFunction(() => window.followers.length === 3)
  // CHECK proof-late-inline-release
  assert.deepEqual(await p.evaluate(() => window.toggles), [
    [false, true],
    [false, true],
    [false, false],
    [false, true],
  ])
  await p.evaluate(() => window.mountedApp.unmount())
  assert.equal(await p.evaluate(() => window.followers.every((row) => row.stopped)), true)
})
