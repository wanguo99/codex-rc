import assert from 'node:assert/strict'
import { api, mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import { open, permit, selected, epoch } from './delivery_fixture.mjs'

let single
function allow(req) {
  if (req.method() !== 'POST') return permit(req)
  if (
    !single ||
    req.url() !== single.url ||
    req.headers()['x-rc-device'] !== single.device ||
    req.headers()['x-rc-file-name'] !== 'fixture.txt' ||
    req.headers()['content-type'] !== 'application/octet-stream'
  )
    return false
  single = null
  return true
}

async function run(page, writes, activate) {
  const phone = page.viewportSize(),
    wide = { width: 1200, height: 800 }
  assert.ok(narrow && phone.width === 390 && phone.height === 844)
  let limits = false
  await page.route(
    api + 'deployment',
    async (route) => {
      const res = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      const data = await res.json()
      if (
        !res.ok() ||
        !data.messageLimits ||
        data.messageLimits.textFileBytes <= 5 ||
        data.messageLimits.projectFileBytes <= 24
      )
        return route.abort()
      limits = true
      await route.fulfill({
        json: { ...data, messageLimits: { ...data.messageLimits, textFileBytes: 5, projectFileBytes: 24 } },
      })
    },
    { times: 1 },
  )
  const { session, input, control, writes: messages } = await open(page, activate)
  const url = selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch)
  const uploads = () => writes.filter((u) => u === url).length
  await activate(button(page, '返回会话列表'))
  const chat = page.locator('main.chat')
  await chat.waitFor({ state: 'hidden' })
  await page.setViewportSize(wide)
  await input.waitFor()
  const [choice] = await Promise.all([page.waitForEvent('filechooser'), activate(button(page, '添加附件'))])
  const file = { name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.alloc(9, 97) }
  await choice.setFiles(file)
  const offer = page.getByRole('dialog', { name: '附件超限' })
  await offer.waitFor()
  const directory = await offer.locator('code').innerText()
  assert.ok(
    limits &&
      directory === '/workspace' &&
      (await offer.locator('li').count()) === 1 &&
      (await offer.locator('li').innerText()).includes(file.name),
  )
  await page.setViewportSize(phone)
  await chat.waitFor({ state: 'hidden' })
  const confirm = button(offer, '上传原文件')
  assert.ok(
    (await confirm.isEnabled()) && (await offer.locator('code').innerText()) === directory && !uploads(),
  )
  single = { url, device: session.deviceId }
  const posted = page.waitForResponse(url)
  await activate(confirm)
  const response = await posted
  const data = await response.json()
  await offer.waitFor({ state: 'detached' })
  const status = page.locator('main.chat [role="status"]').filter({ hasText: file.name })
  await status.waitFor({ state: 'attached' })
  const hidden = !(await status.isVisible()) && !(await chat.isVisible())
  await page.setViewportSize(wide)
  await status.waitFor()
  const unchanged =
    hidden &&
    !single &&
    !messages.length &&
    uploads() === 1 &&
    control.thread.id === (await page.locator('.thread-entry.selected').getAttribute('data-thread-id')) &&
    (await input.inputValue()) === '' &&
    !(await offer.count())
  if (mode === 'python') {
    check(
      'W16-238',
      unchanged &&
        response.status() === 201 &&
        data.name === file.name &&
        data.size === file.buffer.length &&
        (await status.innerText()) === '已上传到工程目录 · fixture.txt',
      '窄屏返回列表后加宽，受控收紧 H028 附件上限并打开转存。缩回列表，确认目录未变后轻点上传原件。真实 H101 201，原聊天提示隐藏直至再次加宽，临时 SFTP 内容一致，无发送消息',
    )
  } else {
    check(
      'W16-238.blocked',
      unchanged &&
        response.status() === 422 &&
        response.headers()['x-rc-stub'] === 'true' &&
        data.code === 'NOT_IMPLEMENTED' &&
        data.phase === 'before_dispatch' &&
        (await status.innerText()).startsWith('已完成 0/1，已停止 · fixture.txt · '),
      '同样的宽窄切换，H101 真实 422 占位拒绝。加宽后仅原聊天显示停止，无 SFTP 文件及消息派发',
    )
  }
}
await pair(() => fixture(narrow, run, allow))
