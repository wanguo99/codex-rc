import assert from 'node:assert/strict'
import test from 'node:test'
import { loggedIn } from './logged-in.mjs'
import { assertAccountConnection } from './connection-status.mjs'

test('account: device badge summarizes failures, available devices and disconnected devices', async () => {
  await loggedIn(async ({ page, controls, commandWrites, lifecycleWrites }) => {
    const account = page.locator('.account-trigger')
    const verify = async (state, title) => {
      await assertAccountConnection(page, state)
      assert.match(await account.getAttribute('title'), title)
    }
    await verify('online', /有可用设备已连接/)
    controls.setTargetConnection('west', 'failed')
    await verify('failed', /存在设备连接异常/)
    controls.setTargetConnection('east', 'offline')
    await verify('failed', /存在设备连接异常/)
    controls.setTargetConnection('west', 'offline')
    await verify('offline', /暂无可用设备已连接/)
    controls.setTargetConnection('west', 'connecting')
    // A connecting target alone is not a successfully connected device.
    await page.locator('.thread-entry').first().waitFor({ state: 'detached' })
    await verify('offline', /暂无可用设备已连接/)
    await page.setViewportSize({ width: 390, height: 844 })
    controls.setTargetConnection('east', 'online')
    await verify('online', /有可用设备已连接/)
    assert.equal(commandWrites.length, 0)
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('layout: hover preview collapses, holds the account menu and persists only a pin', async () => {
  await loggedIn(async ({ page, sessionRow }) => {
    const rail = page.getByRole('complementary', { name: '工作台工具', exact: true })
    const expanded = page.locator('.workspace.rail-expanded')
    const pin = rail.getByRole('button', { name: '固定侧栏', exact: true })
    const unpin = rail.getByRole('button', { name: '取消固定', exact: true })
    const avatar = rail.getByRole('button', { name: /用户账户菜单$/ })
    const menu = page.getByRole('menu', { name: '用户账户菜单', exact: true })
    const outside = () => page.mouse.move(620, 150)

    await rail.hover({ position: { x: 25, y: 180 } })
    await expanded.waitFor()
    await outside()
    await expanded.waitFor({ state: 'detached' })

    await avatar.hover()
    await expanded.waitFor()
    await avatar.click()
    await menu.waitFor()
    await outside()
    // Hold past the leave delay while the account menu is open.
    await page.waitForTimeout(300)
    assert.equal(await expanded.count(), 1)
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'detached' })
    await expanded.waitFor({ state: 'detached' })

    await pin.press('Enter')
    await unpin.waitFor()
    await page.reload()
    await sessionRow('项目 A').waitFor()
    await unpin.waitFor()
    assert.equal(await expanded.count(), 1)
    await unpin.press('Escape')
    assert.equal(await expanded.count(), 1)

    await unpin.click()
    await pin.waitFor()
    assert.equal(await expanded.count(), 1)
    await outside()
    await expanded.waitFor({ state: 'detached' })
    await page.reload()
    await sessionRow('项目 A').waitFor()
    await pin.waitFor()
    assert.equal(await expanded.count(), 0)
  })
})

test('connections: manager summary, search, state filters and narrow layout stay consistent', async () => {
  await loggedIn(async ({ page, controls, enrollmentAttempts, environmentWrites }) => {
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
    const all = panel.locator('.device-summary-tile[data-state="all"]')
    const online = panel.locator('.device-summary-tile[data-state="online"]')
    const failed = panel.locator('.device-summary-tile[data-state="failed"]')
    const rows = panel.locator('.environment-card:visible')
    const search = panel.getByLabel('搜索连接', { exact: true })
    await all.getByText('2', { exact: true }).waitFor()
    assert.equal(
      await panel.getByText('填写目标 SSH 登录信息，验证通过后自动添加。', { exact: true }).count(),
      0,
    )
    assert.equal(await rows.count(), 2)
    await online.click()
    assert.equal(await rows.count(), 2)
    await search.fill('east')
    assert.equal(await rows.count(), 1)
    assert.match(await rows.first().innerText(), /east/)
    await search.fill('unmatched-device')
    await panel.getByText('没有符合条件的连接。', { exact: true }).waitFor()
    const field = await search.boundingBox()
    const frame = await panel.boundingBox()
    const scrim = await panel.locator('..').boundingBox()
    assert.ok(field && frame && scrim && frame.y > scrim.y)
    const x = field.x + field.width / 2
    const outsideY = (scrim.y + frame.y) / 2
    const insideY = field.y + field.height / 2
    for (const [start, end] of [
      [insideY, outsideY],
      [outsideY, insideY],
    ]) {
      await page.mouse.move(x, start)
      await page.mouse.down()
      await page.mouse.move(x, end, { steps: 8 })
      await page.mouse.up()
      assert.ok(await panel.isVisible(), 'Dragging across the backdrop must keep the panel open')
      assert.equal(await search.inputValue(), 'unmatched-device')
    }
    await page.mouse.click(x, outsideY)
    await panel.waitFor({ state: 'detached' })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    await all.getByText('2', { exact: true }).waitFor()
    await online.click()
    await search.fill('')
    controls.setTargetConnection('west', 'failed')
    const refresh = panel.getByRole('button', { name: '刷新连接列表' })
    const refreshedPolicy = page.waitForResponse((response) => response.url().endsWith('/enrollment-policy'))
    await refresh.click()
    assert.ok((await refreshedPolicy).ok())
    await failed.getByText('1', { exact: true }).waitFor()
    assert.equal(await rows.count(), 1)
    await failed.click()
    assert.match(await rows.first().innerText(), /west/)
    assert.equal(await rows.getByRole('button', { name: '查看会话', exact: true }).count(), 0)
    await all.click()
    assert.equal(await rows.count(), 2)
    controls.setTargetConnection('east', 'connecting')
    controls.setTargetConnection('west', 'online')
    await refresh.click()
    await panel.locator('[data-environment-id="east"] .device-state[data-state="connecting"]').waitFor()
    assert.deepEqual(await rows.evaluateAll((cards) => cards.map((card) => card.dataset.environmentId)), [
      'west',
      'east',
    ])
    for (const width of [1280, 390, 320]) {
      await page.setViewportSize({ width, height: 800 })
      // matchMedia updates the Vue layout after the browser changes CSS breakpoints.
      await panel.and(page.locator(width <= 760 ? '[aria-modal="true"]' : ':not([aria-modal])')).waitFor()
      const header = panel.locator('.enrollment-header')
      const titleRect = await header.getByRole('heading', { name: 'SSH 连接', exact: true }).boundingBox()
      const refreshRect = await header.getByRole('button', { name: '刷新连接列表' }).boundingBox()
      const add = header.getByRole('button', { name: '添加 Codex 设备', exact: true })
      assert.equal((await add.textContent()).trim(), '＋')
      const addRect = await add.boundingBox()
      assert.ok(titleRect && refreshRect && addRect)
      assert.ok(
        titleRect.x + titleRect.width <= refreshRect.x && refreshRect.x + refreshRect.width <= addRect.x,
      )
      if (width <= 600) assert.ok(addRect.width >= 44 && addRect.height >= 44)
      for (const action of [refreshRect, addRect]) {
        assert.ok(Math.abs(titleRect.y + titleRect.height / 2 - action.y - action.height / 2) <= 1)
      }
      const tiles = await panel.locator('.device-summary-tile').evaluateAll((buttons) =>
        buttons.map((button) => {
          const { y, height } = button.getBoundingClientRect()
          const label = button.querySelector('.device-summary-label').getBoundingClientRect()
          const count = button.querySelector('.device-summary-count').getBoundingClientRect()
          return {
            y,
            height,
            inline:
              label.right <= count.left &&
              Math.abs(label.y + label.height / 2 - count.y - count.height / 2) <= 1,
          }
        }),
      )
      assert.equal(new Set(tiles.map((tile) => tile.y)).size, width <= 760 ? 2 : 1)
      assert.ok(tiles.every((tile) => tile.inline && tile.height <= 44))
      if (width <= 760) assert.ok(tiles.every((tile) => tile.height >= 44))
      assert.ok(
        await panel.evaluate((el) => {
          const body = el.querySelector('.workspace-panel-body')
          return body.scrollWidth <= body.clientWidth + 1 && el.scrollWidth <= el.clientWidth + 1
        }),
      )
      if (process.env.CODEX_RC_SCREENSHOT_DIR)
        await panel.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + `/connections-${width}.png` })
    }
    assert.equal(enrollmentAttempts.length, 0)
    assert.equal(environmentWrites.length, 0)
  })
})

