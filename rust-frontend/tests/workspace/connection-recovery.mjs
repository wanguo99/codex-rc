import assert from 'node:assert/strict'
import test from 'node:test'
import { button, connectionPanel, dialog, field, stub } from './connection-panel.mjs'
import { loginWorkspace } from './login.mjs'
import { withWorkspaceFixture } from './fixture.mjs'

const focus = async (locator) => locator.evaluate((el) => el === document.activeElement)
const touch = (run) =>
  withWorkspaceFixture(
    async (context) => {
      await loginWorkspace(context)
      await run(context)
      assert.equal(context.controls.mostSockets, 1)
    },
    { hasTouch: true },
  )

test('W06-028–035 only a current snapshot permits one shared disconnect', () =>
  connectionPanel(async ({ page, card, status, hooks, writes, reads }) => {
    const trigger = button(card, '断开')
    const confirm = dialog(page, '断开连接')
    const cancel = button(confirm, '取消')
    const accept = button(confirm, '断开连接')
    await button(page, '连接管理').click()
    await trigger.click()
    await confirm.waitFor()
    assert.match(await confirm.innerText(), /断开所有页面.*Codex 任务继续运行/)
    assert.equal(reads.status, 1)
    assert.equal(writes.length, 0)
    await cancel.press('Shift+Tab')
    assert.ok(await focus(accept))
    await page.keyboard.press('Tab')
    assert.ok(await focus(cancel))
    await page.keyboard.press('Escape')
    await confirm.waitFor({ state: 'detached' })
    assert.ok(await focus(trigger))
    assert.equal(writes.length, 0)
    await trigger.click()
    await cancel.click()
    assert.equal(writes.length, 0)
    await trigger.click()
    await confirm.waitFor()
    await page.mouse.click(3, 3)
    await confirm.waitFor({ state: 'detached' })
    assert.equal(writes.length, 0)
    status.connectionEpoch = null
    await trigger.click()
    await card.getByText(/连接已变化/).waitFor()
    assert.equal(await confirm.count(), 0)
    assert.equal(writes.length, 0)
    status.connectionEpoch = 'first'
    const sent = []
    hooks.write = ({ path }, body) => {
      sent.push([path, body])
      return { json: { ...status, connectionEpoch: 'second' } }
    }
    await trigger.click()
    await accept.click()
    await card.getByText(/连接已变化/).waitFor()
    assert.deepEqual(sent, [['/disconnect', { connectionEpoch: 'first' }]])
    assert.ok(await trigger.isEnabled())
    assert.equal(await confirm.count(), 0)
    status.connectionEpoch = 'second'
    await trigger.click()
    await confirm.waitFor()
    assert.equal(reads.status, 6)
    assert.equal(writes.length, 1)
    await cancel.click()
  }, 'online'))

test('W06-025/027 quick reconnect never treats a stub or generic conflict as a request for secrets', () =>
  connectionPanel(async ({ page, card, hooks, writes, details, close, reads }) => {
    const trigger = button(card, '连接')
    const unavailable = { code: 'SAVED_SSH_CREDENTIALS_UNAVAILABLE', detail: '合成凭据需重填' }
    const responses = [
      { ...stub, status: 409, json: unavailable },
      { status: 405, json: unavailable },
      { status: 409, json: { detail: '普通冲突' } },
      { status: 409, json: unavailable },
    ]
    hooks.write = () => responses.shift()
    await button(page, '连接管理').click()
    for (const message of ['当前服务暂不支持此操作。', '当前服务暂不支持此操作。', '普通冲突']) {
      await Promise.all([page.waitForResponse('**/east/reconnect'), trigger.click()])
      await card.getByText(message).waitFor()
      assert.equal(await details.count(), 0)
      assert.equal(reads.credentials, 0)
    }
    await trigger.click()
    await details.getByRole('alert').waitFor()
    assert.equal(
      await details.getByRole('alert').textContent(),
      unavailable.detail + '（操作 ID：' + writes.at(-1).operationId + '）',
    )
    assert.equal(await field(details, 'SSH 密码').inputValue(), '')
    await close.click()
    await details.waitFor({ state: 'detached' })
    assert.ok(await focus(trigger))
    assert.equal(writes.length, 4)
    assert.ok(
      writes.every(
        ({ path, method, keys, operationId }) =>
          path === '/reconnect' && method === 'POST' && keys.join() === 'operationId' && operationId,
      ),
    )
    assert.equal(new Set(writes.map((x) => x.operationId)).size, 4)
  }))

