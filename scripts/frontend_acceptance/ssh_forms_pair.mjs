// Compare the outgoing shape with fresh per-target secrets in memory only.
// The three peers are manually disconnected before each sign-in.
import assert from 'node:assert/strict'
import { button, field, fixture, pair, check } from './registry_fixture.mjs'
import { connections, hidden, list, once } from './ssh_detail.mjs'

const methods = { typed: 'password', temporary: 'private_key', saved: 'saved_password' }
const operations = new Set()
async function exercise(keyboard) {
  let allow
  const permit = (r) => !!allow && allow(r)
  await fixture(
    keyboard,
    async (page, writes, activate) => {
      await page.addInitScript(() => {
        const send = window.fetch
        window.fetch = function (request, init) {
          if (init?.method === 'POST' && String(request).endsWith('/connect')) {
            queueMicrotask(() => {
              const form = document.querySelector('.connection-auth-form')
              window.sentClear =
                !!form && [...form.querySelectorAll('textarea,input[type=password]')].every((e) => !e.value)
            })
          }
          return send.call(this, request, init)
        }
      })
      const { who, targets, shortcut, detail, panel, close } = await connections(page, activate)
      assert.ok(targets.length === 3 && targets.every(({ target }) => target.connectionState === 'offline'))
      await activate(shortcut)
      await panel.locator('.environment-card').first().waitFor()
      assert.equal(await page.getByRole('dialog').count(), 1)
      await page.keyboard.press('Escape')
      await hidden(panel)
      check(
        keyboard ? 'W06-173' : 'W06-004',
        (await shortcut.evaluate((el) => el === document.activeElement)) && writes.length === 1,
        '三个设备均手动断开，从空态进入管理后退出，焦点回原入口，无新增或重连',
      )
      await activate(shortcut)
      const select = detail.getByLabel('SSH 认证方式')
      const submit = button(detail, '验证并连接')
      for (const [index, { root, host, open, disconnect, card, target }] of targets.entries()) {
        const { live, keys } = await open()
        const revision = keys.savedPassword?.revision
        assert.ok(live.manuallyDisconnected && revision)
        await detail.getByText('使用服务端已加密保存的密码，无需重新输入。').waitFor()
        check(
          'W06-087',
          (await select.inputValue()) === 'saved_password' && !keys.active,
          '首次读取已保存密码，自动选用服务端保存的版本',
        )
        const method = methods[host.label]
        const connect = root + '/connect'
        let trigger = submit
        if (method !== 'saved_password') await select.selectOption(method)
        if (method === 'password') {
          trigger = field(detail, 'SSH 密码')
          await trigger.fill(host.password)
          assert.ok(!(await field(detail, '记住 SSH 密码（加密保存）').isChecked()))
        } else if (method === 'private_key') {
          await field(detail, 'OpenSSH Ed25519 私钥').fill(host.privateKey)
          trigger = field(detail, '私钥解密口令（可选）')
          await trigger.fill(host.passphrase)
        }
        let sent = false
        allow = (r) => {
          if (r.method() !== 'POST' || r.url() !== connect || sent) return false
          const data = r.postDataJSON()
          const { operationId, ...rest } = data
          const valid =
            method === 'password'
              ? rest.password === host.password && rest.remember === false
              : method === 'private_key'
                ? rest.privateKey === host.privateKey && rest.passphrase === host.passphrase
                : rest.revision === revision
          if (
            !valid ||
            !operationId ||
            operations.has(operationId) ||
            rest.method !== method ||
            Object.keys(rest).length !== (method === 'saved_password' ? 2 : 3)
          )
            return false
          operations.add(operationId)
          sent = true
          return true
        }
        const changed = page
          .waitForResponse(async (r) => {
            if (r.url() !== list || !r.ok()) return false
            const snapshot = await r.json().catch(() => null)
            return (
              snapshot?.items.some((item) => item.id === target.id && item.connectionState === 'online') ===
              true
            )
          })
          .catch(() => null)
        const [res] = await Promise.all([
          once(page, connect, 'POST'),
          keyboard ? trigger.press('Enter') : activate(submit),
        ])
        const reply = await res.json()
        const cleared = await page.evaluate(() => {
          const result = window.sentClear
          delete window.sentClear
          return result
        })
        await card.locator('.device-state[data-state="online"]').waitFor()
        await detail.locator('.connection-detail-state[data-state="online"]').waitFor()
        const sentId = res.request().postDataJSON().operationId
        const id = (keyboard ? ['W06-103', 'W06-104', 'W06-105'] : ['W06-099', 'W06-100', 'W06-101'])[index]
        const proof = ['输入密码，不替换已保存密码', '临时加密私钥与解密口令', '已保存密码的当前修订'][index]
        check(
          id,
          sent &&
            cleared &&
            res.ok() &&
            (await res.request().headerValue('x-rc-device')) === who.deviceId &&
            reply.operationId.replaceAll('-', '') === sentId.replaceAll('-', '') &&
            reply.targetId === target.id &&
            ['connecting', 'online'].includes(reply.state) &&
            writes.filter((url) => url === connect).length === 1,
          (keyboard ? '回车' : '点击') +
            '提交' +
            proof +
            '，请求发出后首个微任务表单明文已清空，操作号唯一，设备绑定匹配且已在线',
        )
        const refreshed = await (await changed).json()
        check(
          'W06-044',
          refreshed.items.some(
            (item) => item.id === target.id && ['connecting', 'online'].includes(item.connectionState),
          ),
          '显式认证改变状态后，刷新当前设备清单，在线卡片与连接详情一致',
        )
        await close()
        // Wait for the corresponding read-only catalog snapshot to settle
        // before explicitly disconnecting the fixture again.
        await page
          .locator('.thread-row')
          .filter({ hasText: host.label + ' current' })
          .waitFor({ state: 'attached' })
        if (!keyboard) {
          allow = (r) =>
            r.url() === root + '/disconnect' && r.method() === 'POST' && !!r.postDataJSON().connectionEpoch
          await disconnect()
        }
        allow = null
      }
    },
    permit,
  )
}
await pair(async () => {
  await exercise(false)
  await exercise(true)
})
