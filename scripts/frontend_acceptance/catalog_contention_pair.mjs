// The two targets share raw thread IDs. Only a first cold pin or a complete
// permutation across those two synthetic targets can leave this page.
import { isDeepStrictEqual as same } from 'node:util'
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
import { signal } from './plan_fixture.mjs'

const rust = mode === 'rust'
const order = api + 'session-order'
const prefs = (id) => api + 'targets/' + encodeURIComponent(id) + '/preferences'
const allowed = new Map()
let device,
  revision = 0,
  ids
function permit(q) {
  if (q.method() !== 'PATCH' || q.headers()['x-rc-device'] !== device) return false
  const data = q.postDataJSON()
  const valid = (id, body) => {
    const v = allowed.get(id)
    return v && body.connectionEpoch === v.epoch && body.scope === v.scope && body.revision === revision
  }
  if (narrow) {
    const target = [...allowed.keys()].find((id) => q.url() === prefs(id))
    return valid(target, data) && same(data.data, { pins: [ids.saved], manualOrder: [], seen: {} })
  }
  return (
    q.url() === order &&
    !data.pinned &&
    data.targets.length === 2 &&
    data.targets.every(
      (t) => valid(t.targetId, t) && same(Object.keys(t.positions).sort(), [ids.saved, ids.current].sort()),
    ) &&
    new Set(data.targets.map((t) => t.targetId)).size === 2 &&
    same(data.targets.flatMap((t) => Object.values(t.positions)).sort(), [0, 1, 2, 3])
  )
}

async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  const rows = page.locator('.thread-entry')
  const row = (name) => rows.filter({ has: page.getByText(name, { exact: true }) })
  const pref = []
  page.on('response', (r) => {
    if (r.request().method() === 'GET' && r.url().endsWith('/preferences') && r.ok()) pref.push(r)
  })
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const targets = (await (await initial).json()).items
  const id = (label) => targets.find((t) => t.label === label).id
  const raw = async (name) => await row(name).getAttribute('data-thread-id')
  await rows.nth(3).waitFor()
  for (const t of targets) {
    const url = prefs(t.id)
    const r = pref.find((x) => x.url() === url) ?? (await page.waitForResponse(url))
    allowed.set(t.id, await r.json())
  }
  ids = { saved: await raw('alpha history'), current: await raw('alpha current') }
  check(
    'FE4.contention.initial',
    allowed.size === 2 &&
      [...allowed.values()].every(
        (v) =>
          v.writable &&
          v.epoch &&
          v.scope &&
          v.revision === 0 &&
          !v.data.pins.length &&
          !Object.keys(v.manualRanks ?? {}).length,
      ) &&
      ids.saved === (await raw('beta history')) &&
      ids.current === (await raw('beta current')) &&
      writes.length === 1,
    '两个临时授权目标使用相同会话原始号，各自账号可写，初始修订均为零',
  )
  async function act(step, endpoint, go) {
    await signal(step)
    const [r] = await Promise.all([
      page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'PATCH'),
      go(),
    ])
    await signal(step === 'start' ? 'finished' : 'done')
    return r
  }
  if (narrow) {
    const pin = async (label, step) => {
      const e = row(label + ' history')
      await activate(e.locator('.row-more'))
      const control = button(e, '置顶')
      await e.locator('.quick-pin:enabled').waitFor()
      return act(step, prefs(id(label)), () => activate(control))
    }
    const first = await pin('alpha', 'start')
    const view = await first.json()
    await row('alpha history').getByTitle('已置顶', { exact: true }).waitFor()
    check(
      rust ? 'W09-249.different' : 'W09-249',
      first.ok() &&
        permit(first.request()) &&
        view.targetId === id('alpha') &&
        view.epoch === allowed.get(view.targetId).epoch &&
        view.revision === 1 &&
        same(view.data.pins, [ids.saved]) &&
        writes.length === 2,
      rust
        ? '临时个人库占用时 Rust 首次置顶直接保存一次，未经历 Python 的删除标记延迟核验'
        : '首次新增冷会话引用，实际个人库碰锁两次后经身份复核保存一次，目录检查未重放，已置顶修订一',
    )
    const second = await pin('beta', 'change')
    check(
      rust ? 'FE4.contention.stale' : 'W09-250',
      second.status() === 409 &&
        permit(second.request()) &&
        writes.length === 3 &&
        (await row('alpha history').getByTitle('已置顶', { exact: true }).isVisible()) &&
        !(await row('beta history').getByTitle('已置顶', { exact: true }).count()),
      rust
        ? 'Rust 另一个目标写前已换原生账号，拒绝旧代次，未证明延迟期间改号'
        : '另一目标首次置顶实际遇锁，释放后原生账号已变，拒绝写入，未提交第二份记录，首个目标保持原结果',
    )
    return
  }
  await page.getByLabel('会话排序', { exact: true }).selectOption('title-asc')
  await page.locator('.row-reorderable').nth(3).waitFor()
  const names = () => rows.locator('.session-title-text').allTextContents()
  const before = await names()
  const expected = [before[0], before[2], before[1], before[3]]
  const move = () => rows.nth(1).locator('.thread-row').press('ArrowDown')
  const first = await act('start', order, move)
  if (rust) {
    await page.waitForFunction(
      () => document.querySelector('select[aria-label="会话排序"]')?.value === 'title-asc',
    )
    await rows.nth(1).getByText(before[1], { exact: true }).waitFor()
    check(
      'W09-247.blocked',
      first.status() === 405 && permit(first.request()) && writes.length === 2 && same(before, await names()),
      '个人库占用时 Rust 不接受 H114，未进入原生账号核验及排序重试，不计换号重查',
    )
    return
  }
  const ranks = await first.json()
  const sent = first.request().postDataJSON().targets
  const valid =
    ranks.length === 2 &&
    ranks.every(
      (v) =>
        v.revision === 1 &&
        v.scope === allowed.get(v.targetId).scope &&
        v.epoch === allowed.get(v.targetId).epoch &&
        same(v.manualRanks, sent.find((x) => x.targetId === v.targetId).positions),
    )
  await rows.nth(1).getByText(expected[1], { exact: true }).waitFor()
  check(
    'W09-247',
    permit(first.request()) && first.ok() && valid && writes.length === 2 && same(await names(), expected),
    '跨目标键盘排序，临时个人库两次忙，真实间隔不少于 50、200 毫秒，重新核对身份，不重放原生目录或整笔写入，两份修订各增一次',
  )
  revision = 1
  await page.locator('.row-reorderable').nth(3).waitFor()
  const second = await act('change', order, move)
  check(
    'W09-246',
    second.status() === 409 && permit(second.request()) && writes.length === 3,
    '下一次调整中第二个目标核验目录时第一个原生账号变化，整笔拒绝，两个目标的已保存排名与修订原样保留',
  )
}
await pair(() => fixture(narrow, run, permit))
