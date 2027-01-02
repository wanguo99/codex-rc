// Imported by attachment_pair.mjs. File writes are restricted by its per-action allowlist.
import { setTimeout as delay } from 'node:timers/promises'
import { button, check, mode, narrow } from './registry_fixture.mjs'

const binary = (name, bytes) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from(bytes) })
const denied = (res, info) =>
  res.status() === 422 &&
  res.headers()['x-rc-stub'] === 'true' &&
  info.code === 'NOT_IMPLEMENTED' &&
  info.phase === 'before_dispatch'
const receipt = (res, info, file) =>
  res.status() === 201 &&
  info.name === file.name &&
  info.size === file.buffer.length &&
  /^[0-9a-f]{64}$/.test(info.projectDirectoryVersion) &&
  info.projectDirectoryVersion === res.request().headers()['x-rc-project-directory-version']

export async function projectUploads(env) {
  const rust = mode === 'rust' && !env.requireUpload
  const service = mode === 'rust' ? 'Rust' : 'Python'
  const currentRust = mode === 'rust' && env.requireUpload
  const {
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
    text,
  } = env
  const upload = button(page, '上传到工程目录')
  const note = page
    .getByRole('status')
    .filter({ hasText: /已上传到工程目录|已完成 \d+\/\d+，已停止|文件为空或超过工程上传限制/ })
  const progress = page.locator('.project-upload-progress')
  const onProject = (i = 0) => page.waitForResponse((r) => r.url().startsWith(paths[i] + '/project-files?'))
  const projectPicker = async () => {
    await activate(more)
    return choose(upload)
  }
  const uploadOne = async (file, onReceipt) => {
    const picker = await projectPicker()
    order(0, [file.name])
    const [res] = await Promise.all([onProject(), picker.setFiles([file])])
    if (onReceipt) await onReceipt(res)
    await note.filter({ hasText: file.name }).waitFor()
    return { res, info: await res.json(), picker }
  }
  const restored = async () =>
    (await editor.inputValue()) === draft &&
    (await preview.isVisible()) &&
    (await remove('资料.txt').isVisible())
  const reset = async () =>
    !(await progress.count()) && (await add.isEnabled()) && (await more.isEnabled()) && (await restored())
  await activate(more)
  const bounds = await upload.boundingBox()
  check(
    narrow ? 'W16-156' : 'W16-155',
    !!bounds &&
      bounds.y < (await more.boundingBox()).y &&
      (await more.getAttribute('aria-expanded')) === 'true' &&
      noPost(),
    '菜单在分体按钮上方展开，同步 aria-expanded',
  )
  await activate(more)
  check(
    'W16-157',
    !(await upload.count()) && (await more.getAttribute('aria-expanded')) === 'false',
    '再次触发箭头后菜单关闭',
  )
  await activate(more)
  await upload.focus()
  await upload.press('Escape')
  check(
    'W16-158',
    !(await upload.count()) && (await more.getAttribute('aria-expanded')) === 'false' && (await restored()),
    '焦点在选项上按 Escape 仅收起菜单',
  )
  await activate(more)
  await activate(page.locator('.chat-header h2'))
  check(
    'W16-159',
    !(await upload.count()) && (await more.getAttribute('aria-expanded')) === 'false',
    '点击组合外的会话标题收起上传选项',
  )
  await editor.blur()
  const empty = await projectPicker()
  check(
    narrow ? 'W16-161' : 'W16-160',
    empty.isMultiple() && !(await empty.element().getAttribute('accept')) && !(await upload.count()),
    '工程上传提供无限制扩展名的多选框',
  )
  await empty.setFiles([])
  check('W16-164', noPost() && (await reset()), '空选择没有派发，草稿与选择能力保留')
  const invalid = await projectPicker()
  await invalid.setFiles([binary('valid.bin', 'valid'), binary('empty.bin', '')])
  await note.filter({ hasText: 'empty.bin' }).waitFor()
  check(
    'W16-167',
    noPost() &&
      (await note.innerText()) === '文件为空或超过工程上传限制，未上传 · empty.bin' &&
      (await reset()),
    '单个空文件导致前一项也不上传',
  )

  const delayed = await projectPicker()
  await select(1)
  await delayed.setFiles(binary('late.bin', 'late'))
  check(
    'W16-165',
    noPost() &&
      !(await note.count()) &&
      (await editor.inputValue()) === '' &&
      !(await preview.count()) &&
      !(await remove('资料.txt').count()),
    '文件选择期间切换同目标下另一真实线程，迟到的原文件不传给新线程',
  )
  check(
    'W16-154',
    (await add.isDisabled()) && (await more.isEnabled()),
    '第二个合成线程禁止消息输入，独立工程上传入口仍可打开',
  )
  await select(2)
  await select(0)
  await preview.waitFor()
  check(
    'W16-016.scope',
    (await restored()) && !(await note.count()),
    '切回同代次会话恢复图片、文件与文字，上一会话的错误不带回',
  )
  const invalidName = await uploadOne(binary('CON.bin', 'deny'))
  check(
    rust ? 'W16-209.blocked' : 'W16-209',
    rust
      ? denied(invalidName.res, invalidName.info)
      : invalidName.res.status() === 422 &&
          invalidName.info.detail.includes('文件名无效') &&
          (await note.innerText()).includes('已完成 0/1，已停止 · CON.bin · ' + invalidName.info.detail),
    rust ? 'Rust 未进入命名检查' : '系统保留文件名显示停止位置与服务端拒绝原因',
  )

  const bar = progress.getByRole('progressbar', { name: '工程文件上传进度' })
  const restoreAttachments = async () => {
    await inline([text('资料.txt', '\ufeff\t正文\n原样  '), env.image])
    await preview.waitFor()
    await remove('资料.txt').waitFor()
  }
  // Keep the first failing condition visible even if a later check fails.
  async function removeAttachments(phase) {
    const before = uploads.length
    const verify = async (id) => {
      check(id + '.draft', (await editor.inputValue()) === draft, phase + '：正文完整')
      check(
        id + '.progress',
        (await bar.isVisible()) &&
          (await bar.evaluate((el) => el.max === 100 && el.value === 100)) &&
          (await more.isDisabled()) &&
          (await add.isDisabled()) &&
          !(await note.count()) &&
          uploads.length === before,
        phase + '：仍在确认原文件，无成功提示或额外上传',
      )
    }
    await activate(button(page.locator('.attachment-preview'), '移除'))
    check(phase + '.image', !(await preview.count()), '移除图片')
    check(phase + '.kept', await remove('资料.txt').isVisible(), '普通文件保留')
    await verify(phase + '.image')
    await activate(remove('资料.txt'))
    check(phase + '.file', !(await remove('资料.txt').count()), '移除普通文件')
    await verify(phase + '.file')
  }
  const original = binary('原件 one.bin', Buffer.from(Array.from({ length: 262144 }, (_, i) => i % 256)))
  const begin = uploads.length
  if (env.requireUpload) {
    // Delay delivery of this one real receipt, not the request or server write.
    await page.evaluate(() => {
      const send = XMLHttpRequest.prototype.send
      XMLHttpRequest.prototype.send = function (...args) {
        if (args[0] instanceof File) {
          XMLHttpRequest.prototype.send = send
          const load = this.onload
          this.onload = (event) => {
            window.releaseUpload = () => load.call(this, event)
          }
        }
        return send.apply(this, args)
      }
    })
  }
  async function beforeDelivery(response) {
    check(
      'INT-008.receipt',
      receipt(response, await response.json(), original),
      'H101 实际 201，原件名、大小和目录版本一致',
    )
    await page.waitForFunction(() => !!window.releaseUpload)
    await removeAttachments('INT-008.received')
    await page.evaluate(() => window.releaseUpload())
  }
  const { res, info, picker } = await uploadOne(original, env.requireUpload && beforeDelivery)
  if (env.requireUpload) await restoreAttachments()
  check(
    'W16-162',
    uploads.length === begin + 1 && (await picker.element().inputValue()) === '' && expected.length === 0,
    '单件选择只触发一次并清空隐藏输入',
  )
  check(
    'W16-201.request',
    res.request().url() === uploads[begin].url() &&
      res.request().method() === 'POST' &&
      res.request().headers()['x-rc-file-name'] === encodeURIComponent(original.name) &&
      res.request().headers()['content-type'] === 'application/octet-stream',
    '目标、原始会话号、代次、设备与编码文件名逐次匹配后放行二进制 POST',
  )
  if (rust) {
    check(
      'W16-202.blocked',
      denied(res, info) &&
        (await note.innerText()).includes('未执行') &&
        (await reset()) &&
        !(await page.getByText(/已上传到工程目录/).count()),
      'Rust 实包拒绝工程上传，显示未执行，保留输入，临时 SFTP 目录无新增文件',
    )
  } else {
    check(
      'W16-202.confirmed',
      receipt(res, info, original),
      service + ' 返回 201 与原名和完整字节数，夹具复核临时文件、最终文件与目录',
    )
    check(
      'W16-187',
      (await note.innerText()) === '已上传到工程目录 · ' + original.name && (await reset()),
      '单件完成后撤下进度、恢复按钮并保留草稿',
    )
  }
  let largeOutcome
  const dispatch = async (files, action, summary) => {
    const events = []
    const log = (req) => {
      if (req.url().startsWith(paths[0] + '/project-files?'))
        events.push(decodeURIComponent(req.headers()['x-rc-file-name']))
    }
    const reply = (res) => {
      if (res.url().startsWith(paths[0] + '/project-files?')) events.push(res.status())
    }
    const failed = (req) => {
      if (req.url().startsWith(paths[0] + '/project-files?')) events.push('failed')
    }
    const count = uploads.length
    order(
      0,
      files.map((file) => file.name),
    )
    page.on('request', log)
    page.on('response', reply)
    page.on('requestfailed', failed)
    try {
      await action()
      await note.filter({ hasText: summary }).waitFor()
      const stopped = uploads.length === count + files.length && !expected.length && (await reset())
      if (rust && files[0].name === 'large.txt') {
        // With early request refusal, a browser may see a stream reset
        // instead of receiving the HTTP error body for the 1 MiB file.
        if (events.join() === 'large.txt,failed') {
          largeOutcome = 'Rust 大文件 XHR requestfailed，显示核对目录并停止剩余项。未读取到 HTTP 状态'
          return stopped && (await note.innerText()).includes('上传连接异常，请核对目标目录后重试。')
        }
        largeOutcome = 'Rust 大文件 HTTP 422，显示未执行并停止剩余项'
        return stopped && events.join() === 'large.txt,422' && (await note.innerText()).includes('未执行')
      }
      return (
        stopped &&
        events.join() ===
          files.flatMap((f) => [f.name, rust ? 422 : f.name === 'protected.bin' ? 409 : 201]).join()
      )
    } finally {
      page.off('request', log)
      page.off('response', reply)
      page.off('requestfailed', failed)
    }
  }
  const batch = await projectPicker()
  const files = [
    binary('batch.bin', 'first'),
    binary('protected.bin', 'no overwrite'),
    binary('never.bin', 'no dispatch'),
  ]
  const stop = rust ? '已完成 0/3，已停止 · batch.bin' : '已完成 1/3，已停止 · protected.bin'
  const serial = await dispatch(files.slice(0, rust ? 1 : 2), () => batch.setFiles(files), stop)
  check(
    'W16-163',
    serial && (await batch.element().inputValue()) === '',
    '多件选择按顺序传输，失败项以后的原件没有请求',
  )
  check(
    'W16-189',
    (await note.innerText()).startsWith(stop) &&
      (await note.evaluate((el) => el.classList.contains('error'))),
    '首个失败结束批次，显示完成数、停止位置和名称',
  )
  if (!rust)
    check(
      'W16-207.conflict',
      (await note.innerText()).includes('已存在同名文件') && serial,
      service + ' 首件保留，第二件同名冲突不覆盖，第三件未提交。未测全局并发上限',
    )

  const first = text('large.txt', Buffer.alloc(1048576, 65)),
    second = text('second.txt', Buffer.alloc(1048576, 66))
  const offer = page.getByRole('dialog', { name: '附件超限' })
  const cancel = button(offer, '取消'),
    confirm = button(offer, '上传原文件')
  const focused = (el) => el.evaluate((node) => node === document.activeElement)
  const beforeOffer = uploads.length
  await inline([text('carry.txt', 'small'), first, second])
  await offer.waitFor()
  const detail = await offer.innerText()
  check(
    'W16-169',
    detail.includes('alpha') &&
      detail.includes('/workspace') &&
      detail.includes('同名文件不会覆盖') &&
      detail.includes('不会自动发送消息') &&
      (await offer.locator('li').count()) === 2 &&
      (await offer
        .locator('li')
        .first()
        .innerText()
        .then((v) => v.includes('large.txt') && v.includes('超限'))) &&
      detail.includes('second.txt') &&
      !detail.includes('carry.txt') &&
      uploads.length === beforeOffer,
    '超限清单只列两件超限原件及目标目录，内联小文件无需转存',
  )
  check('W16-172', await focused(cancel), '超限确认框初始焦点在取消')
  await cancel.press('Shift+Tab')
  check('W16-174', await focused(confirm), '从取消反向循环至上传原文件')
  await confirm.press('Tab')
  check('W16-173', await focused(cancel), '从上传原文件正向循环至取消')
  await activate(cancel)
  await offer.waitFor({ state: 'detached' })
  check(
    'W16-175',
    uploads.length === beforeOffer && (await restored()) && (await remove('carry.txt').isVisible()),
    '取消转存保留同批小文件、原图片与正文',
  )
  await inline([first])
  await offer.waitFor()
  await page.keyboard.press('Escape')
  await offer.waitFor({ state: 'detached' })
  check(
    'W16-176',
    uploads.length === beforeOffer && (await restored()) && (await remove('carry.txt').isVisible()),
    '按 Escape 放弃本轮转存，不创建请求',
  )
  await inline([first, second])
  await confirm.waitFor()
  const summary = rust ? '已完成 0/2，已停止 · large.txt' : '已上传到工程目录 2/2 · second.txt'
  const offered = await dispatch(rust ? [first] : [first, second], () => activate(confirm), summary)
  check(
    rust ? 'W16-178.blocked' : 'W16-178',
    offered && (await remove('carry.txt').isVisible()),
    rust ? largeOutcome : '明确确认后只上传两件超限原件，未转存内联内容',
  )
  if (!rust) {
    check(
      'W16-186.serial',
      offered && !(await offer.count()),
      '原件请求与 201 回执交替出现，前一件确认后再派发下一件',
    )
    check(
      'W16-188',
      (await note.innerText()) === summary && (await reset()),
      '两件全部确认后保留完成数及末件名称，撤除进度并恢复选择',
    )
  }
  await activate(remove('carry.txt'))
  if (rust) return
  // The file has already been staged on the temporary SFTP endpoint.
  // Refusal during final directory verification must still stop the batch.
  const beforeDrift = uploads.length
  const changing = await projectPicker()
  order(0, ['changed.bin'])
  const [refused] = await Promise.all([
    onProject(),
    changing.setFiles([
      binary('changed.bin', 'synthetic directory change'),
      binary('skipped.bin', 'not sent'),
    ]),
  ])
  await note.filter({ hasText: '已完成 0/2，已停止 · changed.bin' }).waitFor()
  const refusal = await refused.json()
  check(
    currentRust ? 'FE11.uploads.drift' : 'FE6.3.directory.changed',
    refused.status() === 409 &&
      refusal.code === 'PROJECT_DIRECTORY_CHANGED' &&
      refusal.detail === '工程目录已变化或不可用，请核对目录后重新选择文件。' &&
      (await note.innerText()).includes(refusal.detail) &&
      uploads.length === beforeDrift + 1 &&
      (await reset()),
    service + ' 在改名前核对时发现工作目录变化，停在首件。夹具复核原件和临时文件',
  )
  // The final verification invalidates the previous directory version.
  await select(1)
  await select(0)
  await preview.waitFor()
  // The synthetic daemon holds the post-transfer directory verification
  // for three seconds. Cancellation at 100% cannot undo an accepted write.
  const count = uploads.length
  const pickerCancel = await projectPicker()
  const held = binary('cancel.bin', Buffer.alloc(262144, 67))
  order(0, [held.name])
  await pickerCancel.setFiles([held, binary('skipped.bin', 'not sent')])
  await bar.waitFor()
  await progress.getByText('正在确认', { exact: true }).waitFor()
  if (env.staged) {
    const deadline = performance.now() + 3000
    while (!env.staged() && performance.now() < deadline) await delay(10)
    check('INT-008.staged', env.staged(), 'SFTP 临时文件已完整写入，改名前的三秒最终核对仍在进行')
  }
  check(
    'W16-182.name',
    (await progress.locator('span').getAttribute('title')) === '1/2 · cancel.bin' &&
      (await progress.locator('span').innerText()) === '1/2 · cancel.bin',
    '进度区标注批次位置和完整文件名',
  )
  check(
    'W16-185',
    (await bar.evaluate((el) => el.max === 100 && el.value === 100)) &&
      uploads.length === count + 1 &&
      !(await note.count()),
    '上传达到 100% 后仍等待目录回执，无成功提示，第二件未开始',
  )
  check(
    'W16-183',
    (await add.isDisabled()) &&
      (await more.isDisabled()) &&
      (await editor.isEditable()) &&
      (await send.isEnabled()),
    '独立上传禁止重复选择，正文编辑和合法发送按钮仍可用',
  )
  await editor.fill(draft + '。')
  check(
    'W16-230',
    (await editor.inputValue()) === draft + '。' &&
      (await send.isEnabled()) &&
      (await more.isDisabled()) &&
      (await add.isDisabled()) &&
      uploads.length === count + 1,
    '等待回执时继续编辑，当前草稿满足发送条件，未实际发送',
  )
  await editor.fill(draft)
  await removeAttachments('INT-008.staging')
  check('W16-228', !(await preview.count()), '上传过程中已移除草稿图片，正文、普通文件与进度已分别核实')
  check(
    'W16-229',
    !(await remove('资料.txt').count()) && (!env.staged || env.staged()),
    '移除普通文件，正文与进度已分别核实，未收到上传回执',
  )
  const [cancelled] = await Promise.all([
    page.waitForEvent('requestfailed', {
      predicate: (req) => req.url().startsWith(paths[0] + '/project-files?'),
    }),
    activate(button(progress, '取消')),
  ])
  await note.filter({ hasText: '已取消上传' }).waitFor()
  check(
    'W16-216.xhr',
    cancelled === uploads.at(-1) && cancelled.resourceType() === 'xhr' && !!cancelled.failure(),
    '主动停止后浏览器报告当前 XHR 中断',
  )
  check(
    'W16-191',
    (await note.innerText()) === '已完成 0/2，已停止 · cancel.bin · 已取消上传，如有需要请核对目标目录。' &&
      (await add.isEnabled()) &&
      (await more.isEnabled()) &&
      !(await progress.count()) &&
      uploads.length === count + 1,
    '取消停止后续件并要求核对目录，不声称已撤销远端写入',
  )
  await restoreAttachments()
  await delay(3200)
  check(
    'FE6.3.cancel.noReplay',
    uploads.length === count + 1 && (await reset()) && (await note.innerText()).includes('已取消上传'),
    '等待目录核对结束，迟到结果不覆盖取消提示，未重放请求',
  )
  const retry = binary(held.name, 'retry from zero')
  const again = await uploadOne(retry)
  const kept = again.res.status() === 409
  check(
    'W16-192',
    uploads.length === count + 2 &&
      (await reset()) &&
      (kept
        ? again.info.detail.includes('已存在同名文件') && (await note.innerText()).includes('同名文件')
        : receipt(again.res, again.info, retry) &&
          (await note.innerText()) === '已上传到工程目录 · cancel.bin'),
    kept ? '明确重新选择一次，先前已写入的原件拒绝覆盖' : '明确重新选择一次，先前写入未完成，新文件从头上传',
  )
}