for (const [catalogEmpty, width] of [
  [true, 375],
  [true, 1280],
  [false, 375],
  [false, 1280],
  [undefined, 390],
]) {
  test(`connections: first-use fingerprint precedes SSH password submission (empty=${catalogEmpty}, width=${width})`, async () => {
    await loggedIn(async ({ page, commandWrites, lifecycleWrites }) => {
      await page.setViewportSize({ width, height: 800 })
      await page.route('**/api/v2/enrollment-policy', (route) =>
        route.fulfill({ json: { selfService: true, firstUseAvailable: true, directOnly: true } }),
      )
      const confirmationId = '5fa2215e-39e3-469e-a479-5b87fb3c1c94'
      const fingerprint = `SHA256:${'a'.repeat(43)}`
      const endpoint = { address: '10.253.0.20', port: 22, linuxUser: 'fixture-user' }
      const detected = width === 390 ? 'unknown' : catalogEmpty ? 'linux' : 'windows'
      let submissions = 0
      await page.route('**/api/v2/ssh-host-check', (route) => {
        assert.deepEqual(route.request().postDataJSON(), endpoint)
        return route.fulfill({ json: { confirmationId, fingerprint, sshPlatform: detected } })
      })
      await page.route(
        detected === 'linux' ? '**/api/v2/enroll-ssh' : '**/api/v2/enroll-windows-ssh',
        (route) => {
          assert.equal(
            route.request().postDataJSON()[detected === 'linux' ? 'linuxUser' : 'windowsUser'],
            endpoint.linuxUser,
          )
          submissions++
          const body = route.request().postDataJSON()
          assert.equal(body.credential.remember, false)
          assert.equal(body.confirmationId, confirmationId)
          assert.equal(body.credential.password, 'fixture-ssh-password')
          return route.fulfill({ status: 201, json: { state: 'online', targetId: 'east', catalogEmpty } })
        },
      )
      if (width <= 760) await page.getByRole('button', { name: '展开导航侧栏' }).click()
      await page.getByRole('button', { name: '连接管理', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
      await panel.getByRole('heading', { name: 'SSH 连接', exact: true }).waitFor()
      await page.setViewportSize({ width: 390, height: 800 })
      await panel.getByRole('button', { name: '添加 Codex 设备' }).click()
      const enrollment = page.getByRole('dialog', { name: '新增 SSH 连接', exact: true })
      await enrollment.waitFor()
      assert.equal(await panel.locator('.enrollment-form').count(), 0)
      assert.ok(await page.locator('.workspace-panel[inert]').count())
      await enrollment.getByLabel('SSH 密码', { exact: true }).fill('discard')
      await page.evaluate(() => {
        Object.defineProperties(window.visualViewport, {
          height: { value: 296, configurable: true },
          offsetTop: { value: 32, configurable: true },
        })
        window.visualViewport.dispatchEvent(new Event('resize'))
      })
      await page.waitForFunction(
        () => document.documentElement.style.getPropertyValue('--app-height') === '296px',
      )
      const footer = enrollment.locator('.dialog-footer')
      const anchors = await footer.evaluate((el) =>
        [...el.querySelectorAll('button')].map((b) => {
          const box = b.getBoundingClientRect()
          return [b.textContent.trim(), box.top, box.bottom, box.left, box.right]
        }),
      )
      assert.deepEqual(
        anchors.map((a) => a[0]),
        ['取消', '验证并连接'],
      )
      assert.ok(
        anchors.every(
          ([, top, bottom, left, right]) =>
            top >= 32 && bottom <= 328 && left >= 0 && right <= 390 && bottom - top >= 44,
        ),
      )
      assert.equal(anchors[0][1], anchors[1][1])
      await enrollment.locator('form').evaluate((el) => {
        el.scrollTop = el.scrollHeight
      })
      assert.equal((await footer.locator('button').first().boundingBox()).y, anchors[0][1])
      await page.evaluate(() => {
        delete window.visualViewport.height
        delete window.visualViewport.offsetTop
        window.visualViewport.dispatchEvent(new Event('resize'))
      })
      await page.keyboard.press('Escape')
      await enrollment.waitFor({ state: 'detached' })
      await panel.getByRole('button', { name: '添加 Codex 设备' }).click()
      assert.equal(await enrollment.getByLabel('SSH 密码', { exact: true }).inputValue(), '')
      assert.equal(await enrollment.getByLabel('SSH 端口').isVisible(), false)
      await enrollment.getByLabel('主机 IP').fill(endpoint.address)
      await enrollment.getByLabel('SSH 用户名').fill(endpoint.linuxUser)
      await enrollment.getByLabel('SSH 密码', { exact: true }).fill('fixture-ssh-password')
      await enrollment.getByLabel('主机 IP').fill('10.253.0.21')
      assert.equal(await enrollment.getByLabel('SSH 密码', { exact: true }).inputValue(), '')
      await enrollment.getByLabel('主机 IP').fill(endpoint.address)
      await enrollment.getByLabel('SSH 密码', { exact: true }).fill('fixture-ssh-password')
      const submit = enrollment.getByRole('button', { name: '验证并连接' })
      const dialog = page.getByRole('dialog', { name: '确认 SSH 主机', exact: true })
      await submit.click()
      await dialog.getByText('是否信任该主机？', { exact: false }).waitFor()
      await dialog.getByText(fingerprint, { exact: true }).waitFor()
      assert.equal(submissions, 0)
      await dialog.getByRole('button', { name: '取消', exact: true }).click()
      await dialog.waitFor({ state: 'detached' })
      assert.equal(submissions, 0)
      await submit.click()
      if (detected === 'unknown') {
        assert.ok(await dialog.getByRole('button', { name: '信任并连接' }).isDisabled())
        await dialog.getByLabel('目标系统').selectOption('windows')
      }
      await dialog.getByRole('button', { name: '信任并连接' }).click()
      await panel.getByText('设备已就绪。', { exact: true }).waitFor()
      assert.equal(submissions, 1)
      const actions = panel.locator('.enrollment-notice button')
      assert.deepEqual(
        await actions.allTextContents(),
        catalogEmpty ? ['新建会话', '继续已有会话'] : ['继续已有会话', '新建会话'],
      )
      assert.equal(await actions.first().getAttribute('class'), 'primary')
      assert.equal(await actions.last().getAttribute('class'), 'outline')
      await actions.first().click()
      const creation = page.getByRole('dialog', { name: '新建会话', exact: true })
      if (catalogEmpty) {
        await creation.waitFor()
        assert.equal(await creation.getByLabel('新建会话连接').inputValue(), 'east')
      } else {
        await panel.waitFor({ state: 'detached' })
        await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
        await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor({ state: 'detached' })
        assert.equal(await creation.count(), 0)
      }
      assert.equal(commandWrites.length + lifecycleWrites.length, 0)
    })
  })
}

test('connections: details keep the list in place and contain focus, scrolling and rejected writes', async () => {
  await loggedIn(async ({ page }) => {
    const binding = {
      linuxUser: 'fixture-user',
      address: '192.0.2.42',
      port: 22,
      hostFingerprint: 'SHA256:' + 'a'.repeat(43),
    }
    await page.route('**/api/v2/targets/west/status', (route) =>
      route.fulfill({ json: { targetId: 'west', state: 'online', binding } }),
    )
    await page.route('**/api/v2/targets/west/credentials', (route) =>
      route.fulfill({ json: { active: null, candidate: null, canRememberPassword: true } }),
    )
    let attempts = 0
    await page.route('**/api/v2/targets/west', (route) => {
      assert.equal(route.request().method(), 'PATCH')
      attempts++
      return route.fulfill({ status: 403, json: { code: 'FORBIDDEN', detail: '权限已变化' } })
    })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const panel = page.locator('.workspace-panel[aria-label="连接管理"]')
    const row = panel.locator('[data-environment-id="west"]')
    const trigger = row.getByRole('button', { name: '详情', exact: true })
    const dialog = page.getByRole('dialog', { name: '连接详情', exact: true })
    const close = dialog.getByRole('button', { name: '关闭连接详情' })
    const focused = (element) => element.evaluate((el) => document.activeElement === el)
    const layout = () =>
      row.evaluate((el) => ({
        height: el.offsetHeight,
        top: el.getBoundingClientRect().top,
        scroll: el.closest('.workspace-panel-body').scrollTop,
      }))
    assert.equal(await trigger.getAttribute('aria-haspopup'), 'dialog')
    await trigger.click()
    await dialog.getByText(binding.hostFingerprint).waitFor()
    assert.equal(await dialog.getAttribute('aria-modal'), 'true')
    assert.ok(await panel.evaluate((el) => el.inert))
    assert.ok(await focused(close))
    await page.keyboard.press('Shift+Tab')
    assert.ok(await focused(dialog.getByRole('button', { name: '移除连接' })))
    await page.keyboard.press('Tab')
    assert.ok(await focused(close))
    await dialog.getByRole('button', { name: '改名' }).click()
    const name = dialog.getByLabel('连接显示名')
    assert.ok(await focused(name))
    await name.fill('未保存的名称')
    await dialog.getByRole('button', { name: '保存名称' }).click()
    const confirm = page.getByRole('dialog', { name: '确认 Web 账号身份' })
    await dialog.getByText('权限已变化', { exact: true }).waitFor()
    assert.equal(await confirm.count(), 0)
    assert.equal(await name.inputValue(), '未保存的名称')
    assert.equal(attempts, 1)
    assert.ok(await dialog.evaluate((el) => el.contains(document.activeElement)))
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'detached' })
    assert.ok(await focused(trigger))

    await page.setViewportSize({ width: 320, height: 420 })
    await trigger.scrollIntoViewIfNeeded()
    const before = await layout()
    assert.ok(before.scroll > 0)
    await trigger.click()
    await dialog.getByText(binding.hostFingerprint).waitFor()
    assert.equal(await name.count(), 0)
    assert.deepEqual(await layout(), before)
    await dialog.getByRole('button', { name: '移除连接' }).scrollIntoViewIfNeeded()
    const body = dialog.locator('.dialog-body')
    assert.ok(await body.evaluate((el) => el.scrollTop > 0 && el.scrollWidth <= el.clientWidth + 1))
    assert.ok(await close.evaluate((el) => el.getBoundingClientRect().top >= 0))
    await page.mouse.click(3, 3)
    await dialog.waitFor({ state: 'detached' })
    assert.deepEqual(await layout(), before)
    assert.ok(await focused(trigger))
  })
})

