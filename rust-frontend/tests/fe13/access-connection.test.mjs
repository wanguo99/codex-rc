import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'

const button = (container, name) => container.getByRole('button', { name, exact: true })

async function connectionCard(t) {
  const page = await component(t)
  page.setDefaultTimeout(6000)
  await page.evaluate(async () => {
    const { createApp, h, ref } = window.Vue
    const { default: Card } = await import('/src/features/connections/EnvironmentConnection.vue')
    const target = ref({
      id: 'east',
      label: '合成设备',
      connectionState: 'online',
      manageable: true,
      status: 'unconfigured',
      configRevision: 1,
    })
    const events = []
    let release
    const port = {
      status: (id) =>
        new Promise((resolve) => {
          events.push(['status', id])
          release = () =>
            resolve({ targetId: id, state: 'online', connectionEpoch: 'old-epoch', errorCode: null })
        }),
      disconnect: (id, epoch) =>
        new Promise((resolve) => {
          events.push(['disconnect', id, epoch])
          release = () =>
            resolve({
              targetId: id,
              state: 'offline',
              manuallyDisconnected: true,
              errorCode: null,
              connectionEpoch: epoch,
            })
        }),
      reconnect: (id) =>
        new Promise((resolve, reject) => {
          events.push(['reconnect', id])
          release = (failed) =>
            failed
              ? reject(new Error('合成旧配置已过期'))
              : resolve({ targetId: id, state: 'online', connectionEpoch: 'old-epoch', errorCode: null })
        }),
      failure: (cause) => ({
        message: cause.message,
        needsCredentials: cause.message === '合成旧配置已过期',
      }),
    }
    const replace = (changes) => {
      target.value = { ...target.value, ...changes }
    }
    window.card = { events, replace, finish: (failed = false) => release(failed) }
    createApp(() =>
      h(Card, {
        target: target.value,
        open: false,
        locked: false,
        port,
        onOpen: () => events.push(['details']),
        onStatus: (status) => events.push(['published', status.state]),
      }),
    ).mount('#app')
  })
  return page
}

for (const state of ['configuration', 'offline', 'offline then online']) {
  test('W06-028,034 a late status cannot authorize disconnect after ' + state + ' changes', async (t) => {
    const page = await connectionCard(t)
    const confirm = page.getByRole('dialog', { name: '断开连接' })
    await button(page, '断开').click()
    await page.evaluate(async (state) => {
      window.card.replace(
        state === 'configuration' ? { configRevision: 2, label: '另一配置' } : { connectionState: 'offline' },
      )
      await window.Vue.nextTick()
      if (state === 'offline then online') {
        window.card.replace({ connectionState: 'online' })
        await window.Vue.nextTick()
      }
      window.card.finish()
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    }, state)
    assert.equal(await confirm.count(), 0)
    assert.equal(await page.getByRole('alert').innerText(), '连接已变化，请刷新后重新确认。')
    assert.deepEqual(await page.evaluate(() => window.card.events), [['status', 'east']])
    assert.equal(await button(page, '断开').isEnabled(), state !== 'offline')
    assert.equal(await button(page, '连接').isEnabled(), state === 'offline')
  })
}

test('W06-028–031 a verified disconnect confirmation is dismissed if the target goes offline', async (t) => {
  const page = await connectionCard(t)
  await button(page, '断开').click()
  await page.evaluate(() => window.card.finish())
  const dialog = page.getByRole('dialog', { name: '断开连接' })
  await dialog.waitFor()
  await page.evaluate(async () => {
    window.card.replace({ connectionState: 'offline' })
    await window.Vue.nextTick()
  })
  assert.equal(await dialog.count(), 0)
  assert.ok(await button(page, '断开').isDisabled())
  assert.deepEqual(await page.evaluate(() => window.card.events), [['status', 'east']])
})

for (const replaced of [false, true]) {
  test('W06-034 an explicit disconnect uses only its confirmed epoch, replacement=' + replaced, async (t) => {
    const page = await connectionCard(t)
    const dialog = page.getByRole('dialog', { name: '断开连接' })
    await button(page, '断开').click()
    await page.evaluate(() => window.card.finish())
    await button(dialog, '断开连接').click()
    await page.evaluate(async (replaced) => {
      if (replaced) {
        window.card.replace({ configRevision: 2, label: '另一配置' })
        await window.Vue.nextTick()
      }
      window.card.finish()
    }, replaced)
    const before = [
      ['status', 'east'],
      ['disconnect', 'east', 'old-epoch'],
    ]
    await page.locator('.environment-card-actions button:enabled').first().waitFor()
    assert.deepEqual(
      await page.evaluate(() => window.card.events),
      replaced ? before : [...before, ['published', 'offline']],
    )
    assert.equal(await dialog.count(), 0)
    if (replaced) assert.equal(await page.getByRole('alert').innerText(), '连接已变化，请刷新后重新确认。')
    else assert.equal(await page.getByRole('alert').count(), 0)
  })
}

for (const failed of [false, true]) {
  test(
    'W06-025,027 a reconnect result cannot update a replacement configuration or open its details, failed=' +
      failed,
    async (t) => {
      const page = await connectionCard(t)
      await page.evaluate(() => window.card.replace({ connectionState: 'offline' }))
      await button(page, '连接').click()
      await page.evaluate(async (failed) => {
        window.card.replace({ configRevision: 2, label: '另一配置' })
        await window.Vue.nextTick()
        window.card.finish(failed)
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      }, failed)
      assert.deepEqual(await page.evaluate(() => window.card.events), [['reconnect', 'east']])
      assert.ok(await button(page, '连接').isEnabled())
      assert.equal(await page.getByRole('alert').innerText(), '连接已变化，请刷新后重新确认。')
    },
  )
}

for (const replacement of [false, true]) {
  test(
    'W06-034–035 a matching manual disconnect can follow an offline notification, replacement=' + replacement,
    async (t) => {
      const page = await connectionCard(t)
      await button(page, '断开').click()
      await page.evaluate(() => window.card.finish())
      await button(page.getByRole('dialog', { name: '断开连接' }), '断开连接').click()
      await page.evaluate(async (replacement) => {
        window.card.replace({ connectionState: 'offline' })
        await window.Vue.nextTick()
        if (replacement) {
          window.card.replace({ connectionState: 'online' })
          await window.Vue.nextTick()
        }
        window.card.finish()
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      }, replacement)
      const events = [
        ['status', 'east'],
        ['disconnect', 'east', 'old-epoch'],
      ]
      assert.deepEqual(
        await page.evaluate(() => window.card.events),
        replacement ? events : [...events, ['published', 'offline']],
      )
      assert.equal(await button(page, '连接').isEnabled(), !replacement)
      assert.equal(await page.getByRole('alert').count(), replacement ? 1 : 0)
    },
  )
}

for (const failed of [true, false]) {
  test(
    'W06-025,027 a same-configuration reconnect remains tied to the explicit action, failed=' + failed,
    async (t) => {
      const page = await connectionCard(t)
      await page.evaluate(() => window.card.replace({ connectionState: 'offline' }))
      await button(page, '连接').click()
      await page.evaluate(async (failed) => {
        window.card.replace({ lastVerifiedAt: 20 })
        await window.Vue.nextTick()
        window.card.finish(failed)
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      }, failed)
      assert.deepEqual(await page.evaluate(() => window.card.events), [
        ['reconnect', 'east'],
        failed ? ['details'] : ['published', 'online'],
      ])
    },
  )
}
