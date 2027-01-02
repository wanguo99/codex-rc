import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, exact, dialog, selectActive } from './plan_fixture.mjs'

async function run(page, writes, activate) {
  const { path, requests, read } = await selectActive(page, activate)
  const menu = dialog(page, '会话管理')
  const panel = dialog(page, '子智能体')
  await activate(button(page, '当前会话更多操作'))
  const region = menu.getByRole('region', { name: '常用操作', exact: true })
  const data = await read('children', () => activate(button(region, '子智能体')))
  const text = exact(panel, '当前后台无法提供子智能体信息。')
  await text.waitFor()
  check(
    'W19-077',
    data.thread.attached &&
      data.children === null &&
      (await text.isVisible()) &&
      !(await panel.getByText(/暂无子智能体/).count()) &&
      !(await panel.locator('.agent-row').count()) &&
      !requests.some((q) => q.url().startsWith(path + '/children/')) &&
      !writes.some((url) => url.startsWith(path + '/') && !url.startsWith(path + '/reading?')),
    'H088 对已接入会话未返回子关系，提示无法提供信息。未显示空列表说明或读取子对话，没有会话写入',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
