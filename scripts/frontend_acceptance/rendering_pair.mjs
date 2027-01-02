// A real transcript GET drives all rendering. Only synthetic, locally generated messages enter this fixture.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  login,
  fixture,
  pair,
  check,
  button,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const { select, permit } = readerAccess()
async function run(page, _writes, activate) {
  const expected = 'excerpt '.repeat(7500) + 'final text'
  const snapshots = []
  page.on('websocket', (socket) =>
    socket.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type !== 'transcript.live') return
      const item = frame.turns?.find((t) => t.id === 'synthetic-turn')?.items.find((i) => i.id === 'essay')
      if (item)
        snapshots.push({
          target: frame.targetId,
          thread: frame.threadId,
          epoch: frame.epoch,
          length: item.text.length,
          matches: item.text === expected.slice(0, item.text.length),
        })
    }),
  )
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = select(base, id)
  const items = path + '/items/'
  const requests = []
  page.on('request', (req) => {
    if (req.url().startsWith(items) || req.url() === base + '/pending') requests.push(req.url())
  })
  const itemResponses = []
  page.on('response', (resp) => {
    if (resp.url().startsWith(items)) itemResponses.push(resp)
  })
  const result = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
  await activate(row)
  const first = await result
  const data = await first.json()
  const chat = page.locator('.chat .transcript')
  const assistant = chat.locator('.message.agent .markdown-body')
  const essay = chat.locator('.message.user .bubble').filter({ hasText: 'excerpt' })
  const photo = chat.locator('.message.user .bubble').filter({ hasText: 'caption' })
  await assistant.locator('h1').waitFor()
  const markup = await assistant.innerText()
  const [long, image, answer] = data.turns[0].items
  check(
    'W13-002',
    first.ok() &&
      data.targetId === target.id &&
      data.threadId === id &&
      data.epoch &&
      data.turns[0].id === 'synthetic-turn' &&
      answer.id === 'answer' &&
      answer.type === 'agentMessage' &&
      (await assistant.count()) === 1 &&
      (await assistant.locator('h1').innerText()) === 'Fixture',
    '按已认证目标的原始会话和轮次加载助手 Markdown 回复',
  )
  check(
    'W13-054',
    markup.includes('<em>literal</em>') &&
      (await assistant.locator('img,iframe,script').count()) === 0 &&
      (await assistant.locator('em').allTextContents()).join() === 'emphasis',
    '输入的 HTML 保留为纯文字，只有 Markdown 生成强调元素，无正文远程图片节点',
  )
  check(
    'W13-055',
    markup.includes('alt') && !markup.includes('never.png'),
    '图片 Markdown 保留替代文字，不加载站外资源',
  )
  const link = assistant.getByRole('link', { name: 'link', exact: true })
  check(
    'W13-057',
    (await link.getAttribute('href')) === 'https://example.invalid/' &&
      (await link.getAttribute('target')) === '_blank' &&
      (await link.getAttribute('rel')) === 'noopener noreferrer',
    '显式链接有新窗口隔离属性，不实际打开外部地址',
  )
  const python = assistant.locator('.code-block').filter({ hasText: 'print(12)' })
  check(
    'W13-062',
    (await python.locator('code').textContent()).trim() === 'print(12)' &&
      (await python.locator('button[data-copy-code]').count()) === 1,
    '代码块保留输入和独立的复制入口',
  )
  await assistant.locator('.katex-html').waitFor()
  check(
    'W13-099',
    (await assistant.locator('.katex-mathml math').count()) === 1 &&
      (await assistant.locator('.katex-html').count()) === 1,
    '消息公式同时产生可读取的 MathML 和排版后的 HTML',
  )
  const table = assistant.locator('.table-scroll')
  check(
    'W13-103',
    (await table.getAttribute('tabindex')) === '0' &&
      (await table.getAttribute('role')) === 'region' &&
      (await table.locator('tbody td').count()) === 12,
    '宽表为可聚焦的消息表格区，完整保留 12 列',
  )
  const open = button(assistant, '阅读表格')
  await activate(open)
  const reader = page.getByRole('dialog').filter({ has: page.locator('table') })
  await reader.waitFor()
  check(
    'W13-107',
    (await reader.locator('thead th').count()) === 12 && (await reader.locator('tbody td').count()) === 12,
    '显式打开表格阅读器，表头与正文列数一致',
  )
  await page.keyboard.press('Escape')
  await reader.waitFor({ state: 'detached' })
  check(
    'W13-122',
    await open.evaluate((el) => el === document.activeElement),
    '表格阅读退出后焦点回到当前回复按钮',
  )
  const chart = assistant.locator('.flowchart-panel')
  await chart.locator('svg g').first().waitFor()
  check(
    'W13-149',
    (await chart.locator('.chart-thumbnail svg').count()) === 1 &&
      !(await chart.locator('foreignObject,script').count()),
    '流程图生成被净化的矢量缩略图',
  )
  await activate(button(chart, '源码'))
  check(
    'W13-150',
    (await chart.evaluate((e) => e.classList.contains('show-source'))) &&
      (await chart.locator('xpath=ancestor::div[contains(@class,"code-block")]').locator('pre').isVisible()),
    '切换后展示原始图表源码',
  )
  await activate(button(chart, '预览'))
  check(
    'W13-151',
    (await chart.locator('.chart-thumbnail').isVisible()) &&
      (await chart.locator('.chart-thumbnail svg').count()) === 1,
    '恢复预览后仍仅有一个图形',
  )

  await photo.scrollIntoViewIfNeeded()
  const img = photo.locator('img')
  const picture = items + 'photo?'
  const text = items + 'essay?'
  const count = (path) => requests.filter((url) => url.startsWith(path)).length
  const valid = (resp, field, offset) => {
    const params = new URL(resp.url()).searchParams
    return (
      resp.request().method() === 'GET' &&
      params.get('turnId') === 'synthetic-turn' &&
      params.get('offset') === String(offset) &&
      params.get('archived') === 'false' &&
      (field === 'images'
        ? params.get('images') === 'true' && !params.has('field')
        : params.get('field') === field && !params.has('images'))
    )
  }
  if (mode === 'python') {
    await img.waitFor()
    const response = itemResponses.find((r) => r.url().startsWith(picture))
    check(
      'W13-021',
      image.imageLines.join() === '1' &&
        image.text === 'caption\n[image]' &&
        (await photo.innerText()).trim() === 'caption',
      '只隐藏原生图片行，保留原始说明文字',
    )
    check(
      'W13-023',
      response.ok() &&
        valid(response, 'images', 0) &&
        count(picture) === 1 &&
        !JSON.stringify(data).includes('data:image/') &&
        requests.indexOf(base + '/pending', requests.indexOf(response.url()) + 1) > 0,
      '历史图片只在原会话按需读取一次，首屏不含图片数据，成功后核对待交互',
    )
    check(
      'W13-024',
      (await img.count()) === 1 &&
        (await img.getAttribute('src')).startsWith('data:image/jpeg;base64,') &&
        (await img.evaluate(async (el) => {
          await el.decode()
          return el.naturalWidth > 0 && el.naturalHeight > 0
        })),
      '仅显示服务器验证的单张 JPEG 缩略图',
    )
  } else {
    check(
      'W13-023',
      !image.imageLines &&
        image.text === 'caption\n[图片]' &&
        (await photo.innerText()).includes('[图片]') &&
        !(await img.count()) &&
        !count(picture),
      '未提供原生图片行号，显示图片占位，不访问图片接口，不计缩略图成功',
    )
  }
  const more = button(chat, '加载完整文本')
  await more.scrollIntoViewIfNeeded()
  const prefix = await essay.textContent()
  check(
    'W13-029',
    long.truncatedText === true &&
      long.id === 'essay' &&
      long.text === expected.slice(0, mode === 'python' ? 6874 : 60000) &&
      prefix.startsWith(long.text) &&
      prefix === expected.slice(0, prefix.length) &&
      (mode !== 'python' ||
        snapshots.some(
          (s) =>
            s.target === data.targetId &&
            s.thread === id &&
            s.epoch === data.epoch &&
            s.matches &&
            s.length === prefix.length,
        )) &&
      prefix.length === (mode === 'python' ? 30000 : 60000) &&
      (await chat.locator('.content-truncated').innerText()).includes('内容较长，当前为节选') &&
      !count(text),
    '核对历史节选和已收到的实时前缀，保留较长文本，只有显式操作才请求原文',
  )
  for (const offset of [0, 30000, 60000]) {
    const before = requests.length
    const waiting = page.waitForResponse((r) => r.url().startsWith(text))
    await activate(more)
    const response = await waiting
    const value = await response.json()
    if (mode === 'rust') {
      const error = chat.locator('.content-truncated .error')
      await error.waitFor()
      check(
        'W13-030',
        valid(response, 'text', 0) &&
          response.status() === 422 &&
          value.code === 'NOT_IMPLEMENTED' &&
          count(text) === 1 &&
          (await essay.textContent()) === prefix &&
          (await more.isEnabled()) &&
          (await error.innerText()).length > 0,
        'H094 明确拒绝，原文节选仍可读、错误可见、入口恢复，无简化请求或重试',
      )
      break
    }
    const n = offset / 30000 + 1
    if (n === 3) await more.waitFor({ state: 'detached' })
    else
      await page.waitForFunction(
        () => document.querySelector('.content-truncated button')?.disabled === false,
      )
    check(
      offset ? 'W13-032.' + n : 'W13-030',
      valid(response, 'text', offset) &&
        response.ok() &&
        count(text) === n &&
        requests.slice(before).includes(base + '/pending') &&
        value.text === expected.slice(offset, offset + 30000) &&
        value.nextOffset === (n === 3 ? null : n * 30000) &&
        (await essay.textContent()) === expected.slice(0, n * 30000),
      '按当前会话的偏移 ' + offset + ' 取原文一段并核对待办，前文不重复，末页移除加载入口',
    )
  }
  check(
    'W13-001',
    !(await essay.locator('pre,table,img').count()) && (await essay.textContent()).startsWith('excerpt '),
    '用户消息保持纯文本气泡',
  )
}
await pair(() => fixture(narrow, run, permit))