test('W06-026/045/051–055/061 waiting allows manual reconnect, other connecting stages only allow disconnect', () =>
  connectionPanel(async ({ page, status, card, details, open, close, hooks, reads, writes }) => {
    await page.clock.install()
    Object.assign(status, { progress: 'waiting', connectionEpoch: 'pending' })
    await open()
    const stage = details.locator('.connection-detail-state strong')
    await stage.waitFor()
    assert.equal(await stage.textContent(), '等待设备上线')
    await close.click()
    const reconnect = button(card, '连接')
    assert.ok(await reconnect.isEnabled())
    assert.ok(await button(card, '断开').isEnabled())
    hooks.write = ({ operationId }) => {
      Object.assign(status, { progress: 'checking', operationId })
      return { status: 202, json: status }
    }
    await Promise.all([page.waitForResponse('**/east/reconnect'), reconnect.click()])
    await card.locator('button[aria-haspopup]:enabled').waitFor()
    assert.equal(writes.length, 1)
    assert.ok(await reconnect.isDisabled())
    assert.ok(await button(card, '断开').isEnabled())
    const before = reads.status
    await Promise.all([page.waitForResponse('**/east/status'), page.clock.fastForward(800)])
    assert.equal(reads.status, before + 1)
    await open()
    await details.getByText('SSH 已连接，正在检查 Codex').waitFor()
    assert.equal(await stage.textContent(), 'SSH 已连接，正在检查 Codex')
    for (const [progress, errorCode, text] of [
      ['starting', null, '正在启动 Codex'],
      [null, 'ssh_connection', '正在自动恢复'],
      [null, null, '正在连接'],
    ]) {
      Object.assign(status, { progress, errorCode })
      await Promise.all([page.waitForResponse('**/east/status'), page.clock.fastForward(800)])
      await details.getByText(text, { exact: true }).waitFor()
      assert.equal(await stage.textContent(), text)
      if (errorCode) assert.match(await details.innerText(), /正在使用此前验证并保存的凭据恢复连接/)
    }
    assert.equal(writes.length, 1)
  }, 'connecting'))

test('W06-083–086 wait for a matched policy and next revision before changing the selection', () =>
  connectionPanel(async ({ status, hooks, details, open, writes }) => {
    Object.assign(status, { recoveryPolicy: 'legacy', recoveryRevision: 0 })
    const sent = []
    let index = 0
    const release = Promise.withResolvers()
    const pending = Promise.withResolvers()
    hooks.write = async ({ path, method }, body) => {
      sent.push([path, method, body])
      const json = { ...status, recoveryPolicy: body.policy, recoveryRevision: body.expectedRevision + 1 }
      switch (++index) {
        case 1:
          pending.resolve()
          await release.promise
          return { ...stub, json }
        case 2:
          return { status: 409, json: { detail: '合成策略冲突' } }
        case 3:
          return { json: { ...json, recoveryRevision: 0 } }
        case 4:
          return { json: { ...json, recoveryPolicy: 'disabled' } }
      }
      Object.assign(status, json)
      return { json }
    }
    await open()
    const policy = details.locator('.recovery-policy')
    await policy.waitFor()
    assert.ok(await policy.locator('option[value=enabled]').isEnabled())
    try {
      await policy.selectOption('enabled')
      await pending.promise
      assert.equal(await policy.inputValue(), 'legacy')
      assert.ok(await policy.isDisabled())
    } finally {
      release.resolve()
    }
    const alert = details.getByRole('alert')
    for (const [i, message] of [
      '当前服务暂不支持此操作。',
      '合成策略冲突',
      '响应无效，请刷新核对。',
      '响应无效，请刷新核对。',
    ].entries()) {
      if (i) await policy.selectOption('enabled')
      await alert.filter({ hasText: message }).waitFor()
      assert.equal(await policy.inputValue(), 'legacy')
      assert.equal(writes.length, i + 1)
    }
    for (const value of ['enabled', 'disabled', 'legacy']) {
      await policy.selectOption(value)
      await details.locator('option[value="' + value + '"]:checked').waitFor({ state: 'attached' })
      assert.equal(await policy.inputValue(), value)
      assert.equal(await alert.count(), 0)
    }
    assert.deepEqual(
      sent,
      ['enabled', 'enabled', 'enabled', 'enabled', 'enabled', 'disabled', 'legacy'].map((policy, i) => [
        '/recovery',
        'POST',
        { policy, expectedRevision: Math.max(0, i - 4), connectionEpoch: 'east-epoch' },
      ]),
    )
  }, 'online'))