test('connections: only an empty session list offers setup and reconnect requires an explicit action', async () => {
  await loggedIn(async ({ page, controls, sessionRow, commandWrites, lifecycleWrites }) => {
    const reads = []
    const connects = []
    let state = 'failed'
    let verifyingQuickAction = false
    const binding = { linuxUser: 'fixture-user', address: '192.0.2.42', port: 22, hostFingerprint: 'fixture' }
    const revision = '00000000-0000-4000-8000-000000000051'
    await page.route(/\/api\/v2\/targets\/(east|west)\/(status|credentials|reconnect)$/, async (route) => {
      const request = route.request()
      const [, target, action] = new URL(request.url()).pathname.match(/targets\/(east|west)\/(\w+)$/)
      if (action === 'reconnect') {
        assert.equal(request.method(), 'POST')
        const body = request.postDataJSON()
        connects.push({ target, body })
        verifyingQuickAction = true
        return route.fulfill({ json: { targetId: target, state: 'connecting', binding } })
      }
      assert.equal(request.method(), 'GET')
      reads.push([target, action])
      if (verifyingQuickAction && action === 'status') {
        verifyingQuickAction = false
        state = 'online'
        controls.setTargetConnection(target, state)
      }
      return route.fulfill({
        json:
          action === 'status'
            ? { targetId: target, state, binding }
            : {
                active: null,
                candidate: null,
                canRememberPassword: true,
                savedPassword: { revision, updatedAt: 1 },
              },
      })
    })
    const shortcut = page.getByRole('button', { name: '前往连接管理', exact: true })
    const empty = page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true })
    await sessionRow('项目 B').waitFor()
    controls.setTargetConnection('west', 'failed')
    await sessionRow('项目 B').waitFor({ state: 'detached' })
    await sessionRow('项目 A').waitFor()
    assert.equal(await page.locator('.thread-list').getByText('west · 连接失败', { exact: true }).count(), 0)
    assert.equal(await empty.count(), 0)
    assert.equal(await shortcut.count(), 0)
    assert.equal(await page.getByText(/运行环境暂不可用|连接暂不可用|前往重连/).count(), 0)
    controls.setTargetConnection('east', 'offline')
    await shortcut.waitFor()
    assert.equal(await page.locator('.thread-list').getByText('east · 离线', { exact: true }).count(), 0)
    assert.equal(await empty.count(), 1)
    assert.equal(reads.length, 0)
    await shortcut.click()
    const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
    const card = panel.locator('.environment-card[data-environment-id="west"]')
    const manage = card.getByRole('button', { name: '详情', exact: true })
    const details = page.getByRole('dialog', { name: '连接详情', exact: true })
    await manage.click()
    await details.locator('.connection-detail-state[data-state="failed"]').waitFor()
    await details.getByText('west', { exact: true }).waitFor()
    await details.getByText('使用服务端已加密保存的密码，无需重新输入。').waitFor()
    assert.equal(await details.getByLabel('SSH 认证方式').inputValue(), 'saved_password')
    assert.equal(await page.locator('.environment-card .environment-controls').count(), 0)
    assert.ok(reads.length >= 2 && reads.every(([target]) => target === 'west'))
    assert.equal(connects.length, 0)
    await details.getByRole('button', { name: '关闭连接详情' }).click()
    await panel.getByRole('button', { name: '关闭管理面板' }).click()
    await panel.waitFor({ state: 'detached' })
    assert.equal(await shortcut.evaluate((node) => node === document.activeElement), true)

    await page.setViewportSize({ width: 320, height: 720 })
    await shortcut.click()
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
    const readsBeforeConnect = reads.length
    await card.getByRole('button', { name: '连接', exact: true }).click()
    await card.locator('.device-state[data-state="online"]').waitFor()
    assert.equal(await details.count(), 0)
    assert.equal(connects.length, 1)
    assert.equal(connects[0].target, 'west')
    assert.deepEqual(Object.keys(connects[0].body), ['operationId'])
    assert.deepEqual(reads.slice(readsBeforeConnect), [['west', 'status']])
    assert.ok(connects[0].body.operationId)
    assert.equal(await panel.locator('.environment-card').first().getAttribute('data-environment-id'), 'west')
    await panel.getByRole('button', { name: '关闭管理面板' }).click()
    await shortcut.waitFor({ state: 'detached' })
    assert.equal(commandWrites.length, 0)
    assert.equal(lifecycleWrites.length, 0)

    state = 'connecting'
    controls.setTargetConnection('west', 'connecting')
    await shortcut.click()
    await manage.click()
    await details.locator('.connection-detail-state[data-state="connecting"]').waitFor()
    assert.equal(await details.getByRole('button', { name: '验证并连接', exact: true }).count(), 0)
    await details.getByRole('button', { name: '关闭连接详情' }).click()
    assert.ok(await card.getByRole('button', { name: '连接', exact: true }).isDisabled())
    assert.ok(await card.getByRole('button', { name: '断开', exact: true }).isEnabled())
    assert.equal(connects.length, 1)
  })
})

