// Start only through attachment_pair.py, with an in-memory synthetic App Server.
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
import { readerAccess } from './reader_fixture.mjs'
import { projectUploads } from './project_upload_pair.mjs'

const readers = [readerAccess(), readerAccess(), readerAccess()]
const expected = [],
  uploads = [],
  operationIds = new Set()
let device,
  message,
  body,
  allowMessage = false
const png = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
  'base64',
)
const image = { name: 'fixture.png', mimeType: 'image/png', buffer: png }
const data = 'data:image/png;base64,' + png.toString('base64')
const draft = '仅合成附件'
const content = '\t正文\n原样  '
const text = (name, value) => ({ name, mimeType: 'text/plain', buffer: Buffer.from(value) })

// Each write must match an explicit user action. Extra requests fail the
// registry fixture boundary instead of being forwarded to the backend.
function permit(req) {
  if (readers.some((r) => r.permit(req))) return true
  const headers = req.headers()
  if (req.method() !== 'POST' || !device || headers['x-rc-device'] !== device) return false
  if (allowMessage && req.url() === message) {
    const { text, files, images } = allowMessage
    allowMessage = false
    body = req.postDataJSON()
    if (!body.operationId || operationIds.has(body.operationId)) return false
    operationIds.add(body.operationId)
    return (
      body.text === text &&
      (body.files?.length ?? 0) === files &&
      (body.images?.length ?? 0) === images &&
      (!images || body.images[0] === data)
    )
  }
  const file = expected[0]
  if (
    !file ||
    req.url() !== file.url ||
    headers['x-rc-file-name'] !== encodeURIComponent(file.name) ||
    headers['content-type'] !== 'application/octet-stream'
  )
    return false
  expected.shift()
  uploads.push(req)
  return true
}

async function run(page, writes, activate, requireUpload = false, staged) {
  let chosen = 0,
    requested = 0
  page.on('filechooser', () => chosen++)
  const first = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const identity = await login(page, 'admin', password, activate)
  device = identity.deviceId
  const targets = (await (await first).json()).items
  const target = targets[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const rows = ['alpha current', 'alpha readonly', 'alpha root'].map((name) =>
    page.locator('.thread-entry').filter({ has: page.getByText(name, { exact: true }) }),
  )
  await Promise.all(rows.map((row) => row.waitFor()))
  const ids = await Promise.all(rows.map((row) => row.getAttribute('data-thread-id')))
  const paths = ids.map((id, i) => readers[i].select(base, id))
  message = paths[0] + '/messages'
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const add = button(page, '添加附件'),
    more = button(page, '更多附件选项'),
    send = button(page, '发送')
  const preview = button(page, '预览图片 1')
  const remove = (name) => button(page, '移除文件 ' + name)
  const noPost = () => !writes.some((url) => url === message || url.includes('/project-files?'))
  async function select(i) {
    if (narrow && (await button(page, '返回会话列表').isVisible()))
      await activate(button(page, '返回会话列表'))
    const [received, control] = await Promise.all([
      page.waitForResponse((r) => r.url().startsWith(paths[i] + '/transcript?') && r.ok()),
      page.waitForResponse((r) => r.url() === paths[i] + '/control' && r.ok()),
      activate(rows[i].locator('.thread-row')),
    ])
    const transcript = await received.json()
    const { thread, projectDirectoryVersion } = await control.json()
    if (thread.id !== ids[i]) throw new Error('wrong control')
    if (i === 2) {
      await page.locator('.attachment-upload-toggle:disabled').waitFor()
      check(
        'FE11.uploads.root',
        thread.cwd === '/' && projectDirectoryVersion == null && noPost() && requested === chosen,
        '根目录没有目录版本，不打开选件、不发起 H101，独立于合法目录下的移除和取消',
      )
    } else {
      await page.locator('.attachment-upload-toggle:enabled').waitFor()
      if (thread.cwd !== '/workspace' || !/^[a-f0-9]{64}$/.test(projectDirectoryVersion))
        throw new Error('expected a verified workspace')
    }
    if (transcript.targetId !== target.id || transcript.threadId !== ids[i] || !transcript.epoch)
      throw new Error('wrong transcript')
    return transcript.epoch
  }
  const epoch = await select(0)
  await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).first().waitFor()
  await page.evaluate(async () => {
    await document.fonts.ready
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
  })
  check(
    'W16-002',
    targets.length === 1 &&
      !!device &&
      ids[0] !== ids[1] &&
      (await add.getAttribute('title')) === '添加图片或 UTF-8 文本文件' &&
      (await more.getAttribute('title')) === '更多附件选项' &&
      (await more.getAttribute('aria-expanded')) === 'false',
    '授权工作区提供独立的内联和工程入口',
  )
  async function choose(control) {
    requested++
    const [picked] = await Promise.all([page.waitForEvent('filechooser'), activate(control)])
    return picked
  }
  const inline = async (files) => (await choose(add)).setFiles(files)
  await localAttachments({ page, activate, editor, add, send, choose, inline, preview, remove, noPost })
  const order = (i, names) =>
    expected.push(
      ...names.map((name) => ({
        name,
        url: paths[i] + '/project-files?connectionEpoch=' + encodeURIComponent(epoch),
      })),
    )
  await projectUploads({
    requireUpload,
    staged,
    page,
    activate,
    editor,
    add,
    more,
    send,
    choose,
    inline,
    preview,
    remove,
    noPost,
    select,
    paths,
    order,
    uploads,
    expected,
    draft,
    image,
    text,
  })
  check(
    'FE6.3.project.only',
    !expected.length &&
      !writes.includes(message) &&
      uploads.length === writes.filter((url) => url.includes('/project-files?')).length,
    '工程上传和取消均未派发会话消息，已授权的原件请求逐项核对',
  )
  await submit({
    requireUpload,
    page,
    activate,
    editor,
    send,
    inline,
    preview,
    remove,
    writes,
    epoch,
    id: ids[0],
    target,
  })
  check(
    'FE6.3.pickers',
    chosen === requested && chosen > 0,
    '每次明确选择只打开一次文件框。重选与重试未触发额外选择',
  )
  if (requireUpload) return body.operationId
}

