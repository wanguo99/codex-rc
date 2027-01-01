import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, exact, dialog, signal, rust, selectActive } from './plan_fixture.mjs'
async function run(page, writes, activate) {
  const { path, raw, requests, read, target, epoch, deviceId } = await selectActive(page, activate)
  await activate(button(page, '当前会话更多操作'))
  const group = dialog(page, '会话管理').getByRole('region', { name: '常用操作', exact: true })
  const data = await read('children', () => activate(button(group, '子智能体')))
  const panel = dialog(page, '子智能体')
  const entry = panel.locator('.agent-row')
  const refresh = button(panel, '刷新')
  const readOnly = () =>
    !writes.some((url) => url.startsWith(path + '/') && !url.startsWith(path + '/reading?'))
  const count = () => requests.filter((r) => r.url().startsWith(path + '/children/')).length
  if (rust) {
    await exact(panel, '当前后台无法提供子智能体信息。').waitFor()
    check(
      'FE8.Rust.empty',
      data.children === null && !(await entry.count()) && !count() && readOnly(),
      'Rust 无子项关系，未出现对话入口，也未向空编号发出查询',
    )
    return
  }
  await entry.getByText('异常 ›', { exact: true }).waitFor()
  const child = data.children.items[0]
  const url =
    path + '/children/' + encodeURIComponent(child.id) + '/transcript?epoch=' + encodeURIComponent(epoch)
  const [response] = await Promise.all([page.waitForResponse(url), activate(entry)])
  const page1 = await response.json()
  const empty = exact(panel, '暂无可显示的消息')
  await empty.waitFor()
  check(
    'W19-091',
    response.ok() &&
      response.request().method() === 'GET' &&
      response.request().headers()['x-rc-device'] === deviceId &&
      child.parentId === raw &&
      child.status === 'systemError' &&
      page1.epoch === epoch &&
      page1.threadId === child.id &&
      page1.targetId === target &&
      (await exact(panel, '只读对话').isVisible()) &&
      (await panel.locator('.task-title p').innerText()) === child.title &&
      !(await panel.locator('input,textarea').count()) &&
      count() === 1 &&
      readOnly(),
    '父项核验后点选异常子任务，只查对应设备、父子与代次的对话。未切换工作台或唤醒子会话',
  )
  check(
    'W19-096',
    !page1.turns.length &&
      !page1.nextCursor &&
      (await empty.isVisible()) &&
      (await refresh.isEnabled()) &&
      !(await panel.locator('article').count()) &&
      readOnly(),
    '已成功读到无轮次的子对话，空态清晰，无可翻页记录',
  )
  await signal('retire')
  const gate = Promise.withResolvers()
  const notified = Promise.withResolvers()
  await page.route(
    url,
    async (r) => {
      const res = await r.fetch({ maxRedirects: 0 })
      notified.resolve()
      await gate.promise
      await r.fulfill({ response: res })
    },
    { times: 1 },
  )
  const done = page.waitForResponse(url)
  await activate(refresh)
  await notified.promise
  let pending
  try {
    pending = (await refresh.isDisabled()) && (await exact(panel, '正在处理…').isVisible())
  } finally {
    gate.resolve()
  }
  const denied = await done
  const alert = panel.getByRole('alert').first()
  await alert.waitFor()
  check(
    'W19-050',
    pending &&
      [403, 404].includes(denied.status()) &&
      !!(await alert.innerText()).trim() &&
      !(await exact(panel, '正在处理…').count()) &&
      count() === 2 &&
      readOnly(),
    '暂缓交付 H084，处理中刷新禁用。派生关系撤销后真实拒绝，清除等待提示，告警可见且未重发',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