test('A12: stale shared disconnect confirmation cannot stop a replacement', async () => {
  await loggedIn(async ({ page, targets }) => {
    const target = targets.find((item) => item.id === 'east')
    let epoch = 'first'
    const writes = []
    await page.route('**/targets/east/status', (route) =>
      route.fulfill({
        json: {
          targetId: 'east',
          state: target.connectionState,
          connectionEpoch: epoch,
          binding: { linuxUser: 'fixture', address: '192.0.2.42', port: 22 },
        },
      }),
    )
    await page.route('**/targets/east/disconnect', (route) => {
      const body = route.request().postDataJSON()
      writes.push(body)
      if (body.connectionEpoch === epoch) target.connectionState = 'offline'
      return body.connectionEpoch === epoch
        ? route.fulfill({ json: { targetId: 'east', state: 'offline' } })
        : route.fulfill({ status: 409, json: { detail: '连接已变化，请刷新后重新确认。' } })
    })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    await page.setViewportSize({ width: 390, height: 812 })
    const card = page.locator('.environment-card').filter({ hasText: 'east' })
    const open = card.getByRole('button', { name: '断开', exact: true })
    const modal = page.getByRole('dialog', { name: '断开连接', exact: true })
    const confirm = modal.getByRole('button', { name: '断开连接' })
    await open.click()
    await modal.getByText(/所有页面/).waitFor()
    await modal.getByRole('button', { name: '取消' }).click()
    assert.equal(writes.length, 0)
    await open.click()
    await confirm.waitFor()
    epoch = 'second'
    await confirm.click()
    await card.getByRole('alert').waitFor()
    assert.deepEqual(writes, [{ connectionEpoch: 'first' }])
    await open.click()
    await confirm.click()
    await card.locator('.device-state[data-state="offline"]').waitFor()
    assert.deepEqual(writes, [{ connectionEpoch: 'first' }, { connectionEpoch: 'second' }])
  })
})

