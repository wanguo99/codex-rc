// Positive H114 path. One isolated writable account, no intercepted responses.
import assert from 'node:assert/strict'
import { isDeepStrictEqual } from 'node:util'
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'

const endpoint = api + 'session-order'
const selector = '.thread-list .thread-row.row-reorderable'
let expected
function permit(request) {
  if (request.method() !== 'PATCH' || request.url() !== endpoint || !expected) return false
  if (!isDeepStrictEqual(request.postDataJSON(), expected)) return false
  expected = undefined
  return true
}

async function run(page, writes, activate) {
  const rows = page.locator(selector)
  const ids = () =>
    rows.evaluateAll((items) => items.map((item) => item.closest('.thread-entry').dataset.threadId))
  const mode = page.getByLabel('会话排序', { exact: true })
  const devices = page.waitForResponse(api + 'targets')
  const prefs = page.waitForResponse(
    (r) => r.url().endsWith('/preferences') && r.request().method() === 'GET',
  )
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const targets = (await (await devices).json()).items
  assert.equal(targets.length, 1)
  const targetId = targets[0].id
  const path = api + 'targets/' + encodeURIComponent(targetId) + '/preferences'
  const before = await prefs
  assert.equal(before.url(), path)
  assert.equal(before.status(), 200)
  const initial = await before.json()
  const { scope, epoch, revision } = initial
  await rows.nth(1).waitFor()
  const first = await ids()
  check(
    'FE11.H114.initial',
    initial.targetId === targetId &&
      initial.writable === true &&
      scope &&
      epoch &&
      revision === 0 &&
      Object.keys(initial.manualRanks ?? {}).length === 0 &&
      initial.data.pins.length === 0 &&
      first.length === 2 &&
      first.every(Boolean) &&
      new Set(first).size === 2,
    '新账号 H073 只有一个可写目标，修订为零。两行未置顶，尚无手动顺位',
  )
  const positions = { [first[0]]: 1, [first[1]]: 0 }
  const payload = {
    pinned: false,
    targets: [{ targetId, scope, revision, connectionEpoch: epoch, positions }],
  }
  expected = payload
  const [reply] = await Promise.all([
    page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'PATCH'),
    narrow ? rows.last().press('ArrowUp') : rows.first().press('ArrowDown'),
  ])
  assert.equal(reply.status(), 200)
  const updated = await reply.json()
  assert.equal(updated.length, 1)
  const current = updated[0]
  check(
    'FE11.H114.commit',
    !expected &&
      !!deviceId &&
      reply.request().headers()['x-rc-device'] === deviceId &&
      isDeepStrictEqual(reply.request().postDataJSON(), payload) &&
      current.targetId === targetId &&
      current.epoch === epoch &&
      current.scope === scope &&
      current.revision === revision + 1 &&
      isDeepStrictEqual(current.manualRanks, positions),
    '同一设备、账号和连接代次提交准确反转的两个顺位。PATCH 返回 200 和唯一目标，修订递增一次',
  )
  const reversed = [first[1], first[0]]
  async function visible() {
    await page.waitForFunction(
      ([selector, ids]) => {
        const rows = [...document.querySelectorAll(selector)]
        return (
          rows.length === ids.length &&
          rows.every((row, i) => row.closest('.thread-entry').dataset.threadId === ids[i])
        )
      },
      [selector, reversed],
    )
    assert.equal(await mode.inputValue(), 'manual')
    assert.deepEqual(await ids(), reversed)
  }
  await visible()
  const [reread] = await Promise.all([
    page.waitForResponse((r) => r.url() === path && r.request().method() === 'GET'),
    page.reload(),
  ])
  assert.equal(reread.status(), 200)
  const persisted = await reread.json()
  assert.deepEqual(persisted, current)
  await rows.nth(1).waitFor()
  await visible()
  check(
    'FE11.H114.persisted',
    persisted.revision === 1 &&
      isDeepStrictEqual(persisted.manualRanks, positions) &&
      isDeepStrictEqual(writes, [api + 'auth/login', endpoint]),
    '刷新后 H073 与 PATCH 回执完全一致，两行仍在手动排序下反转。除登录外只有一次写入',
  )
}

await pair(() => fixture(narrow, run, permit))