test('W06-060/086 an explicit stop survives list refresh and reads, offline may disable but cannot opt in', () =>
  connectionPanel(async ({ page, status, hooks, writes, details, panel, open, close, reads }) => {
    await page.clock.install()
    Object.assign(status, {
      manuallyDisconnected: true,
      errorCode: 'ssh_connection',
      recoveryPolicy: 'legacy',
      recoveryRevision: 4,
    })
    await open()
    const policy = details.locator('.recovery-policy')
    await policy.waitFor()
    assert.match(await details.innerText(), /已手动断开，请手动连接/)
    assert.doesNotMatch(await details.innerText(), /无法连接 SSH 服务|正在使用此前/)
    assert.ok(await policy.locator('option[value=enabled]').isDisabled())
    // Forcing a DOM change must not bypass the disabled choice.
    await policy.evaluate((el) => {
      el.value = 'enabled'
      el.dispatchEvent(new Event('change'))
    })
    assert.equal(await policy.inputValue(), 'legacy')
    assert.equal(writes.length, 0)
    const sent = []
    hooks.write = ({ path }, body) => {
      sent.push([path, body])
      Object.assign(status, { recoveryRevision: 5, recoveryPolicy: 'disabled' })
      return { json: status }
    }
    await policy.selectOption('disabled')
    await policy.locator('option[value=disabled]:checked').waitFor({ state: 'attached' })
    await close.click()
    await Promise.all([page.waitForResponse('**/api/v2/targets'), button(panel, '刷新连接列表').click()])
    await open()
    await policy.waitFor()
    assert.equal(await policy.inputValue(), 'disabled')
    assert.match(await details.innerText(), /已手动断开，请手动连接/)
    await Promise.all([page.waitForResponse('**/east/status'), page.clock.fastForward(10100)])
    assert.ok(reads.status >= 3)
    assert.deepEqual(sent, [
      ['/recovery', { policy: 'disabled', expectedRevision: 4, connectionEpoch: null }],
    ])
    assert.equal(writes.length, 1)
  }))

test('W06-136–146 touch confirmation, one write per action, diagnostics, teardown and backdrop', () =>
  connectionPanel(
    async ({ page, status, controls, hooks, reads, writes, card, panel, details, close }) => {
      await page.setViewportSize({ width: 390, height: 812 })
      await page.locator('.workspace.mobile-layout').waitFor()
      await button(page, '展开导航侧栏').tap()
      await button(page, '连接管理').tap()
      const ask = button(card, '断开')
      const confirm = dialog(page, '断开连接')
      const bodies = []
      hooks.write = ({ path, operationId }, body) => {
        const stop = path === '/disconnect'
        bodies.push(body)
        Object.assign(status, {
          state: stop ? 'offline' : 'online',
          manuallyDisconnected: stop,
          connectionEpoch: stop ? null : 'mobile-next',
          operationId: operationId ?? null,
        })
        controls.setTargetConnection('east', status.state)
        return { json: status }
      }
      for (const [index, gesture] of ['取消', '背景', '断开连接'].entries()) {
        await ask.tap()
        await confirm.waitFor()
        assert.equal(reads.status, index + 1)
        assert.match(await confirm.innerText(), /断开所有页面.*Codex 任务继续运行/)
        if (gesture === '背景') await page.touchscreen.tap(3, 3)
        else await button(confirm, gesture).tap()
        await confirm.waitFor({ state: 'detached' })
        if (index < 2) assert.deepEqual(writes, [])
      }
      await card.locator('.device-state[data-state=offline]').waitFor()
      assert.deepEqual(bodies, [{ connectionEpoch: 'east-epoch' }])
      assert.ok(await ask.isDisabled())
      const detail = button(card, '详情')
      await detail.tap()
      await details.getByText(/已手动断开/).waitFor()
      assert.equal(reads.status, 4)
      assert.equal(reads.credentials, 1)
      const summary = details.locator('.connection-diagnostics summary')
      await summary.tap()
      const stages = details.locator('.connection-diagnostics dd:visible')
      assert.equal(await stages.count(), 4)
      assert.equal((await stages.nth(0).boundingBox()).x, (await stages.nth(1).boundingBox()).x)
      for (const control of [close, button(details, '验证并连接')]) {
        const box = await control.boundingBox()
        assert.ok(box.width >= 44 && box.height >= 44)
      }
      await summary.tap()
      assert.equal(await stages.count(), 0)
      await field(details, 'SSH 密码').fill('synthetic-touch')
      await close.tap()
      await details.waitFor({ state: 'detached' })
      assert.ok(await panel.isVisible())
      await detail.tap()
      assert.equal(await field(details, 'SSH 密码').inputValue(), '')
      await page.touchscreen.tap(3, 3)
      await details.waitFor({ state: 'detached' })
      assert.ok(await panel.isVisible())
      assert.equal(writes.length, 1)
      await button(card, '连接').tap()
      await card.locator('.device-state[data-state=online]').waitFor()
      assert.deepEqual(
        writes.map((x) => [x.method, x.path]),
        [
          ['POST', '/disconnect'],
          ['POST', '/reconnect'],
        ],
      )
      assert.deepEqual(writes[1].keys, ['operationId'])
      assert.ok(writes[1].operationId)
      assert.ok(await ask.isEnabled())
    },
    'online',
    touch,
  ))

