// Observe only the synthetic reader's authorized menu. The local clipboard
// double compares the value in memory without exporting or executing it.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  origin,
  button,
  narrow,
  password,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { observe } from './copy_observer.mjs'
const reader = readerAccess()

async function run(page, writes, activate) {
  const list = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const actor = await login(page, 'admin', password, activate)
  const [target] = (await (await list).json()).items
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  assert.ok(target.manageable && thread)
  reader.select(base, thread)
  await activate(row.locator('.thread-row'))
  await page.getByLabel('会话消息输入', { exact: true }).waitFor()
  await page.evaluate(observe, { base, thread })
  await activate(button(page, '当前会话更多操作'))
  const dialog = page.getByRole('dialog', { name: '会话管理', exact: true })
  const common = dialog.getByRole('region', { name: '常用操作', exact: true })
  const action = button(common, '复制终端恢复命令')
  await action.waitFor()
  for (const fault of [null, 'seconds', 'date']) {
    await page.evaluate((v) => window.startCopy(v), fault)
    const [verified] = await Promise.all([page.waitForResponse(auth + 'session'), activate(action)])
    await page.waitForFunction(() => window.copyObservation().copies > 0)
    await dialog.getByText('已复制终端恢复命令', { exact: true }).waitFor()
    const observed = await page.evaluate(() => window.copyObservation())
    const valid =
      verified.ok() &&
      (await verified.json()).deviceId === actor.deviceId &&
      observed.copies === 1 &&
      observed.correct &&
      observed.consistent &&
      (await dialog.isVisible()) &&
      writes.every((w) => w === auth + 'login' || w.startsWith(base + '/'))
    if (!fault) {
      check(
        narrow ? 'W07-164' : 'W07-147',
        valid && observed.events.join() === 'status,pending,identity,copy',
        '在当前合成 Linux 会话的常用区点击复制，依次读取 H079、H070 并验证同设备 H027，内存剪贴板一次收到对应固定端点与原会话编号，显示确认并保留菜单。没有执行命令',
      )
    } else {
      check(
        fault === 'seconds' ? 'W22-167' : 'W22-168',
        valid &&
          observed.events.join() === 'status,busy,pending,identity,copy' &&
          observed.expected > 0 &&
          observed.expected <= 3000 &&
          observed.waited >= observed.expected - 100,
        '浏览器将本次 H070 的首个真实回包替换为带' +
          (fault === 'seconds' ? '十进制秒数' : 'HTTP 日期') +
          '的 429，等到指定间隔后仅重取一次，真实原代次回包、身份复核和一次内存复制完成。未触发服务实际限流',
      )
    }
  }
}
await pair(() => fixture(narrow, run, reader.permit))
