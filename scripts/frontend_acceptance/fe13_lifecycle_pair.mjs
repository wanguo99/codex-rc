// Keep the full round trip and the original locked POST gate. Refusal ends before any second creation.
import assert from 'node:assert/strict'
import {
  api,
  button,
  check,
  field,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
import { run as round, permit as allowBatch } from './catalog_batch_round_pair.mjs'

const targets = api + 'targets'
const scenario = process.env.RC_FE13_LIFECYCLE
const device = (request) => request.headers()['x-rc-device']
const posted = (request) => request.method() === 'POST'

// Bind response objects to reads issued after this confirmation and completed before the write.
function trace(page) {
  const events = []
  const record = (event) => events.push(event)
  page.on('request', record).on('response', record)
  return async (post, id, creation = false) => {
    const base = post.url().slice(0, post.url().lastIndexOf('/'))
    const target = decodeURIComponent(base.slice(targets.length + 1))
    let from = 0
    page.off('request', record).off('response', record)
    const cut = events.indexOf(post)
    assert.ok(cut > 0)
    const before = events.slice(0, cut)
    const read = async (url) => {
      const req = before
        .slice(from)
        .find((q) => q.method?.() === 'GET' && q.url() === url && device(q) === device(post))
      if (!req) return
      const i = before.findIndex((r) => r.request?.() === req && r.ok() && !r.headers()['x-rc-stub'])
      if (i === -1) return
      from = i + 1
      return before[i].json()
    }
    const list = await read(targets)
    check(
      id + '.permission',
      !!device(post) &&
        list?.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online'),
      '点击后本设备 H045 复核同一目标在线且可管理。',
    )
    const current = await read(base + '/pending')
    check(
      id + '.epoch',
      current?.targetId === target &&
        current.complete &&
        !!current.epoch &&
        current.epoch === post.postDataJSON().connectionEpoch,
      '随后 H070 同一目标、完整待办及当前代次，与待发请求一致。',
    )
    if (creation) {
      const history = await read(base + '/operations')
      check(id + '.prior', history?.items.length === 0, 'H067 读回该环境操作列表为空，然后才提交创建。')
    }
  }
}

async function batch(page, writes, activate) {
  const actions = []
  const batches = () => writes.filter((url) => url.endsWith('/batch')).length
  await round(
    page,
    writes,
    async (control) => {
      const title = await control.innerText()
      if (!/^确认(恢复)?归档 2 项$/.test(title)) return activate(control)
      const action = title.includes('恢复') ? 'unarchive' : 'archive'
      const id = 'W10-153.' + action
      const original = await control.elementHandle()
      const preflight = trace(page)
      const [post] = await Promise.all([
        page.waitForRequest((q) => posted(q) && q.url().endsWith('/batch')),
        activate(control),
      ])
      await preflight(post, id)
      const same = await control.evaluate((button, original) => button === original, original)
      check(
        id + '.' + (same ? 'original' : 'replaced'),
        (await control.count()) === 1 &&
          (await control.isVisible()) &&
          (await control.isDisabled()) &&
          (same || (await original.evaluate((el) => !el.isConnected))),
        '写入暂缓时核对确认控件实例和唯一可见的禁用按钮，记录原件或已替换。',
      )
      check(
        id + '.locked',
        (await button(page, '关闭批量管理').isDisabled()) &&
          (await button(page, '清空').isDisabled()) &&
          (await button(page, '全选').isDisabled()) &&
          (await page.getByRole('combobox', { name: '批量操作', exact: true }).isDisabled()),
        '处理期间关闭、清空、全选和切换操作均禁用。',
      )
      await control.evaluate((el) => el.click())
      check(
        id + '.held',
        allowBatch(post) && post.postDataJSON().action === action && batches() === actions.length,
        '确认两项的目标、设备、代次和动作。禁用期间再点，当前批次尚未交付。',
      )
      actions.push(action)
      await original.dispose()
    },
    true,
  )
  check(
    'W10-153.returned',
    actions.join() === 'archive,unarchive' && batches() === 2,
    '同两行归档和取消归档各提交一次，回执逐项核对，最终重新出现在普通目录。',
  )
}

let allowed
async function rejected(page, writes, activate) {
  const initial = page.waitForResponse(targets)
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const [target] = (await (await initial).json()).items
  const base = targets + '/' + encodeURIComponent(target.id)
  const create = base + '/threads'
  await page.getByText('alpha current', { exact: true }).first().waitFor()
  await activate(button(page, '新建会话'))
  const form = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const control = (label) => button(form, label)
  const name = field(form, '会话名（可选）')
  const model = field(form, '初始模型')
  const effort = field(form, '推理强度')
  const [reply] = await Promise.all([
    page.waitForResponse(base + '/directories'),
    activate(control('工作目录')),
  ])
  const dirs = await reply.json()
  check(
    'W10-029.directory',
    reply.ok() &&
      device(reply.request()) === deviceId &&
      dirs.targetId === target.id &&
      !!dirs.epoch &&
      dirs.paths.includes('/workspace') &&
      writes.length === 1,
    '当前设备读取目标常用目录，未发创建。',
  )
  await activate(form.getByRole('radio', { name: /workspace/ }))
  await activate(control('选择此目录'))
  await name.fill('First selection')
  await model.selectOption('planning-sample')
  await effort.selectOption('high')
  const release = Promise.withResolvers()
  await page.route(create, async (route) => {
    if (posted(route.request())) await release.promise
    await route.fallback()
  })
  const preflight = trace(page)
  let post
  try {
    const [request] = await Promise.all([
      page.waitForRequest((q) => posted(q) && q.url() === create),
      activate(control('创建会话')),
    ])
    post = request
    await preflight(post, 'W10-029', true)
    const body = post.postDataJSON()
    check(
      'W10-029.submitted',
      device(post) === deviceId &&
        body.connectionEpoch === dirs.epoch &&
        !!body.operationId &&
        body.cwd === '/workspace' &&
        Object.keys(body).sort().join() === 'connectionEpoch,cwd,operationId',
      '唯一待发请求仅含原代次、所选目录和操作号。',
    )
    const pending = control('创建中…')
    await pending.evaluate((el) => el.click())
    await page.keyboard.press('Escape')
    check(
      'W10-029.locked',
      (await pending.isDisabled()) &&
        (await control('关闭新建会话').isDisabled()) &&
        (await control('核对新建操作').isDisabled()) &&
        writes.length === 1,
      '创建中再点并按 Esc，仍禁用提交、关闭和核对。',
    )
    allowed = post
  } finally {
    release.resolve()
  }
  const response = await post.response()
  const result = await response.json()
  check(
    'W10-029.rejected',
    response.ok() &&
      result.state === 'rejected' &&
      result.action === 'create' &&
      result.operationId === post.postDataJSON().operationId &&
      result.targetId === target.id &&
      result.threadId === null,
    'H081 同目标和操作号明确拒绝，未出现新会话号。',
  )
  const alert = form.getByRole('alert')
  await alert.waitFor()
  check(
    'W10-029.warning',
    (await alert.innerText()) === '后台未执行此操作，请刷新会话状态。',
    '原窗口显示后台未执行的提示。',
  )
  check(
    'W10-029.path',
    (await field(form, '新建会话连接').inputValue()) === target.id &&
      (await control('工作目录').innerText()).trim() === '/workspace',
    '保留原设备和目录。',
  )
  check(
    'W10-029.input',
    (await name.inputValue()) === 'First selection' &&
      (await model.inputValue()) === 'planning-sample' &&
      (await effort.inputValue()) === 'high',
    '名称、初始模型和推理强度均保留。',
  )
  const submit = control('创建会话')
  check(
    'W10-029.ready',
    (await submit.isEnabled()) && !(await control('核对新建操作').count()),
    '拒绝后可再次明确提交，没有待核对项。',
  )
  await name.fill('Edited')
  check(
    'W10-029.once',
    (await name.inputValue()) === 'Edited' && writes.length === 2 && writes[1] === create,
    '允许继续编辑，除登录只有一次创建请求。',
  )
  const [history] = await Promise.all([
    page.waitForResponse((r) => r.url().startsWith(base + '/operation-history?')),
    activate(control('查看操作记录')),
  ])
  const items = (await history.json()).items
  const row = page.getByRole('dialog', { name: '操作记录', exact: true }).getByRole('article')
  await row.getByText(result.operationId, { exact: true }).waitFor()
  check(
    'W10-040.refused',
    history.ok() &&
      device(history.request()) === deviceId &&
      !new URL(history.url()).searchParams.has('threadId') &&
      items.length === 1 &&
      items[0].operationId === result.operationId &&
      items[0].state === 'rejected' &&
      items[0].action === 'create' &&
      (await row.count()) === 1 &&
      (await row.getByText('已拒绝', { exact: true }).isVisible()) &&
      writes.length === 2,
    '同设备读回唯一同号拒绝记录，没有重试、命名或写模型设置。',
  )
}

assert.ok(mode === 'python' && ['round', 'rejected'].includes(scenario))
await pair(() =>
  scenario === 'round'
    ? fixture(narrow, batch, allowBatch)
    : fixture(narrow, rejected, (req) => req === allowed),
)
