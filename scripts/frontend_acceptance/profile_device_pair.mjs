// Draft-only fixture. No upload, send, attachment read or shell is permitted.
import assert from 'node:assert/strict'
import {
  api,
  button,
  menu,
  profile,
  origin,
  login,
  password,
  pair,
  fixture,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { pasteImage } from '../../frontend/tests/clipboard-images.mjs'
const draft = 'temporary unsent text'
const { select, permit } = readerAccess()

async function device(page, writes, activate) {
  const first = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const identity = await login(page, 'admin', password, activate)
  const subject = (await (await first).json()).items[0]
  const target = api + 'targets/' + encodeURIComponent(subject.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const chosen = select(target, id)
  const requests = []
  page.on('request', (request) => {
    if (request.method() === 'GET' && request.url().startsWith(api + 'targets'))
      requests.push(request.url().split('?')[0])
  })
  await activate(row.locator('.thread-row'))
  const reply = page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
  await reply.waitFor()
  const input = page.getByLabel('会话消息输入', { exact: true })
  await input.fill(draft)
  // A readable page can precede verified controls. Image paste stays blocked
  // until the same control snapshot that enables file selection has arrived.
  await page.locator('.attach-button:enabled').waitFor()
  assert.equal(await input.inputValue(), draft)
  await pasteImage(input)
  const image = button(page, '预览图片 1')
  await image.waitFor()
  await activate(menu(page))
  const item = page.getByRole('menuitem', { name: '用户资料', exact: true })
  await activate(item)
  const panel = profile(page)
  const close = button(panel, '关闭用户资料')
  const clear = button(panel, '清除本设备界面数据')
  await clear.focus()
  await page.keyboard.press('Tab')
  check('W03-082', await close.evaluate((el) => document.activeElement === el), '末项 Tab 聚焦首项关闭按钮')
  await page.keyboard.press('Shift+Tab')
  check(
    'W03-083',
    await clear.evaluate((el) => document.activeElement === el),
    '首项反向 Tab 回到末项清除按钮',
  )
  async function confirm(accept) {
    let question = ''
    page.once('dialog', async (event) => {
      question = event.message()
      if (accept) await event.accept()
      else await event.dismiss()
    })
    await activate(clear)
    assert.ok(/浏览器.*缓存.*草稿.*账号已同步/.test(question))
  }
  const appearance = () =>
    page.evaluate(
      () => Object.keys(localStorage).filter((k) => k.startsWith('codex-rc.workspace.appearance.v1:')).length,
    )
  await confirm(false)
  check(
    'W03-086',
    (await input.inputValue()) === draft &&
      (await image.count()) === 1 &&
      (await appearance()) === 1 &&
      !(await panel.getByRole('status').count()),
    '确认框交代本机及同步范围，取消后保留草稿与图片',
  )
  const start = requests.length
  const [targets, active, history] = await Promise.all([
    page.waitForResponse(api + 'targets'),
    page.waitForResponse(target + '/active-threads'),
    page.waitForResponse(
      (r) =>
        r.url().startsWith(target + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'false',
    ),
    confirm(true),
  ])
  await panel.getByRole('status').filter({ hasText: '已清除本设备的工作区缓存和草稿' }).waitFor()
  const order = requests.slice(start)
  const at = (url) => order.indexOf(url)
  for (const response of [targets, active, history]) {
    assert.ok(response.ok() && (await response.request().headerValue('x-rc-device')) === identity.deviceId)
  }
  check(
    'W03-087.refresh',
    at(api + 'targets') >= 0 &&
      at(target + '/active-threads') > at(api + 'targets') &&
      at(target + '/threads') > at(target + '/active-threads') &&
      (await active.json()).loadedIds.includes(id),
    '当前设备重读授权目录，先核验活跃页及选中会话，再读取非归档历史',
  )
  check('W03-087.storage', (await appearance()) === 0, '清除前本机存在当前账号的外观缓存，完成后移除')
  await activate(close)
  await panel.waitFor({ state: 'detached' })
  await image.waitFor({ state: 'detached' })
  check(
    'W03-087',
    (await input.inputValue()) === '' &&
      !(await image.count()) &&
      (await reply.isVisible()) &&
      writes.every(
        (url) =>
          url === api + 'auth/login' ||
          url === target + '/preferences' ||
          url.startsWith(chosen + '/reading?'),
      ),
    '本机未发送文字、合成图片已移除，已授权消息保留，除登录与阅读位置标记外无写入',
  )
}
await pair(() => fixture(false, device, permit))
