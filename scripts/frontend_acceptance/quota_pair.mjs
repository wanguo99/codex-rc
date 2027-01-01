// Each target advertises the same synthetic thread ID with distinct identity
// and quota inputs. Only the active row may publish or record reading position.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
const python = mode === 'python'
const labels = ['api-key', 'signed-out', ...(python ? ['unverified'] : [])]
const urls = []
const readings = new Set()
const exact = (root, text) => root.getByText(text, { exact: true })

function permit(req) {
  if (req.method() !== 'PATCH') return false
  const url = new URL(req.url())
  return (
    readings.has(url.origin + url.pathname) &&
    url.searchParams.get('archived') === 'false' &&
    !!url.searchParams.get('epoch') &&
    !!url.searchParams.get('scope')
  )
}

async function run(page, writes, activate) {
  page.on('request', (req) => {
    if (req.url().startsWith(api)) urls.push(req.url())
  })
  await page.goto(origin)
  const [index] = await Promise.all([
    page.waitForResponse(api + 'targets'),
    login(page, 'admin', password, activate),
  ])
  const targets = (await index.json()).items
  check(
    'FE8.accounts',
    targets.length === labels.length &&
      labels.every(
        (label) => targets.filter((t) => t.label === label && t.connectionState === 'online').length === 1,
      ),
    python
      ? '临时目标覆盖三种原生账号状态，目录在线状态与额度数据独立'
      : '仅明确未登录和 API Key 目标在线，无法核验身份的目标登记失败且未出现在目录',
  )
  const quota = page.locator('.session-status-bar .quota-control')
  const ids = new Set(),
    epochs = new Set()
  for (const label of labels) {
    const target = targets.find((t) => t.label === label).id
    const base = api + 'targets/' + encodeURIComponent(target)
    const row = page.locator('.thread-entry').filter({ has: exact(page, label + ' current') })
    await row.waitFor()
    const id = await row.getAttribute('data-thread-id')
    const thread = base + '/threads/' + encodeURIComponent(id)
    ids.add(id)
    readings.add(thread + '/reading')
    const [body, usage] = await Promise.all([
      page.waitForResponse((r) => r.url().startsWith(thread + '/transcript?')),
      page.waitForResponse(base + '/limits'),
      activate(row),
    ])
    const record = await body.json()
    const limits = await usage.json()
    const denied = label === 'unverified'
    await exact(page.locator('.chat-heading'), label + ' current').waitFor()
    check(
      'FE8.' + label + '.scope',
      usage.ok() &&
        usage.request().method() === 'GET' &&
        (denied
          ? body.status() === 503 &&
            record.code === 'TARGET_READ_UNAVAILABLE' &&
            !('turns' in record) &&
            !('items' in record) &&
            record.detail.includes('读取时未能核实 Codex 账号')
          : body.ok() && record.threadId === id && record.targetId === target && !!record.epoch),
      denied
        ? '原生身份无法核验，历史正文请求返回 503 TARGET_READ_UNAVAILABLE 且无正文'
        : '同号会话按已选目标读取正文和额度，未使用别的目标路径',
    )
    const [details] = await Promise.all([
      page.waitForResponse(thread + '/details?section=plan'),
      activate(button(page.locator('.chat-header'), '工作计划')),
    ])
    const data = await details.json()
    epochs.add(data.epoch)
    const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
    await plan.waitFor()
    check(
      'FE8.' + label + '.plan',
      details.ok() &&
        !details.headers()['x-rc-stub'] &&
        details.request().method() === 'GET' &&
        data.targetId === target &&
        data.threadId === id &&
        data.thread.id === id &&
        !!data.epoch &&
        (denied || data.epoch === record.epoch) &&
        data.plan === null,
      'H088 在原始会话和连接代次下返回空阶段',
    )
    await activate(button(plan, '关闭工作计划'))
    await plan.waitFor({ state: 'detached' })
    if (!python) {
      check(
        'FE8.' + label + '.stub',
        usage.headers()['x-rc-stub'] === 'true' &&
          limits.available === false &&
          limits.updatedAt === 0 &&
          limits.items.length === 0 &&
          !(await quota.count()),
        '额度接口标明占位，空窗口及更新时间 0 均未被显示为可用额度',
      )
    } else if (label === 'api-key') {
      await quota.waitFor()
      check(
        'W20-055.group',
        !usage.headers()['x-rc-stub'] &&
          limits.available === true &&
          limits.items.length === 1 &&
          limits.items[0].id === 'group' &&
          limits.items[0].label === '合成窗口' &&
          limits.items[0].windows.length === 1 &&
          limits.items[0].windows[0].usedPercent === 37 &&
          (await quota.getAttribute('title')) === '额度 63%',
        '优先读取分组，忽略旧字段和无比例窗口。按合成额度计算剩余 63%，不通过 API Key 状态猜测额度',
      )
    } else if (label === 'signed-out') {
      check(
        'W20-060',
        !usage.headers()['x-rc-stub'] &&
          limits.available === true &&
          limits.items.length === 1 &&
          limits.items[0].id === 'empty' &&
          limits.items[0].windows.length === 0 &&
          !(await quota.count()),
        '已读取到额度组，但没有有效窗口。不显示空窗口或上一个目标的剩余比例',
      )
    } else {
      check(
        'FE8.' + label + '.empty',
        !usage.headers()['x-rc-stub'] &&
          limits.available === false &&
          limits.updatedAt > 0 &&
          limits.items.length === 0 &&
          !(await quota.count()),
        '额度接口可用且已更新时间，未返回有效窗口。旧目标的 63% 没有残留',
      )
    }
    if (narrow) await activate(button(page, '返回会话列表'))
  }
  if (python) {
    const row = page.locator('.thread-entry').filter({ has: exact(page, 'api-key current') })
    const endpoint =
      api + 'targets/' + encodeURIComponent(targets.find((t) => t.label === 'api-key').id) + '/limits'
    await activate(row)
    await exact(page.locator('.chat-heading'), 'api-key current').waitFor()
    await quota.waitFor()
    check(
      'W20-058',
      (await quota.getAttribute('title')) === '额度 63%' &&
        urls.filter((url) => url === endpoint).length === 1,
      '同号目标来回切换后仅复用原目标的有效额度，刷新间隔内不重复读取',
    )
  }
  check(
    'FE8.accounts.boundary',
    ids.size === 1 &&
      epochs.size === labels.length &&
      !urls.some((url) => /\/account(?:[/?]|$)/.test(url)) &&
      writes.every((url) => url === api + 'auth/login' || readings.has(url.split('?')[0])),
    '可访问的目标共用同一原始会话号，代次相互独立。无额外账户查询或业务写入',
  )
}

await pair(() => fixture(narrow, run, permit))