test('connections: status remains usable when credential reads fail', async () => {
  await loggedIn(async ({ page, controls }) => {
    let statusReads = 0
    let credentialReads = 0
    let state = 'online'
    await page.route('**/api/v2/targets/east/status', (route) => {
      statusReads++
      return route.fulfill({
        json: {
          targetId: 'east',
          state,
          binding: { linuxUser: 'fixture-user', address: '192.0.2.42', port: 22, hostFingerprint: 'fixture' },
        },
      })
    })
    await page.route('**/api/v2/targets/east/credentials', (route) => {
      credentialReads++
      return route.fulfill({ status: 409, json: { detail: '此环境已有凭证，请刷新。' } })
    })
    await page.clock.install()
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const online = page.locator('.device-summary-tile[data-state="online"]')
    await online.click()
    const card = page.locator('.environment-card').filter({ hasText: 'east' })
    const details = page.getByRole('dialog', { name: '连接详情', exact: true })
    await card.getByRole('button', { name: '详情', exact: true }).click()
    await details.getByText('此连接已有凭证，请刷新。', { exact: false }).waitFor({ timeout: 4000 })
    await details.locator('.connection-detail-state[data-state="online"]').waitFor({ timeout: 3000 })
    assert.equal(statusReads, 1)
    assert.equal(credentialReads, 1)
    const nextStatus = () =>
      page.waitForResponse((response) => response.url().endsWith('/targets/east/status'))
    const unchanged = nextStatus()
    await page.clock.runFor(10001)
    await unchanged
    assert.equal(credentialReads, 1)

    state = 'offline'
    controls.setTargetConnection('east', state)
    const credentials = page.waitForResponse((response) =>
      response.url().endsWith('/targets/east/credentials'),
    )
    await page.clock.runFor(10001)
    await details.locator('.connection-detail-state[data-state="offline"]').waitFor()
    await credentials
    await details.getByRole('button', { name: '关闭连接详情' }).click()
    assert.equal(await online.getAttribute('aria-pressed'), 'true')
    assert.ok(await card.isHidden())
    assert.ok(
      await page.getByRole('heading', { name: /已登记连接/ }).evaluate((el) => el === document.activeElement),
    )
    const before = { statusReads, credentialReads }
    await page.clock.runFor(20000)
    assert.deepEqual({ statusReads, credentialReads }, before)
  })
})