async function localAttachments({
  page,
  activate,
  editor,
  add,
  send,
  choose,
  inline,
  preview,
  remove,
  noPost,
}) {
  const picked = await choose(add)
  check(
    narrow ? 'W16-218.picker' : 'W16-003',
    picked.isMultiple() && !(await picked.element().getAttribute('accept')),
    '打开无扩展名限制的多选框',
  )
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
  await picked.setFiles(image)
  await preview.waitFor()
  check(
    'W16-004',
    (await picked.element().inputValue()) === '' && (await send.isEnabled()) && noPost(),
    '原件读完清空隐藏输入，图片可独立作为消息，未自动发送',
  )
  check('W16-045', (await preview.locator('img').getAttribute('src')) === data, '小 PNG 保留原始 Data URL')
  check(
    'W16-078',
    (await preview.locator('img').getAttribute('alt')) === '待发送图片' &&
      (await button(page, '替换').isVisible()),
    '图片按序编号并显示操作',
  )
  check(
    'W16-079',
    (await page.locator('.attachment-preview small').innerText()) === 'PNG · 0 KB',
    '小图片保留类型与四舍五入的大小',
  )
  await activate(preview)
  const dialog = page.getByRole('dialog', { name: '待发送图片预览' })
  await dialog.waitFor()
  check(
    narrow ? 'W16-116' : 'W16-115',
    (await dialog.getByText('待发送图片 · 未上传', { exact: true }).isVisible()) &&
      (await dialog.locator('img').getAttribute('src')) === data &&
      noPost(),
    '打开本地预览，不上传',
  )
  await activate(button(dialog, '关闭图片预览'))
  await dialog.waitFor({ state: 'detached' })
  check(
    'W16-128',
    await preview.evaluate((el) => el === document.activeElement),
    '关闭预览后恢复原缩略图焦点',
  )
  await activate(button(page.locator('.attachment-preview'), '移除'))
  await preview.waitFor({ state: 'detached' })
  check(narrow ? 'W16-083' : 'W16-082', (await send.isDisabled()) && noPost(), '移除唯一图片后空正文不能发送')
  await editor.fill(draft)
  const error = page.locator('.attachment-error')
  for (const [id, file, reason] of [
    ['W16-043', { ...image, name: 'not.gif', mimeType: 'image/gif' }, '图片仅支持 PNG、JPEG、WebP。'],
    ['W16-066', text('sample.PDF', 'plain'), '请选择 UTF-8 文本文件。'],
    ['W16-044', { ...image, buffer: Buffer.from('invalid') }, '无法解码图片，请检查文件。'],
    ['W16-073', text('utf8.txt', [255]), '请选择 UTF-8 文本文件。'],
  ]) {
    await inline([file])
    await error.filter({ hasText: reason }).waitFor()
    check(
      id,
      (await error.innerText()) === reason &&
        (await editor.inputValue()) === draft &&
        !(await preview.count()) &&
        !(await page.locator('.attached-file').count()) &&
        noPost(),
      file.name + ' 被拒绝，无附件、转存或发送',
    )
  }
  const mixed = await choose(add)
  await mixed.setFiles([text('资料.txt', '\ufeff' + content), image, text('remove.txt', 'drop')])
  await preview.waitFor()
  await remove('remove.txt').waitFor()
  check('W16-017', !(await error.count()), '下一次有效选择清除错误')
  check(
    'W16-005',
    (await mixed.element().inputValue()) === '' &&
      (await page.locator('.attached-file').count()) === 2 &&
      (await preview.locator('img').getAttribute('src')) === data &&
      noPost(),
    '同次多选分别保留图片和文本文件',
  )
  check(
    'W16-084',
    (await page.locator('.attached-file span').first().getAttribute('title')) === '资料.txt' &&
      (await remove('资料.txt').isVisible()),
    '待发文件显示完整标题和按名称区分的移除按钮',
  )
  await activate(remove('remove.txt'))
  check(
    narrow ? 'W16-086' : 'W16-085',
    !(await remove('remove.txt').count()) &&
      (await remove('资料.txt').isVisible()) &&
      (await preview.isVisible()) &&
      (await editor.inputValue()) === draft,
    '按位置移除指定文件，保留其他文本、图片和正文',
  )
  await inline([])
  check(
    'W16-006',
    (await editor.inputValue()) === draft &&
      (await preview.isVisible()) &&
      (await remove('资料.txt').isVisible()) &&
      noPost(),
    '空选择保持原草稿且没有上传',
  )
}

