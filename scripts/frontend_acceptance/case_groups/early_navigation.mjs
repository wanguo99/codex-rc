import { check } from './check.mjs'

const btn = (p, name) => p.getByRole('button', { name, exact: true })
const snapshot = (p) => p.evaluate(() => history.state?.codexRcOpenSession)
function geometry(sep) {
  return sep.evaluate((el) => {
    const key = Object.keys(localStorage).find((key) => key.startsWith('codex-rc.workspace.appearance.v1:'))
    return [
      Number(el.getAttribute('aria-valuenow')),
      document.querySelector('.sessions').offsetWidth,
      key ? JSON.parse(localStorage.getItem(key)).width : null,
      !!el.closest('.resizing-list'),
    ]
  })
}
export async function drag(p, sep) {
  // The synthetic workspace migrates a saved width of 372 on first login.
  // Remove that override for this case so pointer-down uses the device default.
  await p.evaluate(() => {
    const key = Object.keys(localStorage).find((key) => key.startsWith('codex-rc.workspace.appearance.v1:'))
    const preferences = JSON.parse(localStorage.getItem(key))
    delete preferences.width
    localStorage.setItem(key, JSON.stringify(preferences))
  })
  await p.reload()
  await sep.waitFor()
  const { x, y, width, height } = await sep.boundingBox()
  const start = x + width / 2
  const row = y + height / 2
  await sep.evaluate((el) =>
    el.addEventListener(
      'pointerdown',
      (e) => {
        window.fixturePointer = e.pointerId
      },
      { once: true },
    ),
  )
  const before = await geometry(sep)
  await p.mouse.move(start, row)
  await p.mouse.down()
  const begin = 'W07-011'
  check(
    begin,
    [
      await sep.evaluate(
        (el) => el === document.activeElement && el.hasPointerCapture(window.fixturePointer),
      ),
      await geometry(sep),
    ],
    [true, [348, 348, before[2], false]],
  )
  await p.mouse.move(start + 36, row, { steps: 4 })
  await p.locator('.resizing-list').waitFor()
  const preview = 'W07-012'
  check(preview, await geometry(sep), [384, 384, before[2], true])
  await p.mouse.up()
  const complete = 'W07-013'
  check(complete, await geometry(sep), [384, 384, 384, false])
}
export async function size(key, n, sep) {
  const id = { ArrowLeft: 'W07-017', ArrowRight: 'W07-018', Home: 'W07-019', End: 'W07-020' }[key]
  check(
    id,
    [await geometry(sep), await sep.evaluate((el) => el === document.activeElement)],
    [[n, n, n, false], true],
  )
}
export async function cancelled(ev, sep) {
  const id = { pointercancel: 'W07-014', lostpointercapture: 'W07-015', layout: 'W07-016' }[ev]
  check(id, await geometry(sep), [468, 468, 468, false])
}
export async function forward(drawer) {
  const id = 'W07-026'
  check(
    id,
    await drawer.evaluate((el) => [
      document.activeElement === el.querySelector('.rail-version'),
      document.querySelector('.sessions').inert,
      document.querySelector('.chat').inert,
    ]),
    [true, true, true],
  )
}
export async function mobile(p, open, input) {
  await open()
  await input.fill('保留草稿')
  await p.waitForFunction(() => history.state?.codexRcOpenSession)
  await p.evaluate(() => history.replaceState({ ...history.state, fixtureMarker: true }, ''))
  await p.setViewportSize({ width: 844, height: 390 })
  await p.locator('.workspace.mobile-layout.mobile-chat').waitFor()
  const back = btn(p, '返回会话列表')
  const landscape = 'W07-059'
  check(
    landscape,
    [
      await p.evaluate(() => matchMedia('(pointer: coarse) and (hover:none)').matches),
      await back.isVisible(),
      await p.locator('.sessions').isVisible(),
      await input.inputValue(),
    ],
    [true, true, false, '保留草稿'],
  )
  await back.tap()
  await p.locator('.workspace.mobile-chat').waitFor({ state: 'detached' })
  const list = 'W07-034'
  check(list, [await snapshot(p), await p.locator('.thread-row').first().isVisible()], [null, true])
  await p.reload()
  await p.locator('.thread-row').first().waitFor()
  const kept = 'W07-084'
  check(
    kept,
    [
      await p.evaluate(() => history.state.fixtureMarker),
      await snapshot(p),
      await p.locator('.workspace.mobile-chat').count(),
    ],
    [true, null, 0],
  )
}
export async function toggle(p, input) {
  await input.fill('未发送的阅读草稿')
  await btn(p, '收起输入区').click()
  await input.waitFor({ state: 'hidden' })
  const expand = btn(p, '展开输入区')
  const hide = 'W07-050'
  check(
    hide,
    [
      await expand.isVisible(),
      await input.isVisible(),
      await p.locator('.workspace.chat-fullscreen').count(),
    ],
    [true, false, 1],
  )
  await expand.click()
  await input.waitFor()
  const show = 'W07-051'
  check(show, [await input.inputValue(), await btn(p, '收起输入区').isVisible()], ['未发送的阅读草稿', true])
  await input.fill('')
}
export async function restored(p, input) {
  const id = 'W07-055'
  check(
    id,
    [await input.isVisible(), (await snapshot(p))?.fullscreen, await btn(p, '收起输入区').isVisible()],
    [true, true, true],
  )
}
export async function listed(p) {
  const id = 'W07-067'
  check(
    id,
    [
      await snapshot(p),
      await p.locator('.workspace.mobile-chat').count(),
      await p.locator('.sessions').isVisible(),
    ],
    [null, 0, true],
  )
}
export async function reopened(p, input) {
  const id = 'W07-057'
  check(
    id,
    [await input.isVisible(), await btn(p, '返回会话列表').isVisible(), (await snapshot(p))?.fullscreen],
    [true, true, false],
  )
}
export async function revoked(p) {
  const id = 'W07-056'
  check(
    id,
    [
      await p.locator('.sessions').isVisible(),
      await p.locator('.chat-heading h2').textContent(),
      await snapshot(p),
    ],
    [true, 'Codex RC', null],
  )
}
export function stored(observed) {
  const id = 'W07-068'
  check(
    id,
    [observed.retain, observed.stored],
    [
      true,
      {
        owner: JSON.stringify(['central', 'device', 'owner', 'space']),
        target: 'lab',
        epoch: 'current',
        threadId: 'alpha',
        archived: false,
        account: 'account',
        revision: 1,
        fullscreen: false,
      },
    ],
  )
}
export async function older(p, req, writes) {
  const id = 'W07-075'
  const params = new URL(req.url()).searchParams
  const stored = await snapshot(p)
  check(
    id,
    [
      req.method(),
      params.get('search'),
      params.get('archived') === 'true',
      stored?.threadId,
      stored?.archived,
      writes,
    ],
    ['GET', 'older-id', false, 'older-id', false, []],
  )
}
export async function discarded(mismatch, p, writes) {
  const id = mismatch === 'revision' ? 'W07-080' : 'W07-081'
  check(
    id,
    [
      await snapshot(p),
      await p.locator('.chat-heading h2').textContent(),
      await p.locator('.sessions').isVisible(),
      writes,
    ],
    [null, 'Codex RC', true, []],
  )
}