test('connections: reopening ignores the previous credential read', async () => {
  await loggedIn(async ({ page, controls }) => {
    controls.setTargetConnection('east', 'offline')
    await page.route('**/api/v2/targets/east/status', (route) =>
      route.fulfill({
        json: {
          targetId: 'east',
          state: 'offline',
          binding: { linuxUser: 'fixture-user', address: '192.0.2.42', port: 22, hostFingerprint: 'fixture' },
        },
      }),
    )
    let outstanding
    let reads = 0
    await page.route('**/api/v2/targets/east/credentials', (route) => {
      if (++reads === 1) {
        outstanding = route
        return
      }
      return route.fulfill({ json: { active: null, candidate: null, canRememberPassword: false } })
    })
    await page.route('**/api/v2/targets/east/reconnect', (route) =>
      route.fulfill({
        status: 409,
        json: {
          code: 'SAVED_SSH_CREDENTIALS_UNAVAILABLE',
          detail: '请在详情中验证并保存此连接的 SSH 凭据。',
        },
      }),
    )
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const card = page.locator('.environment-card').filter({ hasText: 'east' })
    const first = page.waitForRequest((request) => request.url().endsWith('/targets/east/credentials'))
    await card.getByRole('button', { name: '连接', exact: true }).click()
    await first
    const details = page.getByRole('dialog', { name: '连接详情', exact: true })
    await details.getByRole('alert').filter({ hasText: '请在详情中验证并保存此连接的 SSH 凭据。' }).waitFor()
    await details.locator('.connection-detail-state[data-state="offline"]').waitFor()
    const aborted = page.waitForEvent('requestfailed', {
      predicate: (request) => request.url().endsWith('/targets/east/credentials'),
    })
    await details.getByRole('button', { name: '关闭连接详情' }).click()
    await aborted
    assert.ok(
      await card
        .getByRole('button', { name: '连接', exact: true })
        .evaluate((el) => el === document.activeElement),
    )
    await outstanding?.abort().catch(() => {})
    await card.getByRole('button', { name: '详情', exact: true }).click()
    await details.getByText('服务未初始化加密凭据库，密码不会保存。').waitFor()
    assert.equal(await details.getByLabel('SSH 认证方式').inputValue(), 'password')
    assert.equal(reads, 2)
  })
})