async function submit({
  requireUpload,
  page,
  activate,
  editor,
  send,
  inline,
  preview,
  remove,
  writes,
  epoch,
  id,
  target,
}) {
  const canceled = await editor.evaluate((el) => {
    const payload = new DataTransfer()
    payload.items.add(new File(['second'], 'extra.md', { type: 'text/plain' }))
    payload.setData('text/plain', 'must not enter the draft')
    const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(event, 'clipboardData', { value: payload })
    el.dispatchEvent(event)
    return event.defaultPrevented
  })
  await remove('extra.md').waitFor()
  check(
    'W16-024',
    canceled &&
      (await editor.inputValue()) === draft &&
      (await remove('extra.md').count()) === 1 &&
      (await page.locator('.attached-file').count()) === 2,
    '合成 DataTransfer 同时含文件列表和项目，只添加一次，不把文字元数据插入正文。未使用系统剪贴板',
  )
  allowMessage = { text: draft, files: 2, images: 1 }
  const [res] = await Promise.all([page.waitForResponse(message), activate(send)])
  const result = await res.json()
  await preview.waitFor({ state: 'detached' })
  const bubble = page.locator('.message.user').filter({ hasText: draft })
  await bubble.waitFor()
  check(
    'W16-090.request',
    body.operationId &&
      body.connectionEpoch === epoch &&
      body.expectedTurnId === null &&
      body.images.length === 1 &&
      (await editor.inputValue()) === '' &&
      !(await page.locator('.attached-file').count()) &&
      writes.filter((url) => url === message).length === 1,
    '一次明确发送冻结图片和文件，原输入清空。未覆盖输入变化后的回填',
  )
  check(
    'W16-072',
    body.files[0].name === '资料.txt' && body.files[0].content === content,
    '剔除 UTF-8 BOM，制表符、换行、尾部空格均保留',
  )
  check(
    'W16-091.request',
    body.files[1].name === 'extra.md' && body.files[1].content === 'second' && body.images[0] === data,
    '两个文件按选择顺序提交，图片单独提交',
  )
  const previewImage = button(bubble, '查看会话图片 1').locator('img')
  await previewImage.waitFor()
  check(
    'W16-093.local',
    (await previewImage.getAttribute('src')) === data && !(await bubble.innerText()).includes('[image]'),
    '无原生图片行时本地气泡保留原图并移除占位行',
  )
  if (!requireUpload && mode === 'rust') {
    const rejected = button(bubble, '发送失败')
    await rejected.waitFor()
    check(
      'W16-091.blocked',
      res.status() === 422 &&
        res.headers()['x-rc-stub'] === 'true' &&
        result.code === 'NOT_IMPLEMENTED' &&
        result.phase === 'before_dispatch' &&
        (await page.getByRole('alert').filter({ hasText: '未执行' }).isVisible()) &&
        !(await button(page, '核对操作').count()),
      'Rust 拒绝包含 files 和 images 的混合请求，展示失败，单字段另验',
    )
    await activate(rejected)
    const retry = page.getByRole('dialog', { name: '重新发送消息？' })
    await retry.waitFor()
    await activate(button(retry, '取消'))
    check(
      'W16-092.blocked',
      !(await retry.count()) &&
        (await rejected.isVisible()) &&
        writes.filter((url) => url === message).length === 1,
      '含图混合请求被拒后重试必须确认，取消不派发',
    )
    for (const kind of ['files', 'images']) {
      const fileOnly = kind === 'files'
      await inline([fileOnly ? text('only.txt', 'only') : image])
      await (fileOnly ? remove('only.txt') : preview).waitFor()
      const isolated = '合成单类附件 ' + kind
      await editor.fill(isolated)
      allowMessage = { text: isolated, files: fileOnly ? 1 : 0, images: fileOnly ? 0 : 1 }
      const [response] = await Promise.all([page.waitForResponse(message), activate(send)])
      const detail = await response.json()
      const failed = page.locator('.message.user').filter({ hasText: isolated })
      await button(failed, '发送失败').waitFor()
      check(
        fileOnly ? 'W16-091.files.blocked' : 'W16-092.images.blocked',
        response.status() === 422 &&
          response.headers()['x-rc-stub'] === 'true' &&
          detail.code === 'NOT_IMPLEMENTED' &&
          detail.phase === 'before_dispatch' &&
          body.connectionEpoch === epoch &&
          !(fileOnly ? 'images' in body : 'files' in body) &&
          writes.filter((url) => url === message).length === (fileOnly ? 2 : 3),
        'Rust 仅携带 ' + kind + ' 的独立请求被明确拒绝，保留失败气泡，无原生操作',
      )
    }
  } else {
    check(
      'W16-091.confirmed',
      res.status() === 200 &&
        result.threadId === id &&
        result.targetId === target.id &&
        result.state === 'confirmed' &&
        result.operationId === body.operationId,
      (mode === 'rust' ? 'Rust' : 'Python') +
        ' 回执与目标、会话、原操作号一致，原生正文和文件顺序由 SSH 夹具复核',
    )
    check(
      'W16-092.png',
      result.action === 'message' &&
        (await previewImage.isVisible()) &&
        writes.filter((url) => url === message).length === 1,
      '单张合法 PNG 实际到达支持图片的合成模型，夹具核对转为 JPEG。未覆盖攻击性或超额输入',
    )
  }
}

if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
