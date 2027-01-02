import { button, check } from './registry_fixture.mjs'
import { scope, ids, python, task, exact, details, dialog } from './task_fixture_pair.mjs'

async function exerciseChildren(page, activate, required = false) {
  const { path, epoch, target, id } = scope
  const list = path + '/details?section=children'
  const view = dialog(page, '子智能体')
  let controlled = false
  if (python || required) {
    // The catalog rejects unknown native status values. Change only
    // two status labels at delivery. All child IDs and H084 reads are real.
    await page.route(
      list,
      async (route) => {
        const response = await route.fetch()
        const data = await response.json()
        const names = data.children.items
        controlled =
          response.ok() && names.length === 5 && names[2].status === 'idle' && names[3].status === 'idle'
        names[2].status = null
        names[3].status = 'future'
        await route.fulfill({ response, json: data })
      },
      { times: 1 },
    )
  }
  await activate(button(page, '当前会话更多操作'))
  const common = dialog(page, '会话管理').getByRole('region', { name: '常用操作', exact: true })
  const initial = await details(page, activate, button(common, '子智能体'), 'children')
  if (!python && !required) {
    await exact(view, '当前后台无法提供子智能体信息。').waitFor()
    check(
      'FE8.Rust.children',
      initial.children === null && !(await view.locator('.agent-row').count()) && !ids.length,
      'Rust 未返回派生关系，不显示伪造的子项或发起对话查询',
    )
    return
  }
  const children = initial.children.items
  const row = (i) => view.locator('.agent-row').filter({ hasText: children[i].title })
  const back = button(view, '返回子智能体')
  const query = (i) =>
    path +
    '/children/' +
    encodeURIComponent(children[i].id) +
    '/transcript?epoch=' +
    encodeURIComponent(epoch)
  const previous = button(view, '加载更早消息')
  const lines = view.locator('article .task-text')
  async function pageOf(url, trigger) {
    const [response] = await Promise.all([page.waitForResponse(url), activate(trigger)])
    return required ? verifyChildResponse(response) : response
  }
  async function open(i, tag) {
    const item = children[i]
    const response = await pageOf(query(i), row(i))
    const data = await response.json()
    await exact(view, '只读对话').waitFor()
    await lines.first().waitFor()
    check(
      tag,
      item.parentId === id &&
        response.ok() &&
        response.request().method() === 'GET' &&
        data.targetId === target &&
        data.threadId === item.id &&
        data.epoch === epoch &&
        data.turns.length === 1 &&
        (await exact(page.locator('.chat-heading'), 'alpha current').isVisible()) &&
        !(await view.locator('textarea').count()) &&
        !ids.length,
      '点击' + item.title + '子项，重新验证派生关系后按原父项、子 ID 和代次读取对话，不切换主会话',
    )
    return data
  }
  await row(2).waitFor()
  check(
    'FE8.children.projected',
    controlled &&
      (await row(2).innerText()).includes('未知') &&
      (await row(3).innerText()).includes('future') &&
      (await exact(view, '1 个活跃').isVisible()),
    '只有首次列表的两个空闲状态在浏览器端分别改为空值和新版字符串，保留全部真实合成子 ID',
  )
  const first = await open(2, 'W19-092')
  const authors = await view.locator('article strong').allTextContents()
  check(
    'W19-095',
    authors.join() === '用户,合成未标注' &&
      (await lines.first().textContent()) === '合成问题\n**保留格式**' &&
      (await lines.last().textContent()) === '合成回复' &&
      !(await lines.locator('strong').count()),
    '按轮展示子对话，署名、换行与未渲染的原始标记均符合预期',
  )
  const failure = exact(view, '合成子任务中止')
  await failure.waitFor()
  check(
    'W19-098',
    first.turns[0].status === 'failed' &&
      first.turns[0].failureMessage === '合成子任务中止' &&
      (await failure.evaluate(
        (el) =>
          el.previousElementSibling?.tagName === 'ARTICLE' &&
          el === el.parentElement.lastElementChild &&
          el.parentElement.querySelectorAll('article').length === 2,
      )),
    '真实失败轮次在两条对话之后单列失败说明',
  )
  await activate(back)
  await open(3, 'W19-093')
  await activate(back)
  await open(1, 'W19-090')
  await activate(back)
  await activate(exact(view, '历史记录 · 1'))
  const history = await open(4, 'W19-094')
  await exact(view, '内容已截断').waitFor()
  check(
    'W19-097',
    history.turns[0].items[1].truncatedText &&
      history.turns[0].items[1].text.length < 30004 &&
      (await lines.last().textContent()) === history.turns[0].items[1].text &&
      (await lines.last().evaluate((el) => el.nextElementSibling.textContent === '内容已截断')),
    '合成原生长回复被服务端截断，提示紧跟对应文本',
  )
  await activate(back)
  const latest = await open(0, 'W19-089')
  const next = () => query(0) + '&cursor=' + encodeURIComponent(latest.nextCursor)
  let delivered = false
  await page.route(
    next(),
    async (route) => {
      const response = await route.fetch()
      const data = await response.json()
      delivered = response.ok() && data.threadId === children[0].id && data.turns[0].id === 'history'
      await route.fulfill({ status: 429, json: { detail: '合成分页限流' } })
    },
    { times: 1 },
  )
  const limited = await pageOf(next(), previous)
  await view.getByRole('alert').filter({ hasText: '合成分页限流' }).waitFor()
  const retained = (await lines.count()) === 2 && (await previous.isEnabled())
  const more = await pageOf(next(), previous)
  await exact(view, '合成旧回复').waitFor()
  check(
    'W19-100',
    delivered && retained && limited.status() === 429 && more.ok() && limited.url() === more.url(),
    '将真实早页响应受控改为 429，保留末页并用原游标重试',
  )
  check(
    'W19-099',
    !!latest.nextCursor &&
      !(await more.json()).nextCursor &&
      (await lines.count()) === 4 &&
      (await lines.nth(1).textContent()) === '合成旧回复' &&
      (await lines.last().textContent()) === '合成回复' &&
      !(await previous.count()),
    '按父子会话及代次授权分页，较早轮次排在当前轮之前',
  )
  const refresh = await pageOf(query(0), button(view, '刷新'))
  await previous.waitFor()
  check(
    'W19-049',
    refresh.ok() && (await lines.count()) === 2 && !(await exact(view, '合成旧回复').count()),
    '刷新重回无游标的最新页',
  )
  const cursor = (await refresh.json()).nextCursor
  const stalled = query(0) + '&cursor=' + encodeURIComponent(cursor)
  let changed = false
  await page.route(
    stalled,
    async (route) => {
      const response = await route.fetch()
      const data = await response.json()
      changed = response.ok() && data.nextCursor === null && data.threadId === children[0].id
      await route.fulfill({ response, json: { ...data, nextCursor: cursor } })
    },
    { times: 1 },
  )
  await pageOf(stalled, previous)
  await view.getByText(/历史分页未推进/).waitFor()
  check(
    'W19-102',
    changed && !(await lines.count()) && !(await previous.count()),
    '受控交付重复游标，页面拒绝重复读取并清理不可靠的对话',
  )
  await details(page, activate, back, 'children')
  const reopened = await open(0, 'FE8.children.reopen')
  const denied = await pageOf(query(0) + '&cursor=' + encodeURIComponent(reopened.nextCursor), previous)
  await view.getByRole('alert').waitFor()
  const cleared = !(await lines.count()) && !(await previous.count())
  const after = await details(page, activate, back, 'children')
  await row(2).waitFor()
  check(
    'W19-101',
    cleared &&
      [403, 404].includes(denied.status()) &&
      after.children.items.length === 4 &&
      !(await row(0).count()) &&
      !ids.length,
    '合成端撤销原父子关系后，H084 拒绝早页读取，清空已显示内容，返回时重新读取目录并移除失效子项',
  )
}
function verifyChildResponse(response) {
  if (response.ok() && (response.status() !== 200 || response.headers()['x-rc-stub'] === 'true'))
    throw new Error('Expected a real H084 response')
  return response
}
export function childHistory() {
  return task((page, activate) => exerciseChildren(page, activate, true))
}
if (process.argv[1] === import.meta.filename) await task((page, activate) => exerciseChildren(page, activate))