test('connections: plan tool settings require fresh confirmation for the displayed online account', async () => {
  await loggedIn(async ({ page, controls, commandWrites, lifecycleWrites }) => {
    page.setDefaultTimeout(6500)
    await page.clock.install()
    const reads = []
    const patches = []
    const epochs = { east: 'east-1', west: 'west-1' }
    const targetOf = (request) => new URL(request.url()).pathname.split('/')[4]
    await page.route('**/api/v2/targets/*/credentials', (route) =>
      route.fulfill({ json: { active: null, candidate: null } }),
    )
    await page.route('**/api/v2/targets/*/status', (route) => {
      const targetId = targetOf(route.request())
      const connectionEpoch = epochs[targetId]
      return route.fulfill({
        json: {
          targetId,
          connectionEpoch,
          state: connectionEpoch ? 'online' : 'offline',
          binding: { linuxUser: targetId, address: '192.0.2.42', port: 22, hostFingerprint: 'fixture' },
        },
      })
    })
    await page.route('**/api/v2/targets/*/plan-tool*', (route) => {
      const request = route.request()
      const targetId = targetOf(request)
      if (request.method() === 'GET') {
        const epoch = new URL(request.url()).searchParams.get('epoch')
        reads.push([targetId, epoch])
        const enabled = patches.length > 0
        const revision = (enabled ? 'c' : targetId === 'east' ? 'a' : 'b').repeat(64)
        return route.fulfill({
          json: { targetId, epoch, enabled, effective: enabled, writable: true, reason: null, revision },
        })
      }
      assert.equal(request.method(), 'PATCH')
      const { operationId, ...body } = request.postDataJSON()
      assert.ok(operationId)
      patches.push({ targetId, ...body })
      return route.fulfill({
        json: {
          targetId,
          threadId: null,
          operationId,
          action: 'plan_tool',
          state: 'confirmed',
          reviewed: false,
          updatedAt: 1,
        },
      })
    })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    await page.setViewportSize({ width: 375, height: 760 })
    const details = page.getByRole('dialog', { name: '连接详情', exact: true })
    const action = (name) => details.getByRole('button', { name, exact: true })
    const settings = details.getByText('计划工具设置', { exact: true })
    const open = async (target) => {
      await page
        .locator('[data-environment-id="' + target + '"]')
        .getByRole('button', { name: '详情', exact: true })
        .click()
      await settings.waitFor()
      assert.equal(await action('确认开启').count(), 0)
    }
    await open('east')
    assert.deepEqual(reads, [])
    await settings.click()
    await action('开启计划工具').click()
    await action('取消').click()
    await action('开启计划工具').click()
    await action('确认开启').waitFor()
    await action('关闭连接详情').click()
    await open('west')
    assert.deepEqual(reads, [['east', 'east-1']])
    await settings.click()
    await details.getByText('west@192.0.2.42 · 系统账号').waitFor()
    await action('开启计划工具').click()
    const confirm = action('确认开启')
    await confirm.waitFor()
    // A new SSH connection to the same account must discard the old confirmation.
    epochs.west = 'west-2'
    await page.clock.runFor(10001)
    await confirm.waitFor({ state: 'detached' })
    assert.deepEqual(patches, [])
    await settings.click()
    await action('开启计划工具').click()
    assert.deepEqual(patches, [])
    await confirm.evaluate((el) => {
      el.click()
      el.click()
    })
    await details.getByText(/账号配置已保存/).waitFor()
    assert.deepEqual(reads, [
      ['east', 'east-1'],
      ['west', 'west-1'],
      ['west', 'west-2'],
      ['west', 'west-2'],
    ])
    await action('关闭计划工具').click()
    await action('确认关闭').waitFor()
    epochs.west = null
    controls.setTargetConnection('west', 'offline')
    await page.clock.runFor(10001)
    await details.locator('.connection-detail-state[data-state="offline"]').waitFor()
    assert.equal(await settings.count(), 0)
    assert.equal(await action('确认关闭').count(), 0)
    assert.deepEqual(patches, [
      {
        targetId: 'west',
        enabled: true,
        connectionEpoch: 'west-2',
        confirmed: true,
        expectedRevision: 'b'.repeat(64),
      },
    ])
    assert.deepEqual(commandWrites, [])
    assert.deepEqual(lifecycleWrites, [])
  })
})

test('INT-016: an imported connection without proof stays offline until the owner reconnects', () =>
  loggedIn(async ({ page, controls, targets }) => {
    let attempts = 0
    targets.find((item) => item.id === 'west').lastVerifiedAt = 1700000000
    controls.setTargetConnection('west', 'offline')
    await assertAccountConnection(page, 'online')
    await page.route('**/targets/west/status', (route) =>
      route.fulfill({
        json: {
          targetId: 'west',
          state: 'offline',
          manuallyDisconnected: false,
          errorCode: 'import_verification_required',
          binding: { linuxUser: 'fixture', address: '192.0.2.42', port: 22 },
        },
      }),
    )
    await page.route('**/targets/west/connect', (route) => {
      attempts++
      return route.abort()
    })
    await page.getByRole('button', { name: '连接管理', exact: true }).click()
    const text = '导入后需验证此连接'
    const row = page.locator('[data-environment-id="west"]')
    await row.getByText(text, { exact: true }).waitFor({ timeout: 5000 })
    await row.getByRole('button', { name: '详情', exact: true }).click()
    await page
      .getByRole('dialog', { name: '连接详情' })
      .getByText(text, { exact: true })
      .waitFor({ timeout: 5000 })
    assert.equal(attempts, 0)
  }))
