import assert from 'node:assert/strict'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

// Chromium uses browser hit testing, including a real second contact in the
// browser input pipeline. WebKit and Firefox receive controlled DOM sequences.
// All three run the built application and send keyboard input via Playwright.
const viewport = { width: 390, height: 844 }
const header = '.chat-header'
const body = '.transcript'
const layer = '.session-layers'
const opener = '.chat-header [aria-label="当前会话更多操作"]'
const frame = '.workspace[data-swipe]'
const point = (id, x, y) => ({ id, x, y })

async function dispatch(target, type, touches, changed = touches) {
  await target.evaluate(
    (el, { type, touches, changed }) => {
      const event = new Event(type.toLowerCase(), { bubbles: true, cancelable: true })
      const map = ({ id, x, y }) => ({ identifier: id, clientX: x, clientY: y })
      Object.defineProperties(event, {
        touches: { value: touches.map(map) },
        changedTouches: { value: changed.map(map) },
      })
      el.dispatchEvent(event)
    },
    { type, touches, changed },
  )
}

async function gesture(page) {
  const cdp = engine === 'chromium' && (await page.context().newCDPSession(page))
  await page.evaluate(() => {
    window.swipeEvents = []
    for (const type of ['touchstart', 'touchend', 'touchcancel']) {
      window.addEventListener(
        type,
        (e) => window.swipeEvents.push([type, e.touches.length, e.isTrusted]),
        true,
      )
    }
    window.addEventListener(
      'touchmove',
      (e) => {
        window.swipeMove = e.isTrusted
      },
      true,
    )
    window.previewLeaks = 0
    for (const type of ['click', 'focusin']) {
      window.addEventListener(
        type,
        (e) => {
          if (e.target.closest('.session-layers[aria-hidden=true]')) window.previewLeaks++
        },
        true,
      )
    }
  })
  return async function hold(selector, right = false) {
    const target = page.locator(selector)
    const x = right ? 87 : 258,
      dx = right ? 130 : -130
    const y = await target.evaluate((el, x) => {
      const rect = el.getBoundingClientRect()
      for (const f of [0.5, 0.35, 0.7, 0.25, 0.8]) {
        const y = Math.round(rect.y + rect.height * f)
        const hit = document.elementFromPoint(x, y)
        if (
          el.contains(hit) &&
          !hit.closest(
            'input,button,a,select,textarea,summary,pre,table,[contenteditable],[role=slider],[role=button],.dialog-header',
          )
        )
          return y
      }
    }, x)
    assert.ok(y, 'No safe hit on ' + selector)
    await page.evaluate(() => {
      window.swipeEvents.length = 0
      window.swipeMove = null
    })
    const last = point(1, x + dx, y)
    const send = (type, contacts, changed) =>
      cdp
        ? cdp.send('Input.dispatchTouchEvent', { type, touchPoints: contacts })
        : dispatch(target, type, contacts, changed)
    await send('touchStart', [point(1, x, y)])
    await send('touchMove', [point(1, x + dx / 3, y)])
    await send('touchMove', [last])
    await page.locator(right ? '[data-swipe=task]' : frame).waitFor({ state: 'attached' })
    const seen = () => page.evaluate(() => window.swipeEvents)
    assert.deepEqual(await seen(), [['touchstart', 1, !!cdp]])
    assert.equal(await page.evaluate(() => window.swipeMove), !!cdp)
    return {
      async interrupt(multi) {
        if (multi) {
          const second = point(2, 345, 307)
          await send('touchStart', [last, second], [second])
          assert.deepEqual((await seen())[1], ['touchstart', 2, !!cdp])
          // It must retract while contacts are still down.
          await page.locator(layer).waitFor({ state: 'detached' })
          if (!cdp) await dispatch(target, 'touchEnd', [second], [last])
          await send('touchEnd', [], [second])
          assert.deepEqual((await seen()).slice(2), [
            ['touchend', 1, !!cdp],
            ['touchend', 0, !!cdp],
          ])
        } else {
          await send('touchCancel', [], [last])
          assert.deepEqual((await seen())[1], ['touchcancel', 0, !!cdp])
        }
      },
      async release(stale = false) {
        if (cdp) await send('touchEnd', [])
        const browserEnd =
          !!cdp && (await seen()).some(([type, n, trusted]) => type === 'touchend' && n === 0 && trusted)
        // An unmounted touch target need not deliver a browser touchend.
        // Explicitly deliver a stale end to the replacement as a second check.
        if (!cdp || stale) await dispatch(target, 'touchEnd', [], [last])
        assert.deepEqual((await seen()).at(-1), ['touchend', 0, !!cdp && !stale])
        return browserEnd
      },
    }
  }
}