test('W06-035 a fresh disconnect confirmation survives the same target being verified again', () =>
  connectionPanel(async ({ page, card, status, hooks, writes, reads }) => {
    const trigger = button(card, '断开')
    const confirm = dialog(page, '断开连接')
    const accept = button(confirm, '断开连接')
    const epochs = []
    hooks.write = ({ path }, body) => {
      assert.equal(path, '/disconnect')
      epochs.push(body.connectionEpoch)
      return { status: 409, json: { detail: '连接已变化，请重新确认。' } }
    }
    await button(page, '连接管理').click()
    await trigger.click()
    await confirm.waitFor()
    status.connectionEpoch = 'new-epoch'
    status.lastVerifiedAt = 2
    await accept.click()
    await card.getByText(/连接已变化/).waitFor()
    assert.deepEqual(epochs, ['east-epoch'])
    // Re-reading the replacement epoch also re-publishes the same target ID.
    const next = page.waitForResponse('**/api/v2/targets')
    await trigger.click()
    await next
    await confirm.waitFor()
    assert.equal(reads.status, 2)
    assert.equal(writes.length, 1)
    await accept.click()
    await card.getByText(/连接已变化/).waitFor()
    assert.deepEqual(epochs, ['east-epoch', 'new-epoch'])
  }, 'online'))

test('W06-050 a same-target status refresh preserves the unsubmitted label', () =>
  connectionPanel(async ({ page, status, open, details, close, writes }) => {
    await page.clock.install()
    await open()
    await button(details, '改名').click()
    const input = field(details, '连接显示名')
    await input.fill('仍在编辑')
    status.lastVerifiedAt = 5
    await Promise.all([
      page.waitForResponse('**/east/status'),
      page.waitForResponse('**/api/v2/targets'),
      page.clock.fastForward(10500),
    ])
    await page.clock.runFor(50)
    assert.equal(await input.inputValue(), '仍在编辑')
    await close.click()
    await open()
    assert.equal(await input.count(), 0)
    assert.equal(writes.length, 0)
  }, 'online'))

test('W06-050 a new target configuration revokes a stale rename draft', () =>
  connectionPanel(async ({ page, status, open, details, targets, writes }) => {
    await page.clock.install()
    await open()
    await button(details, '改名').click()
    const input = field(details, '连接显示名')
    await input.fill('旧配置的输入')
    targets.find((target) => target.id === 'east').configRevision++
    status.lastVerifiedAt = 6
    await Promise.all([
      page.waitForResponse('**/east/status'),
      page.waitForResponse('**/api/v2/targets'),
      page.clock.fastForward(10500),
    ])
    await page.clock.runFor(50)
    await input.waitFor({ state: 'detached' })
    assert.ok(await button(details, '改名').isEnabled())
    assert.equal(writes.length, 0)
  }, 'online'))