async function scenario(ctx, plan, personal) {
  const { page, controls, versions, a, api, writes } = ctx
  page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  const details = [],
    observed = [],
    errors = []
  const cases = []
  const check = (path, ids, observed = {}) => cases.push({ path, ids, ...observed })
  page.on('pageerror', (e) => errors.push(e.name))
  page.on('request', (req) => {
    const url = new URL(req.url())
    if (url.pathname.endsWith('/details'))
      details.push([
        req.method(),
        url.pathname,
        url.searchParams.get('section'),
        req.headers()['x-rc-device'],
      ])
    if (url.pathname.endsWith('/shared/transcript')) observed.push(req.headers()['x-rc-device'])
  })
  await page.route('**/targets/east/threads/shared/details?*', (route) =>
    route.fulfill({
      json: {
        targetId: 'east',
        epoch: versions.east.epoch,
        threadId: 'shared',
        thread: a,
        proposal: {
          revision: 'a'.repeat(64),
          turnId: 'turn',
          itemId: 'proposal',
          text: '## 测试方案',
          truncated: false,
        },
      },
    }),
  )
  const input = page.getByLabel('会话消息输入')
  const more = page.locator(opener)
  const layers = page.locator(layer)
  const settle = () => page.locator(frame).waitFor({ state: 'detached' })
  const draft = () => 'synthetic-' + device + '-' + versions.east.epoch
  let device = 'fixture-device'
  const owner = () =>
    JSON.stringify([
      'central',
      device,
      device === 'fixture-device' ? 'fixture-user' : 'other-user',
      device === 'fixture-device' ? 'fixture-workspace' : 'other-workspace',
    ])
  const scope = () => ({ target: 'east', epoch: versions.east.epoch, threadId: 'shared' })
  const verify = async () => {
    const saved = await page.evaluate(() => history.state?.codexRcOpenSession)
    assert.equal(saved.owner, owner())
    assert.equal(saved.epoch, versions.east.epoch)
    assert.equal(saved.threadId, 'shared')
    assert.equal(saved.target, 'east')
    assert.deepEqual(controls.liveSelection?.scope, scope())
    assert.equal(observed.at(-1), device)
    assert.equal(await page.locator('.chat-heading h2').innerText(), a.title)
    assert.equal(await input.inputValue(), draft())
    assert.equal(await page.evaluate(() => window.previewLeaks), 0)
    assert.deepEqual(errors, [])
    assert.deepEqual(writes, [
      api + '/auth/login',
      api + '/auth/password',
      ...(device === 'fixture-device' ? [] : [api + '/auth/login']),
    ])
  }
  const ready = async () => {
    await page.waitForFunction(
      (epoch) => history.state?.codexRcOpenSession?.epoch === epoch,
      versions.east.epoch,
    )
    await controls.waitForLiveSelection('east', 'shared')
    await page.locator('.transcript .message').last().waitFor()
    assert.equal(await input.inputValue(), '')
    await input.fill(draft())
    await input.blur()
    assert.equal(await page.locator('.plan-toggle').count(), 0)
    await verify()
  }

  await loginWorkspace(ctx)
  await ctx.sessionRow(a.title).locator('.thread-row').tap()
  const hold = await gesture(page)
  await ready()
  const preview = async (selector) => {
    const touch = await hold(selector)
    const preview = page.locator('.session-layers[inert][aria-hidden=true]')
    await preview.waitFor()
    assert.equal(await page.getByRole('dialog').count(), 0)
    assert.equal(await more.getAttribute('aria-expanded'), 'false')
    assert.equal(await preview.evaluate((el) => el.inert), true)
    const panel = preview.locator(plan ? '.plan-window' : '.session-menu-dialog')
    const rect = await panel.boundingBox()
    if (!plan) {
      assert.ok(Math.abs(rect.width - viewport.width) < 2)
      assert.ok(Math.abs(rect.x - (viewport.width - 130)) < 2)
    }
    assert.deepEqual(details, [])
    await verify()
    return { ...touch, element: await panel.elementHandle() }
  }
  const cancelled = async () => {
    await settle()
    assert.equal(await layers.count(), 0)
    assert.deepEqual(details, [])
    assert.equal(await more.getAttribute('aria-expanded'), 'false')
    await verify()
  }
  for (const multi of [true, false]) {
    const touch = await preview(multi ? body : header)
    await touch.interrupt(multi)
    await cancelled()
    const menuIds = multi ? ['W07-039', 'W07-092'] : ['W07-040']
    check(multi ? 'second-contact' : 'cancel', plan ? ['W07-428'] : menuIds)
  }

  // The original scope string can be identical at touchstart and touchend.
  // Observe both intervening H015 responses and their applied button settings.
  const held = await preview(header)
  for (const changed of [true, false]) {
    const settings = {
      chatButtons: changed ? ['plan'] : [],
      chatSwipeLeft: (changed ? !plan : plan) ? 'plan' : 'menu',
    }
    personal.settings = settings
    const applied = page.waitForResponse('**/api/v2/appearance')
    controls.eventSocket.send(
      JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision: ++personal.revision }),
    )
    const response = await applied
    assert.equal(response.status(), 200)
    assert.deepEqual((await response.json()).settings, settings)
    await page.locator('.plan-toggle').waitFor({ state: changed ? 'visible' : 'detached' })
    await cancelled()
  }
  assert.equal(await held.element.evaluate((el) => el.isConnected), false)
  const delivered = await held.release(true)
  await cancelled()
  check('preference-round-trip', plan ? ['W07-045', 'W07-428'] : ['W07-045'], { browserEnd: delivered })

  for (const account of [false, true]) {
    const selector = account ? body : header
    const touch = await preview(selector)
    const refresh = page.waitForResponse('**/api/v2/targets')
    controls.liveSelection = null
    observed.length = 0
    // Renew the other target so the tested one keeps its ID, epoch and account scope.
    if (account) {
      controls.expireOnRead = api + '/targets'
      versions.west.epoch = 'west-renewed'
    } else {
      versions.east.epoch = 'east-renewed'
      versions.east.revision++
      a.title = '换代项目 A'
    }
    ctx.publish()
    assert.equal((await refresh).status(), account ? 401 : 200)
    if (account) {
      await page.locator('.workspace').waitFor({ state: 'detached' })
      assert.equal(await layers.count(), 0)
      assert.ok(await page.evaluate(() => !history.state?.codexRcOpenSession))
      // Same native IDs and epoch, different owner. Keep the fixture's
      // catalog to exercise collisions instead of an empty second account.
      device = 'other-device'
      await page.route('**/api/v2/auth/session', (route) => {
        // A delayed check after the 401 still belongs to the signed-out page.
        if (writes.filter((path) => path === api + '/auth/login').length < 2) return route.fallback()
        return route.fulfill({
          json: {
            authenticated: true,
            deviceId: device,
            mustChangePassword: false,
            user: { id: 'other-user', username: 'fixture', platformRole: 'user' },
            workspace: { id: 'other-workspace', label: 'Fixture' },
          },
        })
      })
      await page.getByLabel('用户名', { exact: true }).fill('fixture')
      await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
      await page.getByRole('button', { name: '登录', exact: true }).click()
      await ctx.sessionRow(a.title).locator('.thread-row').click()
    }
    await ready()
    assert.equal(await touch.element.evaluate((el) => el.isConnected), false)
    await cancelled()
    const browserEnd = await touch.release(true)
    await cancelled()
    const source = account ? 'W07-039' : 'W07-040'
    check(account ? 'account-replaced' : 'epoch-replaced', ['W07-045', plan ? 'W07-428' : source], {
      browserEnd,
    })
  }
  for (const selector of plan ? [body] : [body, header]) {
    const scroll = () => page.locator(body).evaluate((el) => el.scrollTop)
    await page.locator(body).evaluate((el) => {
      el.scrollTop = el.scrollHeight - el.clientHeight - 265
    })
    const offset = await scroll()
    assert.ok(offset > 0)
    const touch = await preview(selector)
    const buttons = await layers.locator('button:enabled').evaluateAll((controls) =>
      controls.map((el) => {
        el.focus()
        return document.activeElement === el
      }),
    )
    assert.ok(buttons.length > 0 && buttons.every((focused) => !focused))
    // Start traversal at the last composer button, immediately before the preview.
    await page.locator('.status-fold').focus()
    assert.ok(await page.locator('.status-fold').evaluate((el) => el === document.activeElement))
    await page.keyboard.press('Tab')
    await page.keyboard.press('Shift+Tab')
    assert.equal(await layers.locator(':focus').count(), 0)
    assert.deepEqual(details, [])
    await verify()
    await touch.release()
    await settle()
    const dialog = page.getByRole('dialog', { name: plan ? '工作计划' : '会话管理', exact: true })
    await dialog.waitFor()
    assert.equal(await touch.element.evaluate((el) => el.isConnected), false)
    assert.ok(await layers.evaluate((el) => !el.inert && !el.hasAttribute('aria-hidden')))
    if (plan) {
      await dialog.getByRole('heading', { name: '测试方案' }).waitFor()
      const back = await hold('.plan-window', true)
      await back.release()
    } else {
      await dialog.getByRole('heading', { name: a.title, exact: true }).waitFor()
      assert.equal(await more.getAttribute('aria-expanded'), 'true')
      await page.waitForFunction(() => !!document.activeElement?.closest('.session-menu-dialog'))
      await page.keyboard.press('Tab')
      assert.ok(await dialog.evaluate((el) => el.contains(document.activeElement)))
      await page.keyboard.press('Escape')
    }
    await layers.waitFor({ state: 'detached' })
    assert.equal(await more.getAttribute('aria-expanded'), 'false')
    if (!plan) assert.ok(await more.evaluate((el) => el === document.activeElement))
    assert.ok(Math.abs((await scroll()) - offset) <= 1)
    await verify()
    const menuIds = [selector === header ? 'W07-040' : 'W07-039', 'W07-091']
    check(selector === header ? 'commit-header' : 'commit-transcript', plan ? ['W07-428'] : menuIds)
  }
  assert.deepEqual(
    details,
    plan ? [['GET', api + '/targets/east/threads/shared/details', 'plan', device]] : [],
  )
  console.log(
    JSON.stringify({
      engine,
      viewport,
      touch: engine === 'chromium' ? 'cdp' : 'dom',
      destination: plan ? 'plan' : 'menu',
      cases,
      details: details.length,
      nonAuthWrites: writes.filter((path) => !path.startsWith(api + '/auth/')).length,
    }),
  )
}

for (const plan of [false, true]) {
  const settings = { chatButtons: [], ...(plan ? {} : { chatSwipeLeft: 'menu' }) }
  const personal = { revision: 1, settings }
  await withWorkspaceFixture((ctx) => scenario(ctx, plan, personal), { viewport, hasTouch: true, personal })
}
